"""
Опыт 1.1 «JARVIS»: аэромышь с наведением по костяшкам, калибровкой (K),
стабильным Drag & Drop и двойным тапом для открытия файлов/ярлыков.
Жесты:
  • Наведение — центр между костяшками 05 и 09 (не сбивается при сгибании пальцев)
  • 04 + 08 (1 тап) — ЛКМ
  • 04 + 08 (2 тапа) — 2x ЛКМ (открыть ярлык/папку, без зажатия)
  • 04 + 08 (сложить и потянуть / удержать) — Drag & Drop до разжатия пальцев
  • 04 + 16 (тап) — ПКМ
  • 04 + 12 (тап) — СКМ (клик колёсиком)
  • 08 + 12 вверх (остальные согнуты) — прокрутка (колёсико)
  • Клавиша K — 3-шаговая калибровка зазоров (сохраняется в jarvis_calibration.json)
"""

from collections import deque
import ctypes
import json
import math
import os
import sys
import time
import cv2
import numpy as np
import pyautogui

try:
    from .hud_utils import draw_hand_skeleton, draw_hud_corners, draw_texts_ru
except ImportError:
    from hud_utils import draw_hand_skeleton, draw_hud_corners, draw_texts_ru

pyautogui.PAUSE = 0
pyautogui.FAILSAFE = False

MOUSEEVENTF_WHEEL = 0x0800
MOUSEEVENTF_HWHEEL = 0x1000
CALIB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "jarvis_calibration.json")


def _send_wheel(delta_y: int = 0, delta_x: int = 0):
    """Вертикальная и горизонтальная прокрутка (на Windows — через Win32 API)."""
    if sys.platform == "win32":
        user32 = ctypes.windll.user32
        if delta_y:
            user32.mouse_event(MOUSEEVENTF_WHEEL, 0, 0, ctypes.c_uint32(int(delta_y)).value, 0)
        if delta_x:
            user32.mouse_event(MOUSEEVENTF_HWHEEL, 0, 0, ctypes.c_uint32(int(delta_x)).value, 0)
    else:
        if delta_y:
            steps = int(delta_y / 120) or (1 if delta_y > 0 else -1)
            pyautogui.scroll(steps)
        if delta_x:
            steps = int(delta_x / 120) or (1 if delta_x > 0 else -1)
            pyautogui.hscroll(steps)


class JarvisMode:
    NAME = "1.1 JARVIS · Аэромышь"
    NEED_FACE = False

    # Базовые пороги (перезаписываются файлом jarvis_calibration.json после нажатия K)
    DEFAULT_THRESHOLDS = {
        "grab_on": 0.31,
        "grab_off": 0.41,
        "rclick_on": 0.30,
        "rclick_off": 0.40,
        "mclick_on": 0.25,
        "mclick_off": 0.36,
    }

    # Тайминги жестов (секунды)
    DOUBLE_TAP_WINDOW_SEC = 0.45    # комфортное окно для 2-го тапа в воздухе
    HOLD_TO_DRAG_SEC = 0.42         # удержание на месте -> Drag & Drop
    DRAG_RELEASE_CONFIRM_SEC = 0.11 # антидребезг разжатия (защита от 1-кадровых срывов)
    DRAG_LOST_GRACE_SEC = 0.22      # удержание ЛКМ при краткой потере руки из-за смаза
    RCLICK_CONFIRM_SEC = 0.045
    MCLICK_CONFIRM_SEC = 0.065
    RCLICK_COOLDOWN = 0.45
    MCLICK_COOLDOWN = 0.55
    SAME_SPOT_RADIUS_PX = 180.0
    CLICK_LOOKBACK_SEC = 0.07

    # Настройки калибровки (подготовка + замер)
    CALIB_PREP_SEC = 1.0
    CALIB_SAMPLE_SEC = 1.2
    CALIB_STEPS = (
        ("OPEN", "Расслабь руку (пальцы врозь)"),
        ("PINCH_L", "Соедини большой + указательный (ЛКМ)"),
        ("PINCH_R", "Соедини большой + безымянный (ПКМ)"),
    )

    # Настройки прокрутки (указательный + средний вверх)
    NATURAL_SCROLL = True
    SCROLL_HOLD_ENTER_SEC = 0.09
    SCROLL_SENS_Y = 2600.0
    SCROLL_SENS_X = 2400.0
    SCROLL_DEADZONE = 0.0025
    SCROLL_MIN_STEP = 30

    # Активная зона для костяшек (05 + 09)/2
    ZONE_X = (0.20, 0.80)
    ZONE_Y = (0.26, 0.82)
    DEADZONE_PX = 4.0

    def __init__(self):
        self.screen_w, self.screen_h = pyautogui.size()
        # Порог явного потягивания от точки касания (~105 px на FullHD / ~42 px на кадре 1280)
        self.drag_start_px = max(85.0, self.screen_w * 0.055)

        self.grab_on = self.DEFAULT_THRESHOLDS["grab_on"]
        self.grab_off = self.DEFAULT_THRESHOLDS["grab_off"]
        self.rclick_on = self.DEFAULT_THRESHOLDS["rclick_on"]
        self.rclick_off = self.DEFAULT_THRESHOLDS["rclick_off"]
        self.mclick_on = self.DEFAULT_THRESHOLDS["mclick_on"]
        self.mclick_off = self.DEFAULT_THRESHOLDS["mclick_off"]
        self.open_l = 0.72
        self.calibrated = False
        self._load_calibration()

        self.cur_x = None
        self.cur_y = None
        self.left_down = False
        self.paused = False

        # Буфер последних позиций курсора + отслеживание скорости сближения пальцев
        self._pos_history: deque[tuple[float, float, float]] = deque(maxlen=15)
        self._prev_ratio_idx = None
        self._prev_ratio_ring = None
        self._prev_ratio_t = 0.0

        # Автомат состояний ЛКМ (04 + 08): IDLE | FIRST_DOWN | DRAGGING | DOUBLE_WAIT
        self._pinch_state = "IDLE"
        self._pinch_down_t = 0.0
        self._pinch_anchor_raw = (0.0, 0.0)
        self._click_pos = (0, 0)
        self._pending_click_t = 0.0
        self._pending_click_pos = (0, 0)
        self._drag_release_t = 0.0
        self._hand_lost_t = 0.0

        # ПКМ (04 + 16)
        self._rclick_hold_t = 0.0
        self._rclick_armed = True
        self._last_rclick_t = 0.0

        # СКМ (04 + 12)
        self._mclick_hold_t = 0.0
        self._mclick_armed = True
        self._last_mclick_t = 0.0

        # Прокрутка (08 + 12 вверх)
        self._scroll_candidate_t = 0.0
        self._scroll_active = False
        self._scroll_prev = None
        self._scroll_acc_x = 0.0
        self._scroll_acc_y = 0.0
        self._last_scroll_dir = ""

        # Калибровка
        self._calibrating = False
        self._calib_step_idx = 0
        self._calib_step_start = 0.0
        self._calib_samples: dict[str, list[float]] = {}

        # Визуальная вспышка последнего действия
        self._flash_text = ""
        self._flash_color = (255, 229, 0)
        self._flash_until = 0.0
        self._last_move_pos = None

    def _get_drag_off(self) -> float:
        """Более широкий порог отпускания во время перетаскивания (снижает случайные срывы)."""
        upper_safe = max(self.grab_off + 0.02, self.open_l - 0.06)
        return min(upper_safe, max(self.grab_off + 0.06, self.grab_on + 0.14))

    def _load_calibration(self):
        if not os.path.exists(CALIB_PATH):
            return
        try:
            with open(CALIB_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
            for key in self.DEFAULT_THRESHOLDS:
                if key in data:
                    setattr(self, key, float(data[key]))
            if "open_l" in data:
                self.open_l = float(data["open_l"])
            else:
                self.open_l = max(0.72, self.grab_off + 0.20)
            self.calibrated = True
            print(
                f"[JARVIS] Загружена калибровка: "
                f"ЛКМ {self.grab_on:.2f}/{self.grab_off:.2f} (Drag off {self._get_drag_off():.2f}), "
                f"ПКМ {self.rclick_on:.2f}/{self.rclick_off:.2f}"
            )
        except Exception as e:
            print(f"[JARVIS] Не удалось прочитать калибровку: {e}")

    def _save_calibration(self):
        data = {
            "grab_on": round(self.grab_on, 3),
            "grab_off": round(self.grab_off, 3),
            "rclick_on": round(self.rclick_on, 3),
            "rclick_off": round(self.rclick_off, 3),
            "mclick_on": round(self.mclick_on, 3),
            "mclick_off": round(self.mclick_off, 3),
            "open_l": round(self.open_l, 3),
        }
        try:
            with open(CALIB_PATH, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            print(f"[JARVIS] Калибровка сохранена в {CALIB_PATH}")
        except Exception as e:
            print(f"[JARVIS] Ошибка сохранения калибровки: {e}")

    def start_calibration(self):
        """Запускает 3-шаговую калибровку зазоров (ЛКМ и ПКМ)."""
        self.release(reason="запуск калибровки")
        self._calibrating = True
        self._calib_step_idx = 0
        self._calib_step_start = time.time()
        self._calib_samples = {"open_l": [], "open_r": [], "open_m": [], "pinch_l": [], "pinch_r": []}
        print("[JARVIS] Калибровка запущена: следуй подсказкам на экране.")

    def set_paused(self, paused: bool):
        self.paused = bool(paused)
        if self.paused:
            self.release(reason="пауза")

    def release(self, reason: str = ""):
        """Безопасно сбрасывает зажатую ЛКМ и все временные состояния."""
        if self.left_down:
            if reason:
                print(f"[JARVIS] Drag отпущен ({reason})")
            try:
                pyautogui.mouseUp(button="left")
            except Exception:
                pass
            self.left_down = False

        self._pinch_state = "IDLE"
        self._pinch_anchor_raw = (0.0, 0.0)
        self._pending_click_t = 0.0
        self._drag_release_t = 0.0
        self._hand_lost_t = 0.0
        self._rclick_hold_t = 0.0
        self._rclick_armed = True
        self._mclick_hold_t = 0.0
        self._mclick_armed = True
        self._scroll_candidate_t = 0.0
        self._scroll_active = False
        self._scroll_prev = None
        self._scroll_acc_x = 0.0
        self._scroll_acc_y = 0.0
        self._last_scroll_dir = ""
        self._prev_ratio_idx = None
        self._prev_ratio_ring = None
        self._pos_history.clear()
        self.cur_x = None
        self.cur_y = None
        self._last_move_pos = None

    def _clamp_screen(self, x: float, y: float) -> tuple[int, int]:
        ix = max(2, min(self.screen_w - 3, int(round(x))))
        iy = max(2, min(self.screen_h - 3, int(round(y))))
        return ix, iy

    def _get_stable_click_pos(self, now: float) -> tuple[int, int]:
        """Возвращает позицию курсора ~70 мс назад, чтобы уменьшить рывок перед тапом."""
        target_t = now - self.CLICK_LOOKBACK_SEC
        chosen = None
        for t, px, py in reversed(self._pos_history):
            if t <= target_t:
                chosen = (px, py)
                break
        if chosen is None:
            if self._pos_history:
                _, px, py = self._pos_history[0]
                chosen = (px, py)
            else:
                chosen = (self.cur_x or 0.0, self.cur_y or 0.0)
        return self._clamp_screen(chosen[0], chosen[1])

    def _map_to_screen(self, norm_x: float, norm_y: float) -> tuple[float, float]:
        x0, x1 = self.ZONE_X
        y0, y1 = self.ZONE_Y
        nx = max(0.0, min(1.0, (norm_x - x0) / (x1 - x0)))
        ny = max(0.0, min(1.0, (norm_y - y0) / (y1 - y0)))
        return nx * (self.screen_w - 1), ny * (self.screen_h - 1)

    def _move_cursor_safe(self, x: float, y: float):
        ix, iy = self._clamp_screen(x, y)
        if self._last_move_pos != (ix, iy):
            try:
                pyautogui.moveTo(ix, iy)
                self._last_move_pos = (ix, iy)
            except Exception:
                pass

    def _dist(self, p1, p2) -> float:
        return math.hypot(p1.x - p2.x, p1.y - p2.y)

    def _is_finger_up(self, hand, tip_idx: int, pip_idx: int) -> bool:
        wrist = hand[0]
        return (
            hand[tip_idx].y < hand[pip_idx].y - 0.015
            and self._dist(hand[tip_idx], wrist) > self._dist(hand[pip_idx], wrist) * 1.05
        )

    def _flash(self, text: str, color: tuple[int, int, int], now: float, duration: float = 0.35):
        self._flash_text = text
        self._flash_color = color
        self._flash_until = now + duration

    def _flush_pending_click(self, now: float, force: bool = False):
        if self._pending_click_t > 0.0 and (force or (now - self._pending_click_t) > self.DOUBLE_TAP_WINDOW_SEC):
            ix, iy = self._pending_click_pos
            self._pending_click_t = 0.0
            self._flash("ЛКМ", (100, 255, 160), now, 0.28)
            try:
                pyautogui.click(ix, iy, button="left")
            except Exception:
                pass

    def _update_scroll(self, hand, now: float):
        sx = (hand[8].x + hand[12].x) / 2.0
        sy = (hand[8].y + hand[12].y) / 2.0
        if self._scroll_prev is None:
            self._scroll_prev = (sx, sy)
            return

        dx = sx - self._scroll_prev[0]
        dy = sy - self._scroll_prev[1]
        self._scroll_prev = (sx, sy)

        if abs(dy) < self.SCROLL_DEADZONE:
            dy = 0.0
        if abs(dx) < self.SCROLL_DEADZONE:
            dx = 0.0

        sign = 1.0 if self.NATURAL_SCROLL else -1.0
        self._scroll_acc_y += dy * self.SCROLL_SENS_Y * sign
        self._scroll_acc_x += -dx * self.SCROLL_SENS_X * sign

        send_y = 0
        send_x = 0
        if abs(self._scroll_acc_y) >= self.SCROLL_MIN_STEP:
            send_y = int(self._scroll_acc_y)
            self._scroll_acc_y -= send_y
        if abs(self._scroll_acc_x) >= self.SCROLL_MIN_STEP:
            send_x = int(self._scroll_acc_x)
            self._scroll_acc_x -= send_x

        if send_y or send_x:
            _send_wheel(delta_y=send_y, delta_x=send_x)
            if abs(send_y) >= abs(send_x):
                self._last_scroll_dir = "↑" if send_y > 0 else "↓"
            else:
                self._last_scroll_dir = "→" if send_x > 0 else "←"
            self._flash(f"Скролл {self._last_scroll_dir}", (60, 190, 255), now, 0.25)

    def _reset_scroll(self):
        self._scroll_candidate_t = 0.0
        self._scroll_active = False
        self._scroll_prev = None
        self._scroll_acc_x = 0.0
        self._scroll_acc_y = 0.0
        self._last_scroll_dir = ""

    def _process_calibration(self, frame: np.ndarray, hands: list, now: float) -> np.ndarray:
        h, w = frame.shape[:2]
        draw_hud_corners(frame, color=(0, 229, 255))

        step_code, step_title = self.CALIB_STEPS[self._calib_step_idx]
        elapsed = now - self._calib_step_start
        total_step = self.CALIB_PREP_SEC + self.CALIB_SAMPLE_SEC
        texts = []

        ratio_idx = ratio_ring = ratio_mid = None
        if hands:
            pts = draw_hand_skeleton(frame, hands[0])
            thumb_pt, index_pt, mid_pt, ring_pt = pts[4], pts[8], pts[12], pts[16]
            wrist_pt, mid_mcp_pt = pts[0], pts[9]
            palm_px = max(1.0, math.hypot(wrist_pt[0] - mid_mcp_pt[0], wrist_pt[1] - mid_mcp_pt[1]))

            ratio_idx = math.hypot(thumb_pt[0] - index_pt[0], thumb_pt[1] - index_pt[1]) / palm_px
            ratio_mid = math.hypot(thumb_pt[0] - mid_pt[0], thumb_pt[1] - mid_pt[1]) / palm_px
            ratio_ring = math.hypot(thumb_pt[0] - ring_pt[0], thumb_pt[1] - ring_pt[1]) / palm_px

            line_target = index_pt if step_code == "PINCH_L" else (ring_pt if step_code == "PINCH_R" else None)
            if line_target:
                cv2.line(frame, thumb_pt, line_target, (0, 229, 255), 2, cv2.LINE_AA)
            cv2.circle(frame, thumb_pt, 5, (255, 255, 255), -1, cv2.LINE_AA)
            cv2.circle(frame, index_pt, 5, (100, 255, 160), -1, cv2.LINE_AA)
            cv2.circle(frame, ring_pt, 5, (255, 140, 255), -1, cv2.LINE_AA)
        else:
            self._calib_step_start = now

        recording = hands and elapsed >= self.CALIB_PREP_SEC
        if recording and ratio_idx is not None:
            if step_code == "OPEN":
                self._calib_samples["open_l"].append(ratio_idx)
                self._calib_samples["open_r"].append(ratio_ring)
                self._calib_samples["open_m"].append(ratio_mid)
            elif step_code == "PINCH_L":
                self._calib_samples["pinch_l"].append(ratio_idx)
            elif step_code == "PINCH_R":
                self._calib_samples["pinch_r"].append(ratio_ring)

        if hands and elapsed >= total_step:
            self._calib_step_idx += 1
            self._calib_step_start = now
            if self._calib_step_idx >= len(self.CALIB_STEPS):
                self._finish_calibration(now)

        bw, bh = min(w - 28, 460), 96
        bx, by = (w - bw) // 2, 22
        overlay = frame.copy()
        cv2.rectangle(overlay, (bx, by), (bx + bw, by + bh), (14, 16, 22), -1)
        frame = cv2.addWeighted(overlay, 0.85, frame, 0.15, 0)
        bar_color = (100, 255, 160) if recording else (255, 229, 0)
        cv2.rectangle(frame, (bx, by), (bx + bw, by + bh), bar_color, 1)

        prog = max(0.0, min(1.0, elapsed / total_step)) if hands else 0.0
        cv2.rectangle(frame, (bx + 14, by + bh - 18), (bx + bw - 14, by + bh - 10), (45, 50, 65), -1)
        cv2.rectangle(
            frame,
            (bx + 14, by + bh - 18),
            (bx + 14 + int((bw - 28) * prog), by + bh - 10),
            bar_color,
            -1,
        )

        phase_str = "ПОКАЖИ РУКУ" if not hands else ("ЗАМЕР..." if recording else "ПРИГОТОВЬСЯ...")
        texts.append({
            "text": f"КАЛИБРОВКА {min(self._calib_step_idx + 1, 3)}/3  •  {phase_str}",
            "pos": (bx + 16, by + 10),
            "size": 12,
            "color": bar_color,
            "bold": True,
        })
        texts.append({
            "text": step_title,
            "pos": (bx + 16, by + 34),
            "size": 18,
            "color": (255, 255, 255),
            "bold": True,
        })
        return draw_texts_ru(frame, texts)

    def _finish_calibration(self, now: float):
        self._calibrating = False
        s = self._calib_samples
        if min(len(s["open_l"]), len(s["open_r"]), len(s["pinch_l"]), len(s["pinch_r"])) < 4:
            self._flash("Мало кадров — повтори K", (80, 90, 255), now, 1.5)
            return

        open_l = float(np.median(s["open_l"]))
        open_r = float(np.median(s["open_r"]))
        open_m = float(np.median(s["open_m"])) if s["open_m"] else open_l
        pinch_l = float(np.median(s["pinch_l"]))
        pinch_r = float(np.median(s["pinch_r"]))

        if (open_l - pinch_l) < 0.12 or (open_r - pinch_r) < 0.12:
            print(f"[JARVIS] Калибровка отклонена: open=({open_l:.2f},{open_r:.2f}) pinch=({pinch_l:.2f},{pinch_r:.2f})")
            self._flash("Слабая разница — повтори K", (80, 90, 255), now, 1.8)
            return

        self.open_l = open_l
        self.grab_on = max(0.14, min(0.55, pinch_l + (open_l - pinch_l) * 0.30))
        self.grab_off = max(self.grab_on + 0.06, min(0.68, pinch_l + (open_l - pinch_l) * 0.50))
        self.rclick_on = max(0.14, min(0.55, pinch_r + (open_r - pinch_r) * 0.28))
        self.rclick_off = max(self.rclick_on + 0.06, min(0.68, pinch_r + (open_r - pinch_r) * 0.48))
        self.mclick_on = max(0.14, min(0.45, pinch_l + (open_m - pinch_l) * 0.24))
        self.mclick_off = max(self.mclick_on + 0.06, min(0.58, pinch_l + (open_m - pinch_l) * 0.42))
        self.calibrated = True
        self._save_calibration()
        self._flash("Калибровка ОК", (100, 255, 160), now, 1.4)

    def process(self, frame: np.ndarray, hands: list, face=None) -> np.ndarray:
        now = time.time()
        if self._calibrating:
            return self._process_calibration(frame, hands, now)

        h, w = frame.shape[:2]
        draw_hud_corners(frame)

        # Рамка активной зоны на кадре
        zx1, zy1 = int(self.ZONE_X[0] * w), int(self.ZONE_Y[0] * h)
        zx2, zy2 = int(self.ZONE_X[1] * w), int(self.ZONE_Y[1] * h)
        if self.paused:
            zone_color = (90, 95, 110)
        elif self._scroll_active:
            zone_color = (60, 190, 255)
        elif self.left_down:
            zone_color = (100, 255, 160)
        else:
            zone_color = (255, 229, 0)
        cv2.rectangle(frame, (zx1, zy1), (zx2, zy2), zone_color, 1, cv2.LINE_AA)

        ratio_idx = 0.0
        ratio_ring = 0.0
        drag_off = self._get_drag_off()
        status_text = "Пауза" if self.paused else "Жду руку"
        accent = (140, 145, 160) if self.paused else (255, 229, 0)
        texts = []

        if hands and not self.paused:
            self._hand_lost_t = 0.0
            hand = hands[0]
            pts = draw_hand_skeleton(frame, hand)

            thumb_pt, index_pt, mid_pt, ring_pt = pts[4], pts[8], pts[12], pts[16]
            wrist_pt, mid_mcp_pt = pts[0], pts[9]
            palm_px = max(1.0, math.hypot(wrist_pt[0] - mid_mcp_pt[0], wrist_pt[1] - mid_mcp_pt[1]))

            ratio_idx = math.hypot(thumb_pt[0] - index_pt[0], thumb_pt[1] - index_pt[1]) / palm_px
            ratio_mid = math.hypot(thumb_pt[0] - mid_pt[0], thumb_pt[1] - mid_pt[1]) / palm_px
            ratio_ring = math.hypot(thumb_pt[0] - ring_pt[0], thumb_pt[1] - ring_pt[1]) / palm_px

            dt = max(1e-3, now - self._prev_ratio_t) if self._prev_ratio_t else 0.033
            vel_idx = (ratio_idx - self._prev_ratio_idx) / dt if self._prev_ratio_idx is not None else 0.0
            vel_ring = (ratio_ring - self._prev_ratio_ring) / dt if self._prev_ratio_ring is not None else 0.0
            self._prev_ratio_idx = ratio_idx
            self._prev_ratio_ring = ratio_ring
            self._prev_ratio_t = now

            index_up = self._is_finger_up(hand, 8, 6)
            middle_up = self._is_finger_up(hand, 12, 10)
            ring_up = self._is_finger_up(hand, 16, 14)
            pinky_up = self._is_finger_up(hand, 20, 18)
            tips_8_12_px = math.hypot(index_pt[0] - mid_pt[0], index_pt[1] - mid_pt[1])

            # Стабильная точка прицеливания: середина между костяшками 05 (указ.) и 09 (сред.)
            anchor_nx = (hand[5].x + hand[9].x) * 0.5
            anchor_ny = (hand[5].y + hand[9].y) * 0.5
            anchor_px = (int(anchor_nx * w), int(anchor_ny * h))

            target_x, target_y = self._map_to_screen(anchor_nx, anchor_ny)
            if self.cur_x is None or self.cur_y is None:
                self.cur_x, self.cur_y = target_x, target_y

            # Режим прокрутки (08 + 12 вверх)
            scroll_enter_pose = (
                index_up and middle_up and (not ring_up) and (not pinky_up)
                and ratio_idx > self.grab_off + 0.04
                and ratio_ring > self.rclick_off
                and tips_8_12_px < palm_px * 0.78
            )
            scroll_keep_pose = (
                index_up and middle_up and (not pinky_up)
                and ratio_idx > self.grab_off
                and tips_8_12_px < palm_px * 0.95
            )

            if self._pinch_state == "IDLE" and not self.left_down:
                if self._scroll_active:
                    if not scroll_keep_pose:
                        self._reset_scroll()
                elif scroll_enter_pose:
                    if self._scroll_candidate_t == 0.0:
                        self._scroll_candidate_t = now
                    elif (now - self._scroll_candidate_t) >= self.SCROLL_HOLD_ENTER_SEC:
                        self._flush_pending_click(now, force=True)
                        self._scroll_active = True
                        self._scroll_prev = ((hand[8].x + hand[12].x) / 2.0, (hand[8].y + hand[12].y) / 2.0)
                else:
                    self._scroll_candidate_t = 0.0
            else:
                self._reset_scroll()

            if self._scroll_active:
                self._update_scroll(hand, now)
                mid_x = (index_pt[0] + mid_pt[0]) // 2
                mid_y = (index_pt[1] + mid_pt[1]) // 2
                accent = (60, 190, 255)
                status_text = f"Скролл {self._last_scroll_dir}".strip()

                cv2.line(frame, index_pt, mid_pt, accent, 2, cv2.LINE_AA)
                cv2.circle(frame, (mid_x, mid_y), 8, accent, 2, cv2.LINE_AA)
                cv2.arrowedLine(frame, (mid_x + 22, mid_y), (mid_x + 22, mid_y - 22), accent, 2, tipLength=0.4)
                cv2.arrowedLine(frame, (mid_x + 22, mid_y), (mid_x + 22, mid_y + 22), accent, 2, tipLength=0.4)
            else:
                # --- ЛКМ / 2x ЛКМ / Drag (большой 04 + указательный 08) ---
                pinch_l_closed = ratio_idx < self.grab_on
                pinch_l_opened = ratio_idx > self.grab_off

                if self._pinch_state == "IDLE":
                    if self._pending_click_t > 0.0:
                        moved_away = math.hypot(
                            target_x - self._pending_click_pos[0],
                            target_y - self._pending_click_pos[1],
                        ) > self.SAME_SPOT_RADIUS_PX
                        self._flush_pending_click(now, force=moved_away)

                    if pinch_l_closed and ratio_idx <= ratio_ring + 0.02:
                        if (
                            self._pending_click_t > 0.0
                            and (now - self._pending_click_t) <= self.DOUBLE_TAP_WINDOW_SEC
                        ):
                            dist_to_prev = math.hypot(
                                self.cur_x - self._pending_click_pos[0],
                                self.cur_y - self._pending_click_pos[1],
                            )
                            if dist_to_prev <= self.SAME_SPOT_RADIUS_PX:
                                # 2-й тап -> сразу 2x ЛКМ без риска уйти в зажатие
                                ix, iy = self._pending_click_pos
                                self._pending_click_t = 0.0
                                self._pinch_state = "DOUBLE_WAIT"
                                self._flash("2x ЛКМ", (100, 255, 160), now, 0.45)
                                print(f"[JARVIS] 2x ЛКМ: X={ix} Y={iy}")
                                try:
                                    pyautogui.doubleClick(ix, iy, button="left")
                                except Exception:
                                    pass
                            else:
                                self._flush_pending_click(now, force=True)
                                self._pinch_down_t = now
                                self._pinch_anchor_raw = (target_x, target_y)
                                self._click_pos = self._get_stable_click_pos(now)
                                self._pinch_state = "FIRST_DOWN"
                        else:
                            self._pinch_down_t = now
                            self._pinch_anchor_raw = (target_x, target_y)
                            self._click_pos = self._get_stable_click_pos(now)
                            self._pinch_state = "FIRST_DOWN"

                elif self._pinch_state == "FIRST_DOWN":
                    dist_from_touch = math.hypot(
                        target_x - self._pinch_anchor_raw[0],
                        target_y - self._pinch_anchor_raw[1],
                    )
                    if pinch_l_opened:
                        self._pending_click_t = now
                        self._pending_click_pos = self._click_pos
                        self._pinch_state = "IDLE"
                    elif (
                        dist_from_touch >= self.drag_start_px
                        or (now - self._pinch_down_t) >= self.HOLD_TO_DRAG_SEC
                    ):
                        self._pinch_state = "DRAGGING"
                        self._drag_release_t = 0.0
                        self.left_down = True
                        why = "движение" if dist_from_touch >= self.drag_start_px else "удержание"
                        print(
                            f"[JARVIS] Drag старт ({why}): X={self._click_pos[0]} Y={self._click_pos[1]} "
                            f"ratio={ratio_idx:.2f} drag_off={drag_off:.2f}"
                        )
                        try:
                            pyautogui.mouseDown(self._click_pos[0], self._click_pos[1], button="left")
                        except Exception:
                            pass

                elif self._pinch_state == "DRAGGING":
                    if ratio_idx > drag_off:
                        if self._drag_release_t == 0.0:
                            self._drag_release_t = now
                        elif (now - self._drag_release_t) >= self.DRAG_RELEASE_CONFIRM_SEC:
                            print(
                                f"[JARVIS] Drag отпущен (пальцы разжаты: "
                                f"ratio={ratio_idx:.2f} > {drag_off:.2f})"
                            )
                            try:
                                pyautogui.mouseUp(button="left")
                            except Exception:
                                pass
                            self.left_down = False
                            self._drag_release_t = 0.0
                            self._pinch_state = "IDLE"
                    else:
                        self._drag_release_t = 0.0

                elif self._pinch_state == "DOUBLE_WAIT":
                    if pinch_l_opened:
                        self._pinch_state = "IDLE"

                # --- ПКМ: большой (04) + безымянный (16) с проверкой лидера и дебаунсом ---
                ring_is_best = (
                    ratio_ring < self.rclick_on
                    and ratio_idx > self.grab_off + 0.04
                    and ratio_ring < ratio_mid
                )
                if self._pinch_state == "IDLE" and ring_is_best:
                    if self._rclick_armed:
                        if self._rclick_hold_t == 0.0:
                            self._rclick_hold_t = now
                        elif (
                            (now - self._rclick_hold_t) >= self.RCLICK_CONFIRM_SEC
                            and (now - self._last_rclick_t) >= self.RCLICK_COOLDOWN
                        ):
                            self._rclick_armed = False
                            self._rclick_hold_t = 0.0
                            self._last_rclick_t = now
                            self._flush_pending_click(now, force=True)
                            ix, iy = self._get_stable_click_pos(now)
                            self._flash("ПКМ", (255, 140, 255), now, 0.42)
                            try:
                                pyautogui.click(ix, iy, button="right")
                            except Exception:
                                pass
                else:
                    self._rclick_hold_t = 0.0
                    if ratio_ring > self.rclick_off:
                        self._rclick_armed = True

                # --- СКМ (колёсико): большой (04) + средний (12) ---
                mid_is_best = (
                    ratio_mid < self.mclick_on
                    and ratio_idx > self.grab_off + 0.08
                    and ratio_ring > self.rclick_off + 0.04
                    and ratio_mid < ratio_ring
                )
                if self._pinch_state == "IDLE" and self._rclick_armed and mid_is_best:
                    if self._mclick_armed:
                        if self._mclick_hold_t == 0.0:
                            self._mclick_hold_t = now
                        elif (
                            (now - self._mclick_hold_t) >= self.MCLICK_CONFIRM_SEC
                            and (now - self._last_mclick_t) >= self.MCLICK_COOLDOWN
                        ):
                            self._mclick_armed = False
                            self._mclick_hold_t = 0.0
                            self._last_mclick_t = now
                            self._flush_pending_click(now, force=True)
                            ix, iy = self._get_stable_click_pos(now)
                            self._flash("СКМ (Колёсико)", (180, 140, 255), now, 0.40)
                            try:
                                pyautogui.click(ix, iy, button="middle")
                            except Exception:
                                pass
                else:
                    self._mclick_hold_t = 0.0
                    if ratio_mid > self.mclick_off:
                        self._mclick_armed = True

                # --- Движение курсора (заморозка при тапе и быстром сведении пальцев, но НЕ в DRAGGING) ---
                closing_fast = (
                    self._pinch_state == "IDLE"
                    and (
                        (ratio_idx < self.grab_on + 0.11 and vel_idx < -0.18)
                        or (ratio_ring < self.rclick_on + 0.10 and vel_ring < -0.18)
                    )
                )
                freeze_cursor = (
                    self._pinch_state in ("FIRST_DOWN", "DOUBLE_WAIT")
                    or self._rclick_hold_t > 0.0
                    or self._mclick_hold_t > 0.0
                    or closing_fast
                )
                if not freeze_cursor:
                    raw_dist = math.hypot(target_x - self.cur_x, target_y - self.cur_y)
                    if raw_dist >= self.DEADZONE_PX:
                        t = min(1.0, (raw_dist - self.DEADZONE_PX) / 180.0)
                        alpha = 0.15 + t * 0.42
                        self.cur_x += (target_x - self.cur_x) * alpha
                        self.cur_y += (target_y - self.cur_y) * alpha
                        self._move_cursor_safe(self.cur_x, self.cur_y)
                self._pos_history.append((now, self.cur_x, self.cur_y))

                # --- Визуальный статус и подсказки на ладони ---
                if self._pinch_state == "DRAGGING":
                    accent = (100, 255, 160)
                    status_text = "ЛКМ / Захват"
                elif self._pinch_state == "DOUBLE_WAIT":
                    accent = (100, 255, 160)
                    status_text = "2x ЛКМ"
                elif self._pinch_state == "FIRST_DOWN":
                    accent = (180, 255, 190)
                    status_text = "Тап..."
                elif self._pending_click_t > 0.0:
                    accent = (255, 210, 120)
                    status_text = "Окно 2-го тапа"
                elif now < self._flash_until:
                    accent = self._flash_color
                    status_text = self._flash_text
                else:
                    accent = (255, 229, 0)
                    status_text = "Наведение"

                # Прицел на точке наведения (середина между 05 и 09)
                cv2.circle(frame, anchor_px, 6, (255, 255, 255), 1, cv2.LINE_AA)
                cv2.line(frame, (anchor_px[0] - 9, anchor_px[1]), (anchor_px[0] + 9, anchor_px[1]), accent, 1)
                cv2.line(frame, (anchor_px[0], anchor_px[1] - 9), (anchor_px[0], anchor_px[1] + 9), accent, 1)

                # Индикаторы щипка ЛКМ (зелёный/жёлтый) и ПКМ (фиолетовый)
                cv2.line(frame, thumb_pt, index_pt, accent, 2, cv2.LINE_AA)
                cv2.line(frame, thumb_pt, ring_pt, (255, 140, 255), 1, cv2.LINE_AA)
                cv2.circle(frame, thumb_pt, 5, (255, 255, 255), -1, cv2.LINE_AA)
                cv2.circle(frame, index_pt, 5, accent, -1, cv2.LINE_AA)
                cv2.circle(frame, mid_pt, 4, (200, 200, 255), -1, cv2.LINE_AA)
                cv2.circle(frame, ring_pt, 5, (255, 140, 255), -1, cv2.LINE_AA)

                texts.extend([
                    {"text": "04", "pos": (thumb_pt[0] - 24, thumb_pt[1] - 10), "size": 11, "color": (255, 255, 255), "bold": True},
                    {"text": "08", "pos": (index_pt[0] + 7, index_pt[1] - 10), "size": 11, "color": accent, "bold": True},
                    {"text": "16", "pos": (ring_pt[0] + 7, ring_pt[1] - 10), "size": 11, "color": (255, 140, 255), "bold": True},
                ])
        elif not self.paused and self.left_down:
            if self._hand_lost_t == 0.0:
                self._hand_lost_t = now
            lost_for = now - self._hand_lost_t
            if lost_for < self.DRAG_LOST_GRACE_SEC:
                accent = (255, 200, 100)
                status_text = "Захват (ждём руку)"
            else:
                self.release(reason=f"рука потеряна на {lost_for:.2f}с")
        else:
            if not self.paused and self._pending_click_t > 0.0:
                self._flush_pending_click(now, force=True)
            self.release(reason="пауза" if self.paused else "")

        # Плашка статуса вверху слева
        badge_w, badge_h = 228, 62
        overlay = frame.copy()
        cv2.rectangle(overlay, (14, 14), (14 + badge_w, 14 + badge_h), (20, 22, 28), -1)
        frame = cv2.addWeighted(overlay, 0.78, frame, 0.22, 0)
        cv2.rectangle(frame, (14, 14), (14 + badge_w, 14 + badge_h), (65, 72, 90), 1)
        cv2.line(frame, (14, 14), (14 + badge_w, 14), accent, 3)

        calib_tag = "CAL OK" if self.calibrated else "DEF"
        texts.extend([
            {"text": f"JARVIS / АЭРОМЫШЬ  [{calib_tag}]", "pos": (24, 22), "size": 11, "color": accent, "bold": True},
            {"text": status_text, "pos": (24, 40), "size": 19, "color": (255, 255, 255), "bold": True},
        ])

        # Нижняя строка телеметрии
        bar_h = 36
        bar_overlay = frame.copy()
        cv2.rectangle(bar_overlay, (0, h - bar_h), (w, h), (12, 13, 18), -1)
        frame = cv2.addWeighted(bar_overlay, 0.82, frame, 0.18, 0)

        disp_x = int(self.cur_x) if self.cur_x is not None else 0
        disp_y = int(self.cur_y) if self.cur_y is not None else 0
        telemetry = (
            f"X {disp_x:>4} Y {disp_y:>4}  "
            f"ЛКМ {ratio_idx:.2f}/{self.grab_on:.2f} (D:{drag_off:.2f})  "
            f"ПКМ {ratio_ring:.2f}/{self.rclick_on:.2f}  [K]"
        )
        texts.append({"text": telemetry, "pos": (12, h - 27), "size": 13, "color": (120, 255, 210), "bold": True})

        return draw_texts_ru(frame, texts)