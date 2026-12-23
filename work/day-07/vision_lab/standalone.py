"""
Автономный запуск режимов vision_lab без K.I.R.A.
Обработка камеры, MediaPipe и мыши работает в отдельном потоке, чтобы перетаскивание
заголовка самого окна OpenCV не замораживало цикл и не подвешивало ЛКМ.
"""

import os
import queue
import sys
import threading
import time
import urllib.request
import cv2
import mediapipe as mp
from mediapipe.tasks import python as mp_python
from mediapipe.tasks.python import vision as mp_vision

from camera_utils import list_cameras, pick_preferred_camera, open_capture
from telemetry_galaxy import TelemetryGalaxyMode
from jarvis import JarvisMode
from galaxy import GalaxyMode
from audio_eq import AudioSpectrumAnalyzer
from player_mode import PlayerMode
from game_mode import GameMode
from mask_mode import MaskMode

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
MODELS_DIR = os.path.join(BASE_DIR, "models")
HAND_URL = "https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task"
FACE_URL = "https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task"
POSE_URL = "https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_lite/float16/1/pose_landmarker_lite.task"
LAB_KEYS = {"1", "2", "3", "4", "5"}


def _ensure_model(name: str, url: str) -> str:
    os.makedirs(MODELS_DIR, exist_ok=True)
    path = os.path.join(MODELS_DIR, name)
    if not os.path.exists(path):
        print(f"[Lab] Скачиваю {name}...")
        urllib.request.urlretrieve(url, path)
    return path


def _make_win_key_reader(window_title: str):
    """Читает клавиши независимо от раскладки (RU/EN), пока активно окно OpenCV."""
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
    user32.FindWindowW.restype = wintypes.HWND
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
    user32.GetAsyncKeyState.restype = ctypes.c_short

    vk_map = {
        0x1B: "ESC",
        0x20: "SPACE",
        0x43: "C",
        0x47: "G",
        0x4B: "K",
        0x4C: "L",
        0x4D: "M",
        0x50: "P",
        0x51: "Q",
        0x52: "R",
        0x54: "T",
        0x30: "0",
        0x31: "1",
        0x32: "2",
        0x33: "3",
        0x34: "4",
        0x35: "5",
    }
    prev = {vk: False for vk in vk_map}

    def poll() -> tuple[set[str], bool]:
        hwnd = user32.FindWindowW(None, window_title)
        has_hwnd = bool(hwnd)
        focused = has_hwnd and (user32.GetForegroundWindow() == hwnd)
        pressed: set[str] = set()
        for vk, name in vk_map.items():
            is_down = bool(user32.GetAsyncKeyState(vk) & 0x8000)
            if focused and is_down and not prev[vk]:
                pressed.add(name)
            prev[vk] = is_down
        return pressed, has_hwnd

    return poll


def _open_cam_entry(cam: dict) -> cv2.VideoCapture | None:
    is_phone = bool(cam.get("is_phone"))
    return open_capture(
        cam["index"],
        cam.get("backend"),
        width=None if is_phone else 1280,
        height=None if is_phone else 720,
        warmup_tries=35 if is_phone else 12,
    )


def main():
    stop_event = threading.Event()
    cmd_queue: queue.Queue[str] = queue.Queue()
    frame_lock = threading.Lock()
    shared = {"frame": None, "frame_id": 0, "error": None}

    def worker():
        modes = {
            "0": TelemetryGalaxyMode(),
            "1": JarvisMode(),
            "2": GalaxyMode(),
            "3": PlayerMode(show_cover_card=True),
            "4": GameMode(),
            "5": MaskMode(),
        }

        demo_dir = os.path.join(BASE_DIR, "demo_music")
        demo_files = (
            [
                os.path.join(demo_dir, f)
                for f in sorted(os.listdir(demo_dir))
                if f.lower().endswith((".mp3", ".wav", ".ogg"))
            ]
            if os.path.isdir(demo_dir)
            else []
        )
        demo_tracks = (
            [{"title": os.path.splitext(os.path.basename(p))[0], "artist": "demo_music", "path": p} for p in demo_files]
            if demo_files
            else [
                {"title": "Полночь", "artist": "Demo Synth", "path": ""},
                {"title": "Кибер-Волна", "artist": "Demo Synth", "path": ""},
                {"title": "Ночной Город", "artist": "Demo Synth", "path": ""},
            ]
        )
        demo_idx = 0
        demo_playing = True
        demo_vol = 80
        demo_pos_ms = 0.0
        demo_eq = AudioSpectrumAnalyzer()
        demo_last_t = time.time()

        def _sync_demo_player():
            tr = demo_tracks[demo_idx]
            modes["3"].set_track_info(tr["title"], tr["artist"], demo_playing, demo_vol)
            if tr["path"]:
                demo_eq.start(tr["path"])
            else:
                demo_eq.set_demo_mode(True)

        _sync_demo_player()

        active = "0"
        labs_enabled = True
        hand_lm = None
        face_lm = None
        pose_lm = None
        cap = None

        try:
            hand_lm = mp_vision.HandLandmarker.create_from_options(
                mp_vision.HandLandmarkerOptions(
                    base_options=mp_python.BaseOptions(
                        model_asset_path=_ensure_model("hand_landmarker.task", HAND_URL)
                    ),
                    num_hands=2,
                    min_hand_detection_confidence=0.6,
                    min_hand_presence_confidence=0.6,
                    min_tracking_confidence=0.6,
                )
            )

            cameras = list_cameras()
            print("[Lab] Найденные камеры:")
            for i, c in enumerate(cameras):
                mark = " <- телефон" if c.get("is_phone") else ""
                print(f"  [{i}] #{c['index']} {c['name']}{mark}")

            candidates = []
            pref = pick_preferred_camera(cameras, prefer_phone=True)
            if pref:
                candidates.append(pref)
            for cam in cameras:
                if not any(c["index"] == cam["index"] and c["backend"] == cam["backend"] for c in candidates):
                    candidates.append(cam)

            active_cam_i = 0
            if candidates:
                for cam in candidates:
                    if stop_event.is_set():
                        return
                    cap = _open_cam_entry(cam)
                    if cap is not None:
                        active_cam_i = cameras.index(cam)
                        break
            else:
                cap = open_capture(0, width=1280, height=720)

            if cap is None:
                shared["error"] = "Не удалось открыть ни одну камеру (закройте приложение «Камера» Windows)."
                stop_event.set()
                return

            print(
                "[Lab] Клавиши: [0]/[T] ЦП/ОЗУ | [1] JARVIS | [2] Галактика | [3] Плеер | "
                "[4] Игра ([G]/[R]) | [5] Маска ([M] вид, [P] снимок) | "
                "[L] Labs | [K] калибр. | [C] камера | [Space] пауза | [Q/ESC] выход"
            )

            while not stop_event.is_set():
                while True:
                    try:
                        cmd = cmd_queue.get_nowait()
                    except queue.Empty:
                        break

                    if cmd == "T":
                        cmd = "0"

                    mode = modes[active]
                    if cmd == "SPACE":
                        if hasattr(mode, "set_paused"):
                            new_paused = not getattr(mode, "paused", False)
                            mode.set_paused(new_paused)
                            print(f"[Lab] Пауза аэромыши: {'ВКЛ' if new_paused else 'ВЫКЛ'}")
                    elif cmd == "K":
                        if hasattr(mode, "start_calibration"):
                            mode.start_calibration()
                        else:
                            print("[Lab] У текущего режима нет калибровки.")
                    elif cmd == "L":
                        labs_enabled = not labs_enabled
                        print(f"[Lab] Категория Labs: {'ВКЛ' if labs_enabled else 'ВЫКЛ'}")
                        if not labs_enabled and active in LAB_KEYS:
                            if hasattr(modes[active], "release"):
                                modes[active].release()
                            active = "0"
                            print(f"[Lab] Режим переключён на: {modes[active].NAME}")
                    elif cmd == "C":
                        if len(cameras) <= 1:
                            print("[Lab] Других камер не найдено.")
                        else:
                            if hasattr(mode, "release"):
                                mode.release()
                            switched = False
                            for step in range(1, len(cameras)):
                                next_i = (active_cam_i + step) % len(cameras)
                                next_cam = cameras[next_i]
                                print(f"[Lab] Пробую переключить на: #{next_cam['index']} {next_cam['name']}...")
                                new_cap = _open_cam_entry(next_cam)
                                if new_cap is not None:
                                    cap.release()
                                    cap = new_cap
                                    active_cam_i = next_i
                                    print(f"[Lab] Переключено на: #{next_cam['index']} {next_cam['name']}")
                                    switched = True
                                    break
                            if not switched:
                                print("[Lab] Не удалось переключиться ни на одну другую камеру.")
                    elif cmd == "G":
                        if hasattr(mode, "toggle_submode"):
                            mode.toggle_submode()
                    elif cmd == "R":
                        if hasattr(mode, "restart"):
                            mode.restart()
                    elif cmd == "M":
                        if hasattr(mode, "cycle_preset"):
                            mode.cycle_preset()
                    elif cmd == "P":
                        if hasattr(mode, "request_snapshot"):
                            mode.request_snapshot()
                    elif cmd in ("0", "1", "2", "3", "4", "5"):
                        if cmd in LAB_KEYS and not labs_enabled:
                            print("[Lab] Режим скрыт в Labs. Нажми [L], чтобы включить Labs.")
                        elif cmd in modes:
                            if cmd == active:
                                print(f"[Lab] Режим '{modes[cmd].NAME}' уже активен.")
                            else:
                                if hasattr(modes[active], "release"):
                                    modes[active].release()
                                active = cmd
                                print(f"[Lab] Режим: {modes[active].NAME}")
                        else:
                            print(f"[Lab] Режим {cmd} пока не добавлен.")

                ret, frame = cap.read()
                if not ret:
                    time.sleep(0.01)
                    continue

                frame = cv2.flip(frame, 1)
                rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                mp_img = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)

                mode = modes[active]
                hands = hand_lm.detect(mp_img).hand_landmarks or []
                face = None
                if mode.NEED_FACE:
                    if face_lm is None:
                        face_lm = mp_vision.FaceLandmarker.create_from_options(
                            mp_vision.FaceLandmarkerOptions(
                                base_options=mp_python.BaseOptions(
                                    model_asset_path=_ensure_model("face_landmarker.task", FACE_URL)
                                ),
                                num_faces=1,
                            )
                        )
                    f_res = face_lm.detect(mp_img)
                    if f_res.face_landmarks:
                        face = f_res.face_landmarks[0]

                pose = None
                if getattr(mode, "NEED_POSE", False):
                    if pose_lm is None:
                        try:
                            pose_lm = mp_vision.PoseLandmarker.create_from_options(
                                mp_vision.PoseLandmarkerOptions(
                                    base_options=mp_python.BaseOptions(
                                        model_asset_path=_ensure_model("pose_landmarker_lite.task", POSE_URL)
                                    ),
                                    num_poses=1,
                                    min_pose_detection_confidence=0.5,
                                    min_pose_presence_confidence=0.5,
                                    min_tracking_confidence=0.5,
                                )
                            )
                        except Exception as e:
                            print(f"[Lab] Pose не загрузился ({e}) — игра работает по рукам.")
                            pose_lm = False
                    if pose_lm:
                        p_res = pose_lm.detect(mp_img)
                        if p_res.pose_landmarks:
                            pose = p_res.pose_landmarks[0]

                now_eq = time.time()
                if active == "3":
                    if demo_playing:
                        demo_pos_ms += min(0.2, now_eq - demo_last_t) * 1000.0
                    modes["3"].set_eq_bands(demo_eq.get_bands(int(demo_pos_ms), is_playing=demo_playing))
                demo_last_t = now_eq

                if getattr(mode, "NEED_POSE", False):
                    out_frame = mode.process(frame, hands, face, pose=pose)
                else:
                    out_frame = mode.process(frame, hands, face)

                if active == "3":
                    for action, value in modes["3"].pop_events():
                        if action == "NEXT":
                            demo_idx = (demo_idx + 1) % len(demo_tracks)
                            demo_pos_ms = 0.0
                            _sync_demo_player()
                            print(f"[Lab] След. трек: {demo_tracks[demo_idx]['title']}")
                        elif action == "PREV":
                            demo_idx = (demo_idx - 1) % len(demo_tracks)
                            demo_pos_ms = 0.0
                            _sync_demo_player()
                            print(f"[Lab] Пред. трек: {demo_tracks[demo_idx]['title']}")
                        elif action == "TOGGLE_PAUSE":
                            demo_playing = not demo_playing
                            modes["3"].set_playing(demo_playing)
                            print(f"[Lab] Плеер: {'Играет' if demo_playing else 'Пауза'}")
                        elif action == "VOLUME":
                            demo_vol = int(value)
                elif active in ("4", "5"):
                    for action, value in modes[active].pop_events():
                        if action == "RPS_RESULT":
                            print(f"[КНБ]: {value}")
                        elif action == "MASK_SNAPSHOT":
                            print(f"[Маска] Снимок сохранён: {value}")

                with frame_lock:
                    shared["frame"] = out_frame
                    shared["frame_id"] += 1
        except Exception as e:
            shared["error"] = f"Ошибка рабочего потока: {e}"
            stop_event.set()
        finally:
            demo_eq.stop()
            for m in modes.values():
                if hasattr(m, "release"):
                    m.release()
            if cap is not None:
                cap.release()
            if hand_lm is not None:
                hand_lm.close()
            if face_lm is not None:
                face_lm.close()
            if pose_lm:
                pose_lm.close()

    t = threading.Thread(target=worker, daemon=True)
    t.start()

    win = "Vision Lab (Day 07)"
    cv2.namedWindow(win, cv2.WINDOW_NORMAL)
    cv2.resizeWindow(win, 960, 540)
    poll_win_keys = _make_win_key_reader(win) if sys.platform == "win32" else None
    last_frame_id = -1

    try:
        while not stop_event.is_set():
            frame_to_show = None
            with frame_lock:
                if shared["frame"] is not None and shared["frame_id"] != last_frame_id:
                    frame_to_show = shared["frame"]
                    last_frame_id = shared["frame_id"]

            if frame_to_show is not None:
                cv2.imshow(win, frame_to_show)

            raw_key = cv2.waitKey(10) & 0xFF
            try:
                if cv2.getWindowProperty(win, cv2.WND_PROP_VISIBLE) < 1:
                    break
            except cv2.error:
                break

            actions: set[str] = set()
            use_waitkey = True
            if poll_win_keys is not None:
                actions, has_hwnd = poll_win_keys()
                use_waitkey = not has_hwnd

            if use_waitkey and raw_key != 255:
                if raw_key == 27:
                    actions.add("ESC")
                elif raw_key in (ord("q"), ord("Q")):
                    actions.add("Q")
                elif raw_key == ord(" "):
                    actions.add("SPACE")
                elif raw_key in (ord("c"), ord("C")):
                    actions.add("C")
                elif raw_key in (ord("g"), ord("G")):
                    actions.add("G")
                elif raw_key in (ord("k"), ord("K")):
                    actions.add("K")
                elif raw_key in (ord("l"), ord("L")):
                    actions.add("L")
                elif raw_key in (ord("m"), ord("M")):
                    actions.add("M")
                elif raw_key in (ord("p"), ord("P")):
                    actions.add("P")
                elif raw_key in (ord("r"), ord("R")):
                    actions.add("R")
                elif raw_key in (ord("t"), ord("T")):
                    actions.add("T")
                elif 48 <= raw_key <= 57:
                    actions.add(chr(raw_key))

            if "ESC" in actions or "Q" in actions:
                break

            for act in actions:
                cmd_queue.put(act)
    finally:
        stop_event.set()
        t.join(timeout=3.0)
        cv2.destroyAllWindows()
        if shared["error"]:
            print(f"[Ошибка] {shared['error']}")


if __name__ == "__main__":
    main()