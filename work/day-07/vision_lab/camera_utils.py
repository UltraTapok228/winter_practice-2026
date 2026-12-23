"""
Поиск доступных камер, автовыбор виртуальной камеры телефона («Связь с Windows»)
и открытие потока OpenCV с перебором бэкендов (MSMF / DSHOW).
Не зависит от модулей K.I.R.A.
"""

import sys
import time
import cv2

PHONE_CAMERA_KEYWORDS = (
    "virtual", "виртуальн", "phone", "mobile", "link", "connected",
    "android", "iphone", "pixel", "samsung", "galaxy",
    "s22", "s23", "s24", "s25", "s26",
    "xiaomi", "redmi", "poco", "oneplus", "huawei", "honor",
    "oppo", "realme", "droidcam", "iriun", "camo", "epoccam",
    "связь", "телефон", "мобильн",
)


def _backend_name(backend: int | None) -> str:
    if backend == cv2.CAP_MSMF:
        return "MSMF"
    if backend == cv2.CAP_DSHOW:
        return "DSHOW"
    return "AUTO"


def list_cameras(max_index: int = 5, active_cam: tuple[int, int | None] | None = None) -> list[dict]:
    """
    Возвращает список камер:
    [{"index": int, "name": str, "backend": int | None, "is_phone": bool}, ...]
    """
    cameras: list[dict] = []
    seen_names: set[str] = set()

    # 1. cv2-enumerate-cameras (видит реальные имена и не занимает поток)
    try:
        from cv2_enumerate_cameras import enumerate_cameras

        backends = (cv2.CAP_MSMF, cv2.CAP_DSHOW) if sys.platform == "win32" else (cv2.CAP_ANY,)
        for backend in backends:
            try:
                found = enumerate_cameras(backend)
            except Exception:
                continue
            for cam in found:
                raw_idx = int(cam.index)
                dev_idx = raw_idx % 100 if raw_idx >= 100 else raw_idx
                name = (cam.name or f"Camera {dev_idx}").strip()
                norm_name = name.lower()
                if norm_name in seen_names:
                    continue
                seen_names.add(norm_name)
                cameras.append({
                    "index": dev_idx,
                    "name": name,
                    "backend": backend,
                    "is_phone": any(k in norm_name for k in PHONE_CAMERA_KEYWORDS),
                })
        if cameras:
            return sorted(cameras, key=lambda c: (not c["is_phone"], c["index"]))
    except ImportError:
        pass
    except Exception as e:
        print(f"[Камеры]: Ошибка cv2-enumerate-cameras: {e}")

    # 2. Запасной вариант через pygrabber (DirectShow, Windows)
    if sys.platform == "win32":
        try:
            from pygrabber.dshow_graph import FilterGraph

            for idx, name in enumerate(FilterGraph().get_input_devices()):
                clean = (name or f"Camera {idx}").strip()
                low = clean.lower()
                cameras.append({
                    "index": idx,
                    "name": clean,
                    "backend": cv2.CAP_DSHOW,
                    "is_phone": any(k in low for k in PHONE_CAMERA_KEYWORDS),
                })
            if cameras:
                return sorted(cameras, key=lambda c: (not c["is_phone"], c["index"]))
        except ImportError:
            pass
        except Exception:
            pass

    # 3. Простой перебор индексов OpenCV, если пакеты не установлены
    active_idx = active_cam[0] if active_cam else None
    active_backend = active_cam[1] if active_cam else None
    default_backend = cv2.CAP_MSMF if sys.platform == "win32" else cv2.CAP_ANY

    for idx in range(max_index):
        if idx == active_idx:
            cameras.append({
                "index": idx,
                "name": f"Камера {idx} (активна)",
                "backend": active_backend if active_backend is not None else default_backend,
                "is_phone": False,
            })
            continue
        cap = cv2.VideoCapture(idx, default_backend)
        if not cap.isOpened():
            cap.release()
            cap = cv2.VideoCapture(idx, cv2.CAP_DSHOW if sys.platform == "win32" else cv2.CAP_ANY)
        if cap.isOpened():
            ok, _ = cap.read()
            cap.release()
            if ok:
                cameras.append({
                    "index": idx,
                    "name": f"Камера {idx}",
                    "backend": default_backend,
                    "is_phone": False,
                })
        else:
            cap.release()

    return cameras


def pick_preferred_camera(cameras: list[dict], prefer_phone: bool = True) -> dict | None:
    """Возвращает виртуальную камеру телефона (если найдена), иначе первую доступную."""
    if not cameras:
        return None
    if prefer_phone:
        for cam in cameras:
            if cam.get("is_phone"):
                return cam
    return cameras[0]


def open_capture(
    camera_index: int = 0,
    backend: int | None = None,
    width: int | None = None,
    height: int | None = None,
    warmup_tries: int = 20,
) -> cv2.VideoCapture | None:
    """Открывает камеру, пробуя приоритетный бэкенд, затем MSMF / DSHOW / AUTO."""
    candidates: list[int | None] = []
    if backend is not None and backend >= 0:
        candidates.append(backend)
    if sys.platform == "win32":
        for b in (cv2.CAP_MSMF, cv2.CAP_DSHOW, cv2.CAP_ANY):
            if b not in candidates:
                candidates.append(b)
    else:
        candidates.append(cv2.CAP_ANY)

    for b in candidates:
        bname = _backend_name(b)
        print(f"[Камеры]: Пробую открыть #{camera_index} ({bname})...")
        cap = cv2.VideoCapture(camera_index, b) if b is not None else cv2.VideoCapture(camera_index)
        if not cap.isOpened():
            print(f"[Камеры]: #{camera_index} ({bname}) — не открылась.")
            cap.release()
            continue

        if width:
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
        if height:
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)

        # Виртуальной камере телефона обычно нужно немного времени на первый кадр
        got_frame = False
        for _ in range(warmup_tries):
            ok, frame = cap.read()
            if ok and frame is not None and frame.size > 0:
                got_frame = True
                break
            time.sleep(0.1)

        if got_frame:
            h, w = frame.shape[:2]
            print(f"[Камеры]: Открыта камера #{camera_index} ({bname}, {w}x{h})")
            return cap

        print(f"[Камеры]: #{camera_index} ({bname}) — открылась, но не отдаёт кадры.")
        cap.release()

    return None