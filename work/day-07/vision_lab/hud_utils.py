"""
Утилиты отрисовки кириллицы, угловых рамок HUD, скелета руки и настроек Labs.
Не зависит от модулей K.I.R.A.
"""

import json
import os
import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

HAND_CONNECTIONS = [
    (0, 1), (1, 2), (2, 3), (3, 4),
    (0, 5), (5, 6), (6, 7), (7, 8),
    (5, 9), (9, 10), (10, 11), (11, 12),
    (9, 13), (13, 14), (14, 15), (15, 16),
    (13, 17), (17, 18), (18, 19), (19, 20), (0, 17),
]

LABS_CONFIG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "labs_config.json")
DEFAULT_LABS_FLAGS: dict[str, bool] = {
    "jarvis": False,
    "galaxy": False,
    "player": False,
    "game": False,
    "mask": False
}

_FONT_CACHE: dict[tuple[int, bool], ImageFont.FreeTypeFont] = {}


def load_labs_config() -> dict[str, bool]:
    """Читает флаги отдельных функций Labs (совместимо со старым ключом labs_enabled)."""
    cfg = dict(DEFAULT_LABS_FLAGS)
    if not os.path.exists(LABS_CONFIG_PATH):
        return cfg
    try:
        with open(LABS_CONFIG_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            legacy = data.get("labs_enabled")
            for key in DEFAULT_LABS_FLAGS:
                if key in data:
                    cfg[key] = bool(data[key])
                elif isinstance(legacy, bool):
                    cfg[key] = legacy
    except Exception:
        pass
    return cfg


def save_labs_config(config: dict[str, bool]) -> None:
    clean = {key: bool(config.get(key, False)) for key in DEFAULT_LABS_FLAGS}
    try:
        with open(LABS_CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(clean, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"[VisionLab] Не удалось сохранить labs_config.json: {e}")


def set_lab_feature_enabled(feature_key: str, enabled: bool) -> dict[str, bool]:
    cfg = load_labs_config()
    if feature_key in cfg:
        cfg[feature_key] = bool(enabled)
        save_labs_config(cfg)
    return cfg


def _get_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    key = (size, bold)
    if key in _FONT_CACHE:
        return _FONT_CACHE[key]

    candidates = (
        ["consolab.ttf", "segoeuib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf"]
        if bold
        else ["consola.ttf", "segoeui.ttf", "arial.ttf", "DejaVuSans.ttf"]
    )
    font = None
    for name in candidates:
        try:
            font = ImageFont.truetype(name, size)
            break
        except OSError:
            continue
    if font is None:
        font = ImageFont.load_default()
    _FONT_CACHE[key] = font
    return font


def draw_texts_ru(frame: np.ndarray, items: list[dict]) -> np.ndarray:
    """Пакетная отрисовка кириллицы за один проход BGR<->RGB."""
    if not items:
        return frame
    pil_img = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
    draw = ImageDraw.Draw(pil_img)
    for item in items:
        bgr = item.get("color", (255, 255, 255))
        rgb = (bgr[2], bgr[1], bgr[0])
        draw.text(
            item["pos"],
            item["text"],
            font=_get_font(item.get("size", 18), item.get("bold", False)),
            fill=rgb,
        )
    return cv2.cvtColor(np.array(pil_img), cv2.COLOR_RGB2BGR)


def draw_hud_corners(frame: np.ndarray, color=(230, 230, 230), length: int = 22, pad: int = 14):
    h, w = frame.shape[:2]
    t = 2
    cv2.line(frame, (pad, pad), (pad + length, pad), color, t)
    cv2.line(frame, (pad, pad), (pad, pad + length), color, t)
    cv2.line(frame, (w - pad, pad), (w - pad - length, pad), color, t)
    cv2.line(frame, (w - pad, pad), (w - pad, pad + length), color, t)
    cv2.line(frame, (pad, h - pad), (pad + length, h - pad), color, t)
    cv2.line(frame, (pad, h - pad), (pad, h - pad - length), color, t)
    cv2.line(frame, (w - pad, h - pad), (w - pad - length, h - pad), color, t)
    cv2.line(frame, (w - pad, h - pad), (w - pad, h - pad - length), color, t)


def draw_hand_skeleton(frame: np.ndarray, hand_lms, line_color=(80, 230, 140), dot_color=(120, 255, 190)):
    h, w = frame.shape[:2]
    pts = [(int(p.x * w), int(p.y * h)) for p in hand_lms]
    for a, b in HAND_CONNECTIONS:
        cv2.line(frame, pts[a], pts[b], line_color, 1, cv2.LINE_AA)
    for x, y in pts:
        cv2.circle(frame, (x, y), 3, dot_color, -1, cv2.LINE_AA)
    return pts