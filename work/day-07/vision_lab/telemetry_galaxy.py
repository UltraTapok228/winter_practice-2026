"""
Монитор телеметрии на руках (ЦП / ОЗУ):
  • Левая рука (левая половина кадра)  — спираль загрузки ЦП (циан -> янтарный -> красный)
  • Правая рука (правая половина кадра) — спираль загрузки ОЗУ (маджента -> оранжевый -> красный)
Скорость вращения и круговая шкала зависят от реальных значений psutil.
Не зависит от модулей K.I.R.A.
"""

import math
import time
import cv2
import numpy as np

try:
    import psutil
    HAS_PSUTIL = True
except ImportError:
    psutil = None
    HAS_PSUTIL = False

try:
    from .hud_utils import draw_hand_skeleton, draw_hud_corners, draw_texts_ru, _get_font
except ImportError:
    from hud_utils import draw_hand_skeleton, draw_hud_corners, draw_texts_ru, _get_font


def _text_metrics(text: str, size: int, bold: bool = False) -> tuple[int, int, int]:
    """Возвращает (ширина, высота, смещение_y) текста по реальному bbox шрифта."""
    font = _get_font(size, bold)
    left, top, right, bottom = font.getbbox(text)
    return int(right - left), int(bottom - top), int(top)


def _lerp_bgr(c1: np.ndarray, c2: np.ndarray, t: float) -> np.ndarray:
    t = max(0.0, min(1.0, t))
    return c1 * (1.0 - t) + c2 * t


def _palette_cpu(load_pct: float) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, tuple[int, int, int]]:
    """BGR-палитра ЦП: циан/синий в норме -> янтарный -> красный при перегрузе."""
    c_white = np.array([255.0, 250.0, 235.0], dtype=np.float32)
    c_cyan = np.array([255.0, 225.0, 0.0], dtype=np.float32)
    c_blue = np.array([255.0, 125.0, 15.0], dtype=np.float32)
    c_amber = np.array([0.0, 190.0, 255.0], dtype=np.float32)
    c_red = np.array([45.0, 55.0, 255.0], dtype=np.float32)

    if load_pct < 55.0:
        mid = c_cyan
        outer = c_blue
        spark = c_white
    elif load_pct < 82.0:
        k = (load_pct - 55.0) / 27.0
        mid = _lerp_bgr(c_cyan, c_amber, k)
        outer = _lerp_bgr(c_blue, np.array([0.0, 125.0, 220.0], dtype=np.float32), k)
        spark = c_white
    else:
        k = (load_pct - 82.0) / 18.0
        mid = _lerp_bgr(c_amber, c_red, k)
        outer = _lerp_bgr(np.array([0.0, 115.0, 220.0], dtype=np.float32), np.array([20.0, 20.0, 195.0], dtype=np.float32), k)
        spark = c_amber

    accent = tuple(int(v) for v in np.clip(mid, 0, 255))
    return c_white, mid, outer, spark, accent


def _palette_ram(load_pct: float) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, tuple[int, int, int]]:
    """BGR-палитра ОЗУ: неон-маджента/фиолетовый в норме -> оранжевый -> красный при перегрузе."""
    c_white = np.array([255.0, 238.0, 255.0], dtype=np.float32)
    c_mag = np.array([235.0, 40.0, 255.0], dtype=np.float32)
    c_violet = np.array([215.0, 15.0, 150.0], dtype=np.float32)
    c_orange = np.array([0.0, 140.0, 255.0], dtype=np.float32)
    c_red = np.array([35.0, 40.0, 255.0], dtype=np.float32)
    c_cyan_spark = np.array([255.0, 235.0, 90.0], dtype=np.float32)

    if load_pct < 65.0:
        mid = c_mag
        outer = c_violet
        spark = c_cyan_spark
    elif load_pct < 85.0:
        k = (load_pct - 65.0) / 20.0
        mid = _lerp_bgr(c_mag, c_orange, k)
        outer = _lerp_bgr(c_violet, np.array([0.0, 80.0, 215.0], dtype=np.float32), k)
        spark = c_white
    else:
        k = (load_pct - 85.0) / 15.0
        mid = _lerp_bgr(c_orange, c_red, k)
        outer = _lerp_bgr(np.array([0.0, 80.0, 215.0], dtype=np.float32), np.array([20.0, 20.0, 195.0], dtype=np.float32), k)
        spark = c_orange

    accent = tuple(int(v) for v in np.clip(mid, 0, 255))
    return c_white, mid, outer, spark, accent


class _HandSpiral:
    """Компактный генератор и рендер спирали для одной руки."""

    def __init__(self, num_particles: int = 1800, seed: int = 7, direction: float = 1.0):
        rng = np.random.default_rng(seed)
        self.direction = direction

        n_arm = int(num_particles * 0.78)
        n_core = int(num_particles * 0.14)
        n_dust = num_particles - n_arm - n_core

        t_arm = np.linspace(0.04, 1.0, n_arm)
        arm_idx = np.arange(n_arm) % 2
        angle_arm = arm_idx * np.pi - direction * t_arm * (2.8 * np.pi)
        angle_arm += rng.normal(0.0, 0.04 + 0.08 * t_arm, n_arm)
        r_arm = np.clip((t_arm ** 0.94) + rng.normal(0.0, 0.015 + 0.025 * t_arm, n_arm), 0.0, 1.04)

        t_core = rng.uniform(0.0, 0.24, n_core)
        core_idx = rng.integers(0, 2, n_core)
        angle_core = core_idx * np.pi - direction * t_core * (2.8 * np.pi) + rng.normal(0.0, 0.24, n_core)
        r_core = np.clip(t_core * 0.95 + rng.normal(0.0, 0.02, n_core), 0.0, 0.28)

        t_dust = rng.uniform(0.20, 1.04, n_dust)
        dust_idx = rng.integers(0, 2, n_dust)
        angle_dust = dust_idx * np.pi - direction * t_dust * (2.8 * np.pi) + rng.normal(0.0, 0.30, n_dust)
        r_dust = np.clip(t_dust + rng.normal(0.0, 0.055, n_dust), 0.10, 1.08)

        self._r = np.concatenate([r_dust, r_arm, r_core]).astype(np.float32)
        self._theta = np.concatenate([angle_dust, angle_arm, angle_core]).astype(np.float32)
        self._phase = rng.uniform(0.0, 2.0 * np.pi, num_particles).astype(np.float32)
        self._brightness = rng.uniform(0.84, 1.0, (num_particles, 1)).astype(np.float32)

        r_norm = np.clip(self._r, 0.0, 1.0)
        w_core = np.zeros(num_particles, dtype=np.float32)
        w_mid = np.zeros(num_particles, dtype=np.float32)
        w_outer = np.zeros(num_particles, dtype=np.float32)

        inner = r_norm < 0.30
        k_in = r_norm[inner] / 0.30
        w_core[inner] = 1.0 - k_in
        w_mid[inner] = k_in

        outer = ~inner
        k_out = (r_norm[outer] - 0.30) / 0.70
        w_mid[outer] = 1.0 - k_out
        w_outer[outer] = k_out

        self._w_core = w_core[:, None]
        self._w_mid = w_mid[:, None]
        self._w_outer = w_outer[:, None]
        self._spark_mask = (r_norm > 0.50) & (rng.random(num_particles) < 0.14)

        self._bold_mask = np.zeros(num_particles, dtype=bool)
        self._bold_mask[n_dust:] = (rng.random(n_arm + n_core) < 0.50) | (self._r[n_dust:] < 0.34)

        self.cx = None
        self.cy = None
        self.radius = 85.0
        self.spin = 0.0
        self.alpha = 0.0
        self.smooth_load = 0.0

    def reset(self):
        self.alpha = 0.0

    def update(self, target: tuple[float, float, float] | None, load_pct: float, dt: float):
        self.smooth_load += (load_pct - self.smooth_load) * min(1.0, dt * 5.0)
        if target is not None:
            tx, ty, tr = target
            if self.cx is None or self.alpha < 0.05:
                self.cx, self.cy, self.radius = tx, ty, tr
            else:
                self.cx += (tx - self.cx) * 0.32
                self.cy += (ty - self.cy) * 0.32
                self.radius += (tr - self.radius) * 0.25
            self.alpha = min(1.0, self.alpha + dt * 5.5)
        else:
            self.alpha = max(0.0, self.alpha - dt * 4.0)

        speed = 0.60 + (self.smooth_load / 100.0) * 5.20
        self.spin -= self.direction * speed * dt

    def render(
        self,
        frame: np.ndarray,
        palette: tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, tuple[int, int, int]],
        now: float,
    ):
        if self.alpha < 0.03 or self.cx is None or self.radius < 18.0:
            return

        h, w = frame.shape[:2]
        c_white, c_mid, c_outer, c_spark, accent = palette
        cx, cy, rad = self.cx, self.cy, self.radius
        a = self.alpha

        rx1 = max(0, int(cx - rad * 1.28))
        ry1 = max(0, int(cy - rad * 1.28))
        rx2 = min(w, int(cx + rad * 1.28))
        ry2 = min(h, int(cy + rad * 1.28))
        roi_w, roi_h = rx2 - rx1, ry2 - ry1
        if roi_w <= 12 or roi_h <= 12:
            return

        small_w = max(4, roi_w // 4)
        small_h = max(4, roi_h // 4)

        dark_s = np.zeros((small_h, small_w), dtype=np.float32)
        scx = int((cx - rx1) * small_w / roi_w)
        scy = int((cy - ry1) * small_h / roi_h)
        sax = max(2, int(rad * 1.08 * small_w / roi_w))
        say = max(2, int(rad * 1.08 * small_h / roi_h))
        cv2.ellipse(dark_s, (scx, scy), (sax, say), 0.0, 0, 360, 1.0, -1)
        dark_s = cv2.GaussianBlur(dark_s, (0, 0), sigmaX=max(2.0, min(sax, say) * 0.25))
        dark = cv2.resize(dark_s, (roi_w, roi_h))
        shade = 1.0 - (0.48 * a * dark[:, :, None])
        frame[ry1:ry2, rx1:rx2] = (frame[ry1:ry2, rx1:rx2].astype(np.float32) * shade).astype(np.uint8)

        angles = self._theta + self.spin
        r_px = self._r * rad
        xs = (cx + r_px * np.cos(angles)).astype(np.int32)
        ys = (cy + r_px * np.sin(angles)).astype(np.int32)

        cols = self._w_core * c_white + self._w_mid * c_mid + self._w_outer * c_outer
        cols[self._spark_mask] = c_spark
        twinkle = (0.84 + 0.16 * np.sin(now * 5.0 + self._phase))[:, None]
        cols = np.clip(cols * self._brightness * twinkle, 0, 255)

        glow = np.zeros((roi_h, roi_w, 3), dtype=np.uint8)
        gxs = xs - rx1
        gys = ys - ry1
        gval = (gxs >= 0) & (gxs < roi_w) & (gys >= 0) & (gys < roi_h)
        if np.any(gval):
            glow[gys[gval], gxs[gval]] = cols[gval].astype(np.uint8)
        glow_s = cv2.resize(glow, (small_w, small_h))
        glow_s = cv2.GaussianBlur(glow_s, (7, 7), 0)
        glow = cv2.resize(glow_s, (roi_w, roi_h))
        frame[ry1:ry2, rx1:rx2] = cv2.addWeighted(frame[ry1:ry2, rx1:rx2], 1.0, glow, 0.78 * a, 0.0)

        valid = (xs >= 1) & (xs < w - 1) & (ys >= 1) & (ys < h - 1)
        pa = 0.98 * a

        bold = valid & self._bold_mask
        if np.any(bold):
            bx, by = xs[bold], ys[bold]
            bc = cols[bold]
            for ox, oy in ((1, 0), (0, 1)):
                px_orig = frame[by + oy, bx + ox].astype(np.float32)
                frame[by + oy, bx + ox] = np.clip(px_orig * (1.0 - pa * 0.85) + bc * (pa * 0.85), 0, 255).astype(np.uint8)

        vx, vy = xs[valid], ys[valid]
        vc = cols[valid]
        if len(vx) > 0:
            px_orig = frame[vy, vx].astype(np.float32)
            frame[vy, vx] = np.clip(px_orig * (1.0 - pa) + vc * pa, 0, 255).astype(np.uint8)

        ring_r = max(14, int(rad * 1.07))
        center = (int(cx), int(cy))
        cv2.circle(frame, center, ring_r, (58, 62, 74), 1, cv2.LINE_AA)
        end_angle = -90.0 + (max(0.0, min(100.0, self.smooth_load)) * 3.6)
        cv2.ellipse(frame, center, (ring_r, ring_r), 0.0, -90.0, end_angle, accent, 2, cv2.LINE_AA)


class TelemetryGalaxyMode:
    NAME = "ЦП / ОЗУ · Руки"
    NEED_FACE = False
    POLL_INTERVAL_SEC = 0.45

    def __init__(self):
        self._cpu_spiral = _HandSpiral(num_particles=1800, seed=11, direction=1.0)
        self._ram_spiral = _HandSpiral(num_particles=1800, seed=29, direction=-1.0)

        self._cpu_pct = 0.0
        self._ram_pct = 0.0
        self._ram_used_gb = 0.0
        self._ram_total_gb = 0.0
        self._cpu_freq_ghz = None

        self._last_poll_t = 0.0
        self._last_t = time.time()

        if HAS_PSUTIL:
            try:
                psutil.cpu_percent(interval=None)
            except Exception:
                pass
        else:
            print("[Телеметрия] psutil не найден — запущен демо-режим. Установи: pip install psutil")
        self._sample_metrics(self._last_t, force=True)

    def release(self):
        self._cpu_spiral.reset()
        self._ram_spiral.reset()
        self._last_t = time.time()

    def _sample_metrics(self, now: float, force: bool = False):
        if not force and (now - self._last_poll_t) < self.POLL_INTERVAL_SEC:
            return
        self._last_poll_t = now

        if HAS_PSUTIL:
            try:
                self._cpu_pct = float(psutil.cpu_percent(interval=None))
                mem = psutil.virtual_memory()
                self._ram_pct = float(mem.percent)
                self._ram_used_gb = mem.used / (1024 ** 3)
                self._ram_total_gb = mem.total / (1024 ** 3)
                freq = psutil.cpu_freq()
                self._cpu_freq_ghz = (freq.current / 1000.0) if (freq and freq.current) else None
            except Exception:
                pass
        else:
            self._cpu_pct = 45.0 + 38.0 * math.sin(now * 0.7)
            self._ram_pct = 62.0 + 18.0 * math.sin(now * 0.4 + 1.2)
            self._ram_used_gb = 16.0 * (self._ram_pct / 100.0)
            self._ram_total_gb = 16.0
            self._cpu_freq_ghz = None

    def _palm_target(self, hand, w: int, h: int) -> tuple[float, float, float]:
        idxs = (0, 5, 9, 13, 17)
        cx = (sum(hand[i].x for i in idxs) / len(idxs)) * w
        cy = (sum(hand[i].y for i in idxs) / len(idxs)) * h
        palm_px = math.hypot((hand[0].x - hand[9].x) * w, (hand[0].y - hand[9].y) * h)
        radius = max(56.0, min(min(w, h) * 0.25, palm_px * 1.15))
        return cx, cy, radius

    def _draw_badge(
        self,
        frame: np.ndarray,
        texts: list[dict],
        cx: float,
        cy: float,
        rad: float,
        title: str,
        pct_text: str,
        accent: tuple[int, int, int],
        scale: float,
        bar_h: int,
        sub_text: str = "",
    ):
        h, w = frame.shape[:2]

        title_size = int(round(15 * scale))
        pct_size = int(round(26 * scale))
        sub_size = int(round(13 * scale))

        pad_x = int(round(12 * scale))
        pad_y = int(round(9 * scale))
        col_gap = int(round(14 * scale))
        row_gap = int(round(5 * scale))

        title_w, title_h, title_off = _text_metrics(title, title_size, True)
        pct_w, pct_h, pct_off = _text_metrics(pct_text, pct_size, True)
        if sub_text:
            sub_w, sub_h, sub_off = _text_metrics(sub_text, sub_size, False)
            left_w = max(title_w, sub_w)
            left_h = title_h + row_gap + sub_h
        else:
            sub_w, sub_h, sub_off = 0, 0, 0
            left_w = title_w
            left_h = title_h

        bw = pad_x * 2 + left_w + col_gap + pct_w
        bh = pad_y * 2 + max(left_h, pct_h)
        gap_from_ring = int(round(12 * scale))

        bx = int(max(10, min(w - bw - 10, cx - bw * 0.5)))
        by = int(max(12, min(h - bh - bar_h - 10, cy - rad - bh - gap_from_ring)))
        bx2 = min(w, bx + bw)
        by2 = min(h, by + bh)

        if bx2 > bx and by2 > by:
            roi = frame[by:by2, bx:bx2]
            dark_bg = np.full_like(roi, (14, 16, 22))
            frame[by:by2, bx:bx2] = cv2.addWeighted(dark_bg, 0.84, roi, 0.16, 0.0)

        border_t = max(1, int(round(scale * 0.65)))
        top_t = max(2, int(round(scale * 1.4)))
        cv2.rectangle(frame, (bx, by), (bx2, by2), accent, border_t)
        cv2.line(frame, (bx, by), (bx2, by), accent, top_t)

        left_top = by + (bh - left_h) // 2
        texts.append({
            "text": title,
            "pos": (bx + pad_x, left_top - title_off),
            "size": title_size,
            "color": accent,
            "bold": True,
        })
        if sub_text:
            texts.append({
                "text": sub_text,
                "pos": (bx + pad_x, left_top + title_h + row_gap - sub_off),
                "size": sub_size,
                "color": (215, 222, 236),
                "bold": False,
            })

        pct_x = bx + bw - pad_x - pct_w
        pct_y = by + (bh - pct_h) // 2 - pct_off
        texts.append({
            "text": pct_text,
            "pos": (pct_x, pct_y),
            "size": pct_size,
            "color": (255, 255, 255),
            "bold": True,
        })

    def process(self, frame: np.ndarray, hands: list, face=None) -> np.ndarray:
        h, w = frame.shape[:2]
        now = time.time()
        dt = max(0.001, min(0.1, now - self._last_t))
        self._last_t = now
        self._sample_metrics(now)

        # Единый масштаб шрифтов: крупно и одинаково читаемо и на 640x480, и на 1280x720+
        scale = max(1.05, min(3.2, w / 600.0))
        bar_text_size = int(round(16 * scale))
        bar_right_size = int(round(13 * scale))
        bar_h = min(h // 3, max(40, int(round(bar_text_size * 2.0))))

        draw_hud_corners(frame)

        cpu_pal = _palette_cpu(self._cpu_spiral.smooth_load if self._cpu_spiral.alpha > 0.05 else self._cpu_pct)
        ram_pal = _palette_ram(self._ram_spiral.smooth_load if self._ram_spiral.alpha > 0.05 else self._ram_pct)
        cpu_accent = cpu_pal[4]
        ram_accent = ram_pal[4]

        left_hand = None
        right_hand = None
        if len(hands) >= 2:
            ranked = sorted(hands[:2], key=lambda hd: sum(hd[i].x for i in (0, 5, 9, 13, 17)))
            left_hand, right_hand = ranked[0], ranked[1]
        elif len(hands) == 1:
            hx = sum(hands[0][i].x for i in (0, 5, 9, 13, 17)) / 5.0
            if hx < 0.5:
                left_hand = hands[0]
            else:
                right_hand = hands[0]

        cpu_target = None
        ram_target = None

        if left_hand is not None:
            dot_c = tuple(min(255, v + 40) for v in cpu_accent)
            draw_hand_skeleton(frame, left_hand, line_color=cpu_accent, dot_color=dot_c)
            cpu_target = self._palm_target(left_hand, w, h)

        if right_hand is not None:
            dot_r = tuple(min(255, v + 40) for v in ram_accent)
            draw_hand_skeleton(frame, right_hand, line_color=ram_accent, dot_color=dot_r)
            ram_target = self._palm_target(right_hand, w, h)

        self._cpu_spiral.update(cpu_target, self._cpu_pct, dt)
        self._ram_spiral.update(ram_target, self._ram_pct, dt)

        self._cpu_spiral.render(frame, cpu_pal, now)
        self._ram_spiral.render(frame, ram_pal, now)

        texts: list[dict] = []

        if self._cpu_spiral.alpha > 0.15 and self._cpu_spiral.cx is not None:
            cpu_sub = f"{self._cpu_freq_ghz:.1f} ГГц" if self._cpu_freq_ghz else ""
            self._draw_badge(
                frame,
                texts,
                self._cpu_spiral.cx,
                self._cpu_spiral.cy,
                self._cpu_spiral.radius,
                "ЦП",
                f"{int(round(self._cpu_pct))}%",
                cpu_accent,
                scale,
                bar_h,
                cpu_sub,
            )

        if self._ram_spiral.alpha > 0.15 and self._ram_spiral.cx is not None:
            ram_sub = f"{self._ram_used_gb:.1f} / {self._ram_total_gb:.0f} ГБ" if self._ram_total_gb > 0 else ""
            self._draw_badge(
                frame,
                texts,
                self._ram_spiral.cx,
                self._ram_spiral.cy,
                self._ram_spiral.radius,
                "ОЗУ",
                f"{int(round(self._ram_pct))}%",
                ram_accent,
                scale,
                bar_h,
                ram_sub,
            )

        # Крупная центрированная подсказка с подложкой, когда в кадре нет рук
        if left_hand is None and right_hand is None:
            hint = "Подними руки: левая — ЦП  |  правая — ОЗУ"
            hint_size = int(round(16 * scale))
            hint_w, hint_h, hint_off = _text_metrics(hint, hint_size, True)
            h_pad_x = int(round(14 * scale))
            h_pad_y = int(round(8 * scale))
            hx1 = max(10, (w - hint_w) // 2 - h_pad_x)
            hy1 = int(round(16 * scale))
            hx2 = min(w - 10, hx1 + hint_w + h_pad_x * 2)
            hy2 = min(h - bar_h - 10, hy1 + hint_h + h_pad_y * 2)
            if hx2 > hx1 and hy2 > hy1:
                h_roi = frame[hy1:hy2, hx1:hx2]
                frame[hy1:hy2, hx1:hx2] = cv2.addWeighted(
                    np.full_like(h_roi, (14, 16, 22)), 0.78, h_roi, 0.22, 0.0
                )
            texts.append({
                "text": hint,
                "pos": ((w - hint_w) // 2, hy1 + h_pad_y - hint_off),
                "size": hint_size,
                "color": (240, 245, 255),
                "bold": True,
            })

        # Нижняя строка телеметрии
        bar_y1 = h - bar_h
        bar_roi = frame[bar_y1:h, 0:w]
        frame[bar_y1:h, 0:w] = cv2.addWeighted(
            np.full_like(bar_roi, (12, 13, 18)), 0.86, bar_roi, 0.14, 0.0
        )

        demo_tag = "" if HAS_PSUTIL else "  [ДЕМО]"
        ram_info = f" ({self._ram_used_gb:.1f}/{self._ram_total_gb:.0f} ГБ)" if self._ram_total_gb > 0 else ""
        telemetry = f"ЦП {int(round(self._cpu_pct))}%   ОЗУ {int(round(self._ram_pct))}%{ram_info}{demo_tag}"
        side_pad = int(round(14 * scale))

        t_w, t_h, t_off = _text_metrics(telemetry, bar_text_size, True)
        texts.append({
            "text": telemetry,
            "pos": (side_pad, bar_y1 + (bar_h - t_h) // 2 - t_off),
            "size": bar_text_size,
            "color": (225, 248, 255),
            "bold": True,
        })

        right_label = "Левая: ЦП   Правая: ОЗУ"
        r_w, r_h, r_off = _text_metrics(right_label, bar_right_size, False)
        if side_pad + t_w + int(round(24 * scale)) + r_w + side_pad < w:
            texts.append({
                "text": right_label,
                "pos": (w - side_pad - r_w, bar_y1 + (bar_h - r_h) // 2 - r_off),
                "size": bar_right_size,
                "color": (180, 190, 210),
                "bold": False,
            })

        return draw_texts_ru(frame, texts)