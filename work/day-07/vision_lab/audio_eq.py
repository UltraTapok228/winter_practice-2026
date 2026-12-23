"""
Анализ частотного спектра (FFT) для живого эквалайзера.
1) Локальные файлы (.mp3/.wav/.ogg) и HTTP-потоки через ffmpeg (с точным чтением PCM,
   логированием stderr и повторным запуском без лишних заголовков при ошибке).
2) Запасной захват системного звука Windows (WASAPI Loopback через pyaudiowpatch),
   если ffmpeg не смог открыть поток (например, при 403 от сервера).
Не зависит от модулей K.I.R.A.
"""

import shutil
import subprocess
import sys
import threading
import time
import numpy as np

try:
    import pyaudiowpatch as pyaudio
    HAS_PYAUDIOWPATCH = True
except ImportError:
    pyaudio = None
    HAS_PYAUDIOWPATCH = False


def _read_exact(stream, size: int) -> bytes:
    """Читает ровно size байт (или меньше при EOF), чтобы не ломать границы int16."""
    buf = bytearray()
    while len(buf) < size:
        chunk = stream.read(size - len(buf))
        if not chunk:
            break
        buf.extend(chunk)
    return bytes(buf)


def _build_band_slices(n_fft: int, sample_rate: float, num_bars: int) -> tuple[list[tuple[int, int]], np.ndarray]:
    freqs = np.fft.rfftfreq(n_fft, d=1.0 / sample_rate)
    edges = np.geomspace(48.0, min(11500.0, sample_rate * 0.48), num_bars + 1)
    slices: list[tuple[int, int]] = []
    for i in range(num_bars):
        lo = int(np.searchsorted(freqs, edges[i], side="left"))
        hi = int(np.searchsorted(freqs, edges[i + 1], side="right"))
        hi = max(lo + 1, min(len(freqs), hi))
        lo = min(lo, len(freqs) - 1)
        slices.append((lo, hi))
    tilt = np.linspace(0.70, 2.65, num_bars, dtype=np.float32)
    return slices, tilt


class AudioSpectrumAnalyzer:
    NUM_BARS = 18
    SAMPLE_RATE = 22050
    HOP = 882          # ~25 кадров/с (40 мс на кадр)
    N_FFT = 2048
    FRAME_MS = (HOP / SAMPLE_RATE) * 1000.0

    def __init__(self):
        self._lock = threading.Lock()
        self._frames: list[np.ndarray] = []
        self._live_bands = np.zeros(self.NUM_BARS, dtype=np.float32)
        self._gen = 0
        self._proc: subprocess.Popen | None = None
        self._done = True
        self._demo_mode = False
        self._loopback_active = False
        self._error = False
        self._status = "idle"

        self._window = np.hanning(self.N_FFT).astype(np.float32)
        self._band_slices, self._tilt = _build_band_slices(self.N_FFT, self.SAMPLE_RATE, self.NUM_BARS)

    def get_status(self) -> str:
        with self._lock:
            return self._status

    def stop(self):
        with self._lock:
            self._gen += 1
            proc = self._proc
            self._proc = None
            self._frames = []
            self._live_bands = np.zeros(self.NUM_BARS, dtype=np.float32)
            self._done = True
            self._demo_mode = False
            self._loopback_active = False
            self._error = False
            self._status = "idle"

        if proc is not None:
            try:
                proc.terminate()
                proc.wait(timeout=0.35)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
            for pipe in (proc.stdout, proc.stderr):
                try:
                    if pipe:
                        pipe.close()
                except Exception:
                    pass

    def start(self, source: str, headers: dict | None = None):
        """Запускает фоновый FFT-разбор локального файла или HTTP-ссылки."""
        self.stop()
        if not source:
            return

        with self._lock:
            my_gen = self._gen
            self._done = False
            self._error = False
            self._demo_mode = False
            self._status = "loading"

        if not shutil.which("ffmpeg"):
            print("[EQ] ffmpeg не найден.")
            if HAS_PYAUDIOWPATCH and sys.platform == "win32":
                self._start_loopback(my_gen)
            else:
                print("[EQ] Установи ffmpeg или pyaudiowpatch (pip install pyaudiowpatch) для живого эквалайзера.")
                with self._lock:
                    self._error = True
                    self._done = True
                    self._status = "error"
            return

        threading.Thread(
            target=self._run_ffmpeg_with_fallback,
            args=(my_gen, source, dict(headers or {})),
            daemon=True,
        ).start()

    def set_demo_mode(self, enabled: bool = True):
        """Включает процедурный ритм (используется в standalone.py, если папка demo_music пуста)."""
        self.stop()
        with self._lock:
            self._demo_mode = bool(enabled)
            self._status = "demo" if enabled else "idle"

    def _build_ffmpeg_cmd(self, source: str, headers: dict, use_advanced_net: bool) -> list[str]:
        cmd = ["ffmpeg", "-hide_banner", "-loglevel", "warning"]
        is_remote = source.startswith("http://") or source.startswith("https://")
        if is_remote and use_advanced_net:
            cmd += ["-reconnect", "1", "-reconnect_streamed", "1", "-reconnect_delay_max", "4"]
            ua = headers.get("User-Agent") or headers.get("user-agent")
            if ua:
                cmd += ["-user_agent", ua]
            # Не прокидываем Host/Connection — это часто ломает редиректы googlevideo
            allowed = ("Referer", "Cookie", "Accept-Language")
            lines = [f"{k}: {v}" for k, v in headers.items() if k in allowed and v]
            if lines:
                cmd += ["-headers", "".join(f"{ln}\r\n" for ln in lines)]

        cmd += ["-i", source, "-vn", "-ac", "1", "-ar", str(self.SAMPLE_RATE), "-f", "s16le", "pipe:1"]
        return cmd

    def _run_ffmpeg_once(self, my_gen: int, cmd: list[str]) -> tuple[int, str, int | None]:
        kwargs = {
            "stdout": subprocess.PIPE,
            "stderr": subprocess.PIPE,
            "bufsize": self.HOP * 8,
        }
        if sys.platform == "win32":
            kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW

        try:
            proc = subprocess.Popen(cmd, **kwargs)
        except Exception as e:
            return 0, str(e), None

        with self._lock:
            if self._gen != my_gen:
                try:
                    proc.kill()
                except Exception:
                    pass
                return 0, "", None
            self._proc = proc

        err_lines: list[str] = []

        def _drain_stderr():
            try:
                assert proc.stderr is not None
                for raw_line in iter(proc.stderr.readline, b""):
                    if not raw_line:
                        break
                    txt = raw_line.decode("utf-8", errors="replace").strip()
                    if txt and len(err_lines) < 12:
                        err_lines.append(txt)
            except Exception:
                pass

        err_thread = threading.Thread(target=_drain_stderr, daemon=True)
        err_thread.start()

        chunk_bytes = self.HOP * 2
        ring = np.zeros(self.N_FFT, dtype=np.float32)
        running_peak = 3.0
        bands = np.zeros(self.NUM_BARS, dtype=np.float32)
        frames_added = 0

        try:
            assert proc.stdout is not None
            while True:
                with self._lock:
                    if self._gen != my_gen:
                        break
                raw = _read_exact(proc.stdout, chunk_bytes)
                if not raw or len(raw) < 2:
                    break
                if len(raw) % 2 == 1:
                    raw = raw[:-1]

                samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
                n = len(samples)
                if n >= self.N_FFT:
                    ring[:] = samples[-self.N_FFT:]
                else:
                    ring[:-n] = ring[n:]
                    ring[-n:] = samples

                spec = np.abs(np.fft.rfft(ring * self._window))
                for i, (lo, hi) in enumerate(self._band_slices):
                    bands[i] = float(np.sqrt(np.mean(spec[lo:hi] ** 2))) * self._tilt[i]

                frame_max = float(np.max(bands))
                running_peak = max(frame_max, running_peak * 0.994, 0.85)
                norm = np.clip((bands / running_peak) ** 0.68, 0.0, 1.0).astype(np.float32)
                norm[norm < 0.04] = 0.0

                with self._lock:
                    if self._gen != my_gen:
                        break
                    self._frames.append(norm.copy())
                    if frames_added == 0:
                        self._status = "ffmpeg"
                frames_added += 1
        except Exception as e:
            err_lines.append(str(e))
        finally:
            try:
                if proc.stdout:
                    proc.stdout.close()
            except Exception:
                pass
            try:
                if proc.poll() is None:
                    proc.terminate()
                proc.wait(timeout=0.5)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
            err_thread.join(timeout=0.3)
            try:
                if proc.stderr:
                    proc.stderr.close()
            except Exception:
                pass
            with self._lock:
                if self._gen == my_gen and self._proc is proc:
                    self._proc = None

        return frames_added, " | ".join(err_lines[-3:]), proc.returncode

    def _run_ffmpeg_with_fallback(self, my_gen: int, source: str, headers: dict):
        is_remote = source.startswith("http://") or source.startswith("https://")
        attempts = (True, False) if is_remote else (False,)
        last_err = ""

        for idx, use_adv in enumerate(attempts):
            with self._lock:
                if self._gen != my_gen:
                    return
                if idx > 0:
                    self._frames.clear()

            cmd = self._build_ffmpeg_cmd(source, headers, use_advanced_net=use_adv)
            frames_added, err_msg, rc = self._run_ffmpeg_once(my_gen, cmd)
            last_err = err_msg or f"код выхода {rc}"

            with self._lock:
                if self._gen != my_gen:
                    return

            if frames_added > 0:
                with self._lock:
                    if self._gen == my_gen:
                        self._done = True
                        self._status = "ffmpeg"
                return

            print(f"[EQ] Попытка ffmpeg #{idx + 1} не дала кадров: {last_err}")

        # Если ffmpeg не справился с потоком — пробуем WASAPI Loopback
        if sys.platform == "win32" and HAS_PYAUDIOWPATCH:
            print("[EQ] Переключаюсь на системный захват звука (WASAPI Loopback)...")
            self._start_loopback(my_gen)
            return

        print(
            f"[EQ] Не удалось разобрать аудио ({last_err}). "
            "Для потоков с защитой можно поставить: pip install pyaudiowpatch"
        )
        with self._lock:
            if self._gen == my_gen:
                self._error = True
                self._done = True
                self._status = "error"

    def _start_loopback(self, my_gen: int):
        with self._lock:
            if self._gen != my_gen:
                return
            self._loopback_active = True
            self._status = "loopback"

        def _loop():
            p = None
            stream = None
            try:
                p = pyaudio.PyAudio()
                wasapi_info = p.get_host_api_info_by_type(pyaudio.paWASAPI)
                dev = p.get_device_info_by_index(wasapi_info["defaultOutputDevice"])
                if not dev.get("isLoopbackDevice"):
                    for lb in p.get_loopback_device_info_generator():
                        if dev["name"] in lb["name"]:
                            dev = lb
                            break

                channels = max(1, int(dev["maxInputChannels"]))
                rate = int(dev["defaultSampleRate"])
                chunk = 1024
                n_fft = 2048
                win = np.hanning(n_fft).astype(np.float32)
                slices, tilt = _build_band_slices(n_fft, float(rate), self.NUM_BARS)
                ring = np.zeros(n_fft, dtype=np.float32)
                bands = np.zeros(self.NUM_BARS, dtype=np.float32)
                running_peak = 2.0

                stream = p.open(
                    format=pyaudio.paInt16,
                    channels=channels,
                    rate=rate,
                    frames_per_buffer=chunk,
                    input=True,
                    input_device_index=int(dev["index"]),
                )
                print(f"[EQ] WASAPI Loopback активен: {dev['name']} ({rate} Гц)")

                while True:
                    with self._lock:
                        if self._gen != my_gen or not self._loopback_active:
                            break
                    raw = stream.read(chunk, exception_on_overflow=False)
                    arr = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
                    if channels > 1:
                        usable = (len(arr) // channels) * channels
                        mono = arr[:usable].reshape(-1, channels).mean(axis=1)
                    else:
                        mono = arr
                    n = len(mono)
                    if n >= n_fft:
                        ring[:] = mono[-n_fft:]
                    else:
                        ring[:-n] = ring[n:]
                        ring[-n:] = mono

                    spec = np.abs(np.fft.rfft(ring * win))
                    for i, (lo, hi) in enumerate(slices):
                        bands[i] = float(np.sqrt(np.mean(spec[lo:hi] ** 2))) * tilt[i]

                    fmax = float(np.max(bands))
                    running_peak = max(fmax, running_peak * 0.992, 0.75)
                    norm = np.clip((bands / running_peak) ** 0.70, 0.0, 1.0).astype(np.float32)
                    norm[norm < 0.04] = 0.0

                    with self._lock:
                        if self._gen == my_gen:
                            self._live_bands = norm.copy()
            except Exception as e:
                print(f"[EQ] Ошибка WASAPI Loopback: {e}")
                with self._lock:
                    if self._gen == my_gen:
                        self._error = True
                        self._status = "error"
            finally:
                try:
                    if stream is not None:
                        stream.stop_stream()
                        stream.close()
                except Exception:
                    pass
                try:
                    if p is not None:
                        p.terminate()
                except Exception:
                    pass
                with self._lock:
                    if self._gen == my_gen:
                        self._loopback_active = False
                        self._done = True

        threading.Thread(target=_loop, daemon=True).start()

    def get_bands(self, position_ms: int, is_playing: bool = True) -> np.ndarray:
        """Возвращает 18 нормализованных значений [0..1] для текущей позиции трека."""
        if not is_playing:
            return np.zeros(self.NUM_BARS, dtype=np.float32)

        with self._lock:
            if self._loopback_active:
                return self._live_bands.copy()

            if self._demo_mode:
                t = time.time()
                idx = np.arange(self.NUM_BARS, dtype=np.float32)
                beat = max(0.0, np.sin(t * 2.0 * np.pi * 2.05)) ** 2.2
                wave = 0.25 + 0.45 * np.abs(np.sin(t * 3.8 + idx * 0.52)) + 0.30 * beat * np.exp(-idx * 0.08)
                return np.clip(wave, 0.0, 1.0).astype(np.float32)

            if not self._frames:
                return np.zeros(self.NUM_BARS, dtype=np.float32)

            f_idx = int(max(0.0, position_ms) / self.FRAME_MS)
            if f_idx >= len(self._frames):
                if not self._done:
                    return (self._frames[-1] * 0.72).astype(np.float32)
                return np.zeros(self.NUM_BARS, dtype=np.float32)
            return self._frames[f_idx]