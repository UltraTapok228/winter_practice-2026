"""
Опыт 1.3 «Плеер»: управление воспроизведением жестами руки.
  • 👉 Указательный палец вправо (удержать 0.45 с) — следующий трек
  • 👈 Указательный палец влево  (удержать 0.45 с) — предыдущий трек
  • ✋ Открытая ладонь           (удержать 0.65 с) — пауза / плей
  • Щипок / угол большой (04) + указательный (08)  — громкость 0–100%
    (удержание 0.22 с для входа; при убирании руки, смене позы или кулаке ✊
     громкость откатывается на ~0.30 с назад и фиксируется без случайных скачков).

Работает и внутри K.I.R.A. (show_cover_card=False), и автономно в standalone.py (show_cover_card=True).
Не зависит от модулей K.I.R.A.
"""

from collections import deque
import math
import time
import cv2
import numpy as np

try:
    from .hud_utils import draw_hand_skeleton, draw_hud_corners, draw_texts_ru, _get_font
except ImportError:
    from hud_utils import draw_hand_skeleton, draw_hud_corners, draw_texts_ru, _get_font


def _text_metrics(text: str, size: int, bold: bool = False) -> tuple[int, int, int]:
    font = _get_font(size, bold)
    left, top, right, bottom = font.getbbox(text)
    return int(right - left), int(bottom - top), int(top)


class PlayerMode:
    NAME = "1.3 Плеер"
    NEED_FACE = False

    # Палитра (BGR)
    SKELETON_LINE = (80, 175, 255)
    SKELETON_DOT = (125, 210, 255)
    BAR_COLOR = (85, 185, 255)
    LOCK_COLOR = (130, 255, 180)
    EQ_CYAN = (235, 225, 55)

    HOLD_SKIP_SEC = 0.45
    HOLD_PALM_SEC = 0.65
    COOLDOWN_SKIP_SEC = 1.30
    COOLDOWN_PALM_SEC = 1.60

    # Защита громкости при убирании руки из кадра
    VOL_RATIO_MIN = 0.24
    VOL_RATIO_MAX = 1.78
    VOL_ENTER_HOLD_SEC = 0.22       # подтверждение входа в регулировку
    VOL_LOCK_LOOKBACK_SEC = 0.30    # откат к устойчивому значению при выходе
    VOL_REENTER_BLOCK_SEC = 0.60    # пауза перед повторным входом после фиксации
    VOL_MAX_RATE_PER_SEC = 65.0     # макс. скорость изменения (% в сек)
    VOL_EDGE_MARGIN = 0.08          # защитная рамка у краёв кадра
    VOL_MAX_HAND_SPEED = 0.68       # макс. скорость смещения запястья (норм./с)
    VOL_MAX_PALM_SCALE_RATE = 0.85  # макс. скорость изменения размера ладони

    def __init__(self, show_cover_card: bool = True):
        self.show_cover_card = bool(show_cover_card)
        self._events: list[tuple[str, object]] = []

        self._hold_gesture = "NONE"
        self._hold_start_t = 0.0
        self._last_trigger_t = 0.0

        self._volume_pct = 80.0
        self._last_sent_vol = 80
        self._last_vol_send_t = 0.0

        # Состояние безопасного захвата громкости
        self._vol_active = False
        self._vol_candidate_t = 0.0
        self._vol_reenter_block_until = 0.0
        self._vol_history: deque[tuple[float, float]] = deque(maxlen=45)
        self._prev_wrist = None
        self._prev_palm = None
        self._prev_motion_t = 0.0

        self._title = "Нет трека"
        self._artist = "K.I.R.A. Audio"
        self._is_playing = False
        self._eq_bands = np.zeros(18, dtype=np.float32)
        self._eq_smooth = np.zeros(18, dtype=np.float32)

        self._flash_text = ""
        self._flash_color = (100, 255, 160)
        self._flash_until = 0.0
        self._last_t = time.time()

    def set_track_info(self, title: str, artist: str = "", is_playing: bool = True, volume_pct: int | None = None):
        self._title = (title or "Без названия").strip()
        self._artist = (artist or "").strip()
        self._is_playing = bool(is_playing)
        if volume_pct is not None and not self._vol_active:
            v = float(max(0, min(100, volume_pct)))
            self._volume_pct = v
            self._last_sent_vol = int(round(v))

    def set_playing(self, is_playing: bool):
        self._is_playing = bool(is_playing)

    def set_volume(self, volume_pct: int):
        if self._vol_active:
            return
        v = float(max(0, min(100, volume_pct)))
        self._volume_pct = v
        self._last_sent_vol = int(round(v))

    def set_eq_bands(self, bands: np.ndarray | list[float]):
        arr = np.asarray(bands, dtype=np.float32)
        if arr.size == 18:
            self._eq_bands = np.clip(arr, 0.0, 1.0)

    def pop_events(self) -> list[tuple[str, object]]:
        if not self._events:
            return []
        out = self._events
        self._events = []
        return out

    def release(self):
        if self._vol_active:
            self._lock_volume(time.time(), "сброс")
        self._hold_gesture = "NONE"
        self._hold_start_t = 0.0
        self._vol_candidate_t = 0.0
        self._prev_wrist = None
        self._prev_palm = None
        self._events.clear()

    def _dist(self, p1, p2) -> float:
        return math.hypot(p1.x - p2.x, p1.y - p2.y)

    def _get_stable_volume(self, now: float) -> float:
        if not self._vol_history:
            return self._volume_pct
        target_t = now - self.VOL_LOCK_LOOKBACK_SEC
        chosen = None
        for t, v in reversed(self._vol_history):
            if t <= target_t:
                chosen = v
                break
        if chosen is None:
            chosen = self._vol_history[0][1]
        return float(max(0.0, min(100.0, chosen)))

    def _lock_volume(self, now: float, reason: str = ""):
        if not self._vol_active:
            return
        locked = self._get_stable_volume(now)
        iv = int(round(locked))
        self._volume_pct = float(iv)
        self._last_sent_vol = iv
        self._vol_active = False
        self._vol_candidate_t = 0.0
        self._vol_history.clear()
        self._vol_reenter_block_until = now + self.VOL_REENTER_BLOCK_SEC

        self._events.append(("VOLUME", iv))
        self._events.append(("VOLUME_LOCKED", iv))
        self._flash_text = f"🔒 Фикс {iv}%"
        self._flash_color = self.LOCK_COLOR
        self._flash_until = now + 0.95

    def _classify(self, hand) -> tuple[str, float]:
        """Возвращает (жест, ratio_04_08)."""
        wrist = hand[0]
        palm = max(1e-4, self._dist(wrist, hand[9]))

        def is_ext(tip_idx: int, pip_idx: int) -> bool:
            return self._dist(hand[tip_idx], wrist) > self._dist(hand[pip_idx], wrist) * 1.18

        def is_folded(tip_idx: int, pip_idx: int) -> bool:
            return self._dist(hand[tip_idx], wrist) < self._dist(hand[pip_idx], wrist) * 1.14

        idx_ext = is_ext(8, 6)
        mid_ext = is_ext(12, 10)
        ring_ext = is_ext(16, 14)
        pinky_ext = is_ext(20, 18)
        thumb_ext = self._dist(hand[4], hand[17]) > self._dist(hand[5], hand[17]) * 1.25
        ratio_04_08 = self._dist(hand[4], hand[8]) / palm

        # 1. Кулак -> явная фиксация громкости (не мешает паузе и трекам)
        if (not idx_ext) and (not mid_ext) and (not ring_ext) and (not pinky_ext):
            return "FIST", ratio_04_08

        # 2. Открытая ладонь -> пауза / плей
        if idx_ext and mid_ext and ring_ext and pinky_ext and thumb_ext:
            return "PALM", ratio_04_08

        # 3. Указательный палец вбок (👉 / 👈)
        dx = hand[8].x - hand[5].x
        dy = hand[8].y - hand[5].y
        idx_len = math.hypot(dx, dy)
        others_folded = is_folded(12, 10) and is_folded(16, 14) and is_folded(20, 18)
        if idx_ext and others_folded and idx_len > palm * 0.62 and abs(dx) > abs(dy) * 1.35:
            return ("POINT_RIGHT" if dx > 0 else "POINT_LEFT"), ratio_04_08

        # 4. Громкость (большой + указательный; средний, безымянный и мизинец согнуты)
        if (not ring_ext) and (not pinky_ext) and (not (mid_ext and not is_folded(12, 10))):
            return "VOLUME", ratio_04_08

        return "NONE", ratio_04_08

    def _is_hand_safe_for_volume(self, hand, now: float) -> bool:
        """Проверяет, что рука не уходит к краю кадра и не улетает быстро назад/вбок."""
        wx, wy = hand[0].x, hand[0].y
        palm = max(1e-4, self._dist(hand[0], hand[9]))
        m = self.VOL_EDGE_MARGIN

        near_edge = (
            wx < m or wx > (1.0 - m) or wy < m or wy > (1.0 - m)
            or hand[4].x < 0.03 or hand[4].x > 0.97 or hand[4].y < 0.03 or hand[4].y > 0.97
            or hand[8].x < 0.03 or hand[8].x > 0.97 or hand[8].y < 0.03 or hand[8].y > 0.97
        )

        fast_move = False
        if self._prev_wrist is not None and self._prev_palm is not None and self._prev_motion_t > 0.0:
            mdt = max(1e-3, now - self._prev_motion_t)
            speed = math.hypot(wx - self._prev_wrist[0], wy - self._prev_wrist[1]) / mdt
            palm_rate = abs(palm - self._prev_palm) / (self._prev_palm * mdt)
            fast_move = (speed > self.VOL_MAX_HAND_SPEED) or (palm_rate > self.VOL_MAX_PALM_SCALE_RATE)

        self._prev_wrist = (wx, wy)
        self._prev_palm = palm
        self._prev_motion_t = now
        return (not near_edge) and (not fast_move)

    def _draw_square_cover_eq(self, frame: np.ndarray, dt: float, texts: list[dict], scale: float):
        h, w = frame.shape[:2]
        target = self._eq_bands if self._is_playing else np.zeros(18, dtype=np.float32)
        for i in range(18):
            k = 0.55 if target[i] > self._eq_smooth[i] else 0.16
            self._eq_smooth[i] += (float(target[i]) - float(self._eq_smooth[i])) * min(1.0, k * dt * 25.0)

        card_s = max(136, min(220, int(min(w, h) * 0.36)))
        pad = 16
        x1, y1 = pad, pad
        x2, y2 = x1 + card_s, y1 + card_s

        roi = frame[y1:y2, x1:x2]
        frame[y1:y2, x1:x2] = cv2.addWeighted(np.full_like(roi, (14, 16, 26)), 0.86, roi, 0.14, 0.0)
        cv2.rectangle(frame, (x1, y1), (x2, y2), (55, 65, 85), 1)

        margin = int(card_s * 0.20)
        ix1, iy1 = x1 + margin, y1 + margin
        ix2, iy2 = x2 - margin, y2 - margin
        inner = ix2 - ix1
        max_bar = max(10, margin - 8)
        gap_out = 4

        cv2.rectangle(frame, (ix1, iy1), (ix2, iy2), (24, 30, 44), -1)
        cv2.rectangle(frame, (ix1, iy1), (ix2, iy2), self.EQ_CYAN, 1)

        n_side = 9
        step = inner / n_side
        bar_t = max(3, int(step * 0.45))
        sides_bins = (
            [0, 1, 2, 3, 4, 3, 2, 1, 0],
            [2, 4, 6, 8, 10, 12, 14, 16, 17],
            [0, 1, 2, 3, 4, 3, 2, 1, 0],
            [17, 15, 13, 11, 9, 7, 5, 3, 1],
        )

        for s_idx, bins in enumerate(sides_bins):
            for i, b in enumerate(bins):
                val = float(self._eq_smooth[b])
                length = max(3, int(val * max_bar))
                pos_off = int(i * step + step * 0.5)
                if s_idx == 0:
                    bx = ix1 + pos_off
                    cv2.line(frame, (bx, iy1 - gap_out), (bx, iy1 - gap_out - length), self.EQ_CYAN, bar_t, cv2.LINE_AA)
                elif s_idx == 1:
                    by = iy1 + pos_off
                    cv2.line(frame, (ix2 + gap_out, by), (ix2 + gap_out + length, by), self.EQ_CYAN, bar_t, cv2.LINE_AA)
                elif s_idx == 2:
                    bx = ix1 + pos_off
                    cv2.line(frame, (bx, iy2 + gap_out), (bx, iy2 + gap_out + length), self.EQ_CYAN, bar_t, cv2.LINE_AA)
                else:
                    by = iy1 + pos_off
                    cv2.line(frame, (ix1 - gap_out, by), (ix1 - gap_out - length, by), self.EQ_CYAN, bar_t, cv2.LINE_AA)

        note_text = "PLAY" if self._is_playing else "PAUSE"
        n_size = max(12, int(round(13 * scale * 0.85)))
        nw, nh, noff = _text_metrics(note_text, n_size, True)
        texts.append({
            "text": note_text,
            "pos": (ix1 + (inner - nw) // 2, iy1 + (inner - nh) // 2 - noff),
            "size": n_size,
            "color": self.EQ_CYAN if self._is_playing else (180, 190, 210),
            "bold": True,
        })

    def process(self, frame: np.ndarray, hands: list, face=None) -> np.ndarray:
        h, w = frame.shape[:2]
        now = time.time()
        dt = max(0.001, min(0.1, now - self._last_t))
        self._last_t = now

        scale = max(0.95, min(2.4, w / 620.0))
        bar_text_size = int(round(15 * scale))
        bar_h = min(h // 3, max(36, int(round(bar_text_size * 2.0))))

        draw_hud_corners(frame)
        texts: list[dict] = []

        ratio = 0.0
        hold_prog = 0.0
        hold_label = ""
        banner_color = self.BAR_COLOR

        if hands:
            hand = hands[0]
            pts = draw_hand_skeleton(frame, hand, line_color=self.SKELETON_LINE, dot_color=self.SKELETON_DOT)
            gesture, ratio = self._classify(hand)
            safe_for_vol = self._is_hand_safe_for_volume(hand, now)

            if gesture == "VOLUME" and safe_for_vol and now >= self._vol_reenter_block_until:
                self._hold_gesture = "NONE"
                if not self._vol_active:
                    if self._vol_candidate_t == 0.0:
                        self._vol_candidate_t = now
                    elapsed_v = now - self._vol_candidate_t
                    hold_prog = max(0.0, min(1.0, elapsed_v / self.VOL_ENTER_HOLD_SEC))
                    hold_label = "ГРОМКОСТЬ..."
                    if elapsed_v >= self.VOL_ENTER_HOLD_SEC:
                        self._vol_active = True
                        self._vol_history.clear()
                        self._vol_history.append((now, self._volume_pct))
                else:
                    norm = (ratio - self.VOL_RATIO_MIN) / (self.VOL_RATIO_MAX - self.VOL_RATIO_MIN)
                    target_vol = max(0.0, min(100.0, norm * 100.0))
                    step = target_vol - self._volume_pct
                    max_step = self.VOL_MAX_RATE_PER_SEC * dt
                    if abs(step) > max_step:
                        step = math.copysign(max_step, step)
                    self._volume_pct = max(0.0, min(100.0, self._volume_pct + step * 0.65))
                    self._vol_history.append((now, self._volume_pct))

                    iv = int(round(self._volume_pct))
                    if abs(iv - self._last_sent_vol) >= 2 and (now - self._last_vol_send_t) >= 0.055:
                        self._last_sent_vol = iv
                        self._last_vol_send_t = now
                        self._events.append(("VOLUME", iv))

                    hold_label = f"Громкость {iv}% (кулак — фикс)"
                    banner_color = (120, 225, 255)
                    cv2.line(frame, pts[4], pts[8], (255, 255, 255), 2, cv2.LINE_AA)
                    cv2.circle(frame, pts[4], 6, self.BAR_COLOR, -1, cv2.LINE_AA)
                    cv2.circle(frame, pts[8], 6, self.BAR_COLOR, -1, cv2.LINE_AA)
            else:
                # Выходим из громкости безопасно (с откатом на 0.30 с назад)
                self._vol_candidate_t = 0.0
                if self._vol_active:
                    why = "кулак" if gesture == "FIST" else ("край/рывок" if not safe_for_vol else "смена жеста")
                    self._lock_volume(now, why)

                if gesture in ("PALM", "POINT_RIGHT", "POINT_LEFT"):
                    need_hold = self.HOLD_PALM_SEC if gesture == "PALM" else self.HOLD_SKIP_SEC
                    cooldown = self.COOLDOWN_PALM_SEC if gesture == "PALM" else self.COOLDOWN_SKIP_SEC

                    if gesture != self._hold_gesture:
                        self._hold_gesture = gesture
                        self._hold_start_t = now
                    else:
                        elapsed = now - self._hold_start_t
                        hold_prog = max(0.0, min(1.0, elapsed / need_hold))
                        if elapsed >= need_hold and (now - self._last_trigger_t) >= cooldown:
                            self._last_trigger_t = now
                            self._hold_start_t = now + 99.0
                            if gesture == "PALM":
                                self._events.append(("TOGGLE_PAUSE", None))
                                self._flash_text = "ПАУЗА / ПЛЕЙ"
                            elif gesture == "POINT_RIGHT":
                                self._events.append(("NEXT", None))
                                self._flash_text = "СЛЕД. ТРЕК 👉"
                            elif gesture == "POINT_LEFT":
                                self._events.append(("PREV", None))
                                self._flash_text = "👈 ПРЕД. ТРЕК"
                            self._flash_color = (100, 255, 160)
                            self._flash_until = now + 0.85

                    if gesture == "POINT_RIGHT":
                        hold_label = "СЛЕД. ТРЕК →"
                        cv2.arrowedLine(frame, pts[5], pts[8], (100, 255, 160), 4, cv2.LINE_AA, tipLength=0.35)
                    elif gesture == "POINT_LEFT":
                        hold_label = "← ПРЕД. ТРЕК"
                        cv2.arrowedLine(frame, pts[5], pts[8], (100, 255, 160), 4, cv2.LINE_AA, tipLength=0.35)
                    else:
                        hold_label = "ПАУЗА / ПЛЕЙ"
                    banner_color = (100, 255, 160)
                else:
                    self._hold_gesture = "NONE"
        else:
            self._vol_candidate_t = 0.0
            self._prev_wrist = None
            self._prev_palm = None
            self._hold_gesture = "NONE"
            if self._vol_active:
                self._lock_volume(now, "рука убрана")

        if self.show_cover_card:
            self._draw_square_cover_eq(frame, dt, texts, scale)

        # Плашка удержания / фиксации громкости
        show_flash = now < self._flash_until
        banner = self._flash_text if show_flash else hold_label
        if banner:
            b_size = int(round(15 * scale))
            bw, bh, boff = _text_metrics(banner, b_size, True)
            px = int(round(14 * scale))
            py = int(round(8 * scale))
            bx1 = max(10, (w - bw) // 2 - px)
            by1 = int(round(16 * scale))
            bx2 = min(w - 10, bx1 + bw + px * 2)
            by2 = by1 + bh + py * 2 + (8 if (hold_prog > 0 and not show_flash) else 0)
            if self.show_cover_card and bx1 < int(min(w, h) * 0.36) + 28:
                bx1 = min(w - (bw + px * 2) - 10, int(min(w, h) * 0.36) + 28)
                bx2 = min(w - 10, bx1 + bw + px * 2)
            if bx2 > bx1 and by2 < h - bar_h - 14:
                roi = frame[by1:by2, bx1:bx2]
                frame[by1:by2, bx1:bx2] = cv2.addWeighted(np.full_like(roi, (14, 16, 22)), 0.84, roi, 0.16, 0.0)
                accent = self._flash_color if show_flash else banner_color
                cv2.rectangle(frame, (bx1, by1), (bx2, by2), accent, 1)
                texts.append({
                    "text": banner,
                    "pos": (bx1 + px, by1 + py - boff),
                    "size": b_size,
                    "color": accent,
                    "bold": True,
                })
                if hold_prog > 0.0 and not show_flash:
                    bar_y = by2 - 6
                    cv2.rectangle(frame, (bx1 + 8, bar_y), (bx2 - 8, bar_y + 3), (50, 55, 70), -1)
                    fill_w = int((bx2 - bx1 - 16) * hold_prog)
                    cv2.rectangle(frame, (bx1 + 8, bar_y), (bx1 + 8 + fill_w, bar_y + 3), accent, -1)

        # Полоса громкости (зелёная когда зафиксирована, оранжевая когда регулируется)
        vol_h = max(6, int(round(7 * scale)))
        vol_y = h - bar_h - vol_h - 10
        vx1, vx2 = 16, w - 16
        cv2.rectangle(frame, (vx1, vol_y), (vx2, vol_y + vol_h), (42, 46, 58), -1)
        vol_fill = int((vx2 - vx1) * (self._volume_pct / 100.0))
        bar_col = self.BAR_COLOR if self._vol_active else self.LOCK_COLOR
        if vol_fill > 0:
            cv2.rectangle(frame, (vx1, vol_y), (vx1 + vol_fill, vol_y + vol_h), bar_col, -1)

        # Нижняя строка телеметрии
        bar_y1 = h - bar_h
        bar_roi = frame[bar_y1:h, 0:w]
        frame[bar_y1:h, 0:w] = cv2.addWeighted(np.full_like(bar_roi, (12, 13, 18)), 0.86, bar_roi, 0.14, 0.0)

        short_title = self._title if len(self._title) <= 20 else self._title[:18] + "…"
        state_str = "Играет" if self._is_playing else "Пауза"
        lock_tag = "РЕГ" if self._vol_active else "ФИКС"
        line = f"{short_title}  {state_str}  Зазор {ratio:.2f}  Громк. {int(round(self._volume_pct))}% [{lock_tag}]"
        tw, th, toff = _text_metrics(line, bar_text_size, True)
        texts.append({
            "text": line,
            "pos": (14, bar_y1 + (bar_h - th) // 2 - toff),
            "size": bar_text_size,
            "color": (120, 215, 255) if self._vol_active else (180, 255, 210),
            "bold": True,
        })

        return draw_texts_ru(frame, texts)