"""
Опыт 1.4 «Игра» — два подрежима в одном модуле:
  1) Полосы (MediaPipe Pose, с запасным режимом по руке):
     • Двигай корпус влево/вправо -> Полоса 1 / 2 / 3
     • Подними обе руки выше плеч -> ЩИТ (тратит энергию, сбивает красные цели на +1)
     • Лови циановые ромбы ◆ (+1), уворачивайся от красных мишеней
     • Старт / рестарт: подержи руки вверх или нажми [R]
  2) КНБ с Кирой (Камень-Ножницы-Бумага по руке):
     • Переключение между режимами: [G] (или кнопка в окне камеры)
     • Покажи ✋ (Бумага) на 0.65 с или нажми [R], чтобы запустить раунд
     • Распознаёт: КАМЕНЬ (кулак), НОЖНИЦЫ (2 пальца), БУМАГА (ладонь)

Не зависит от модулей K.I.R.A.
"""

import json
import math
import os
import random
import time
import cv2
import numpy as np

try:
    from .hud_utils import draw_hand_skeleton, draw_texts_ru, _get_font
except ImportError:
    from hud_utils import draw_hand_skeleton, draw_texts_ru, _get_font

RECORD_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "game_record.json")


def _load_best_score() -> int:
    if not os.path.exists(RECORD_PATH):
        return 0
    try:
        with open(RECORD_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        return max(0, int(data.get("best_score", 0)))
    except Exception:
        return 0


def _save_best_score(score: int) -> None:
    try:
        with open(RECORD_PATH, "w", encoding="utf-8") as f:
            json.dump({"best_score": int(score)}, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"[Игра] Не удалось сохранить рекорд: {e}")


def _text_metrics(text: str, size: int, bold: bool = False) -> tuple[int, int, int]:
    font = _get_font(size, bold)
    left, top, right, bottom = font.getbbox(text)
    return int(right - left), int(bottom - top), int(top)


def _vis(lm) -> float:
    v = getattr(lm, "visibility", None)
    return 1.0 if v is None else float(v)


def _draw_playfield_corners(frame: np.ndarray, y1: int, y2: int, color=(240, 240, 240), length: int = 20, pad: int = 14):
    w = frame.shape[1]
    t = 2
    ty, by = y1 + pad, y2 - pad
    cv2.line(frame, (pad, ty), (pad + length, ty), color, t)
    cv2.line(frame, (pad, ty), (pad, ty + length), color, t)
    cv2.line(frame, (w - pad, ty), (w - pad - length, ty), color, t)
    cv2.line(frame, (w - pad, ty), (w - pad, ty + length), color, t)
    cv2.line(frame, (pad, by), (pad + length, by), color, t)
    cv2.line(frame, (pad, by), (pad, by - length), color, t)
    cv2.line(frame, (w - pad, by), (w - pad - length, by), color, t)
    cv2.line(frame, (w - pad, by), (w - pad, by - length), color, t)


class GameMode:
    NAME = "1.4 Игра"
    NEED_FACE = False
    NEED_POSE = True

    # Цвета (BGR) в духе референса 1.4
    CYAN = (255, 225, 0)
    CYAN_SOFT = (240, 215, 70)
    RED = (80, 70, 255)
    GREEN = (120, 245, 130)
    WHITE = (245, 248, 255)
    BAR_BG = (14, 16, 22)

    RPS_NAMES = {
        "ROCK": "КАМЕНЬ",
        "SCISSORS": "НОЖНИЦЫ",
        "PAPER": "БУМАГА",
    }
    RPS_BEATS = {
        "ROCK": "SCISSORS",
        "SCISSORS": "PAPER",
        "PAPER": "ROCK",
    }
    RPS_WIN_LINES = [
        "Ладно, засчитано.",
        "В этот раз прочитал меня.",
        "Чистая победа, не спорю.",
    ]
    RPS_LOSE_LINES = [
        "Прочитала как открытую книгу.",
        "Не та тактика, попробуй ещё.",
        "Слишком предсказуемо.",
    ]
    RPS_DRAW_LINES = [
        "Ничья. Скучно, давай ещё.",
        "Одинаково. Повторим?",
    ]

    def __init__(self, initial_submode: str = "lanes"):
        self.submode = "rps" if initial_submode == "rps" else "lanes"
        self._events: list[tuple[str, object]] = []
        self._last_t = time.time()

        # --- Состояние подрежима «Полосы» ---
        self.best_score = _load_best_score()
        self.state = "READY"       # READY | PLAYING | GAME_OVER
        self.score = 0
        self.lives = 3
        self.player_x = 0.5
        self.lane = 1              # 0, 1, 2 -> Полоса 1, 2, 3
        self.shield_active = False
        self.shield_energy = 1.0
        self.shield_locked = False
        self.items: list[dict] = []
        self.spawn_t = 0.0
        self.hands_hold_t = 0.0
        self.hit_flash_until = 0.0
        self.flash_text = ""
        self.flash_color = self.CYAN
        self.flash_until = 0.0
        self._using_fallback = False

        # --- Состояние подрежима «КНБ с Кирой» ---
        self.rps_phase = "IDLE"    # IDLE | COUNTDOWN | RESULT
        self.rps_phase_t = 0.0
        self.rps_grace_until = 0.0
        self.rps_user_score = 0
        self.rps_kira_score = 0
        self.rps_draws = 0
        self.rps_last_user = ""
        self.rps_last_kira = ""
        self.rps_outcome = ""
        self.rps_phrase = ""
        self._rps_hold_t = 0.0
        self._rps_votes: dict[str, int] = {"ROCK": 0, "SCISSORS": 0, "PAPER": 0}

    def pop_events(self) -> list[tuple[str, object]]:
        if not self._events:
            return []
        out = self._events
        self._events = []
        return out

    def toggle_submode(self) -> str:
        self.submode = "rps" if self.submode == "lanes" else "lanes"
        self.release()
        if self.submode == "lanes":
            self.state = "READY"
            self.items.clear()
        else:
            self.rps_phase = "IDLE"
        print(f"[Игра] Подрежим: {'КНБ с Кирой' if self.submode == 'rps' else 'Полосы (тело)'}")
        return self.submode

    def restart(self):
        now = time.time()
        if self.submode == "lanes":
            self.state = "PLAYING"
            self.score = 0
            self.lives = 3
            self.items.clear()
            self.shield_energy = 1.0
            self.shield_locked = False
            self.spawn_t = now + 0.55
            self.hands_hold_t = 0.0
            self.flash_text = "ПОЕХАЛИ!"
            self.flash_color = self.CYAN
            self.flash_until = now + 0.75
        else:
            self._start_rps_round(now)

    def release(self):
        self.hands_hold_t = 0.0
        self._rps_hold_t = 0.0
        self._rps_votes = {"ROCK": 0, "SCISSORS": 0, "PAPER": 0}
        self._events.clear()
        self._last_t = time.time()

    # ==========================================================
    # ПОДРЕЖИМ 1: ПОЛОСЫ (ТЕЛО / POSE)
    # ==========================================================
    def _track_body(self, frame: np.ndarray, pose, hands: list, dt: float) -> tuple[float, bool, tuple | None]:
        """Возвращает (raw_x, hands_up, линия_корпуса_для_отрисовки)."""
        h, w = frame.shape[:2]
        self._using_fallback = False

        if pose is not None and len(pose) >= 25:
            ls, rs = pose[11], pose[12]
            lh, rh = pose[23], pose[24]
            lw, rw = pose[15], pose[16]
            le, re = pose[13], pose[14]

            # Если таз виден (стоишь) — используем таз как на скрине 1.4; иначе плечи (сидишь у ноута)
            use_hips = (
                _vis(lh) > 0.42 and _vis(rh) > 0.42
                and 0.05 < lh.y < 0.96 and 0.05 < rh.y < 0.96
            )
            p_a, p_b = (lh, rh) if use_hips else (ls, rs)
            raw_x = (p_a.x + p_b.x) * 0.5

            wrists_up = (
                _vis(lw) > 0.30 and _vis(rw) > 0.30
                and lw.y < ls.y - 0.04 and rw.y < rs.y - 0.04
            )
            # Если сидишь близко и запястья ушли за верх кадра — засчитываем поднятые локти
            elbows_up = (
                _vis(le) > 0.38 and _vis(re) > 0.38
                and le.y < ls.y - 0.02 and re.y < rs.y - 0.02
            )
            hands_up = bool(wrists_up or elbows_up)

            pa = (int(p_a.x * w), int(p_a.y * h))
            pb = (int(p_b.x * w), int(p_b.y * h))
            return max(0.02, min(0.98, raw_x)), hands_up, (pa, pb)

        # Запасной режим по руке, если тело не видно или модель Pose ещё не скачалась
        if hands:
            self._using_fallback = True
            hand = hands[0]
            raw_x = float(hand[9].x)
            hands_up = len(hands) >= 2 and hands[0][9].y < 0.42 and hands[1][9].y < 0.42
            return max(0.02, min(0.98, raw_x)), hands_up, None

        return self.player_x, False, None

    def _draw_body_line(self, frame: np.ndarray, line_pts, y_fallback: int, shield_on: bool):
        h, w = frame.shape[:2]
        dot_x = int(self.player_x * w)

        if line_pts is not None:
            pa, pb = line_pts
            mid_y = (pa[1] + pb[1]) // 2
            dx = pb[0] - pa[0]
            dy = pb[1] - pa[1]
            span = max(140, int(math.hypot(dx, dy) * 1.15))
            ang = math.atan2(dy, dx) if abs(dx) > 5 else 0.0
            # Приводим угол к горизонтали, чтобы линия не переворачивалась
            if ang > math.pi / 2:
                ang -= math.pi
            elif ang < -math.pi / 2:
                ang += math.pi
            hx = int(math.cos(ang) * span * 0.5)
            hy = int(math.sin(ang) * span * 0.5)
            x1, y1 = dot_x - hx, mid_y - hy
            x2, y2 = dot_x + hx, mid_y + hy
            dot_y = mid_y
        else:
            x1, x2 = dot_x - 75, dot_x + 75
            y1 = y2 = dot_y = y_fallback

        col = self.GREEN if shield_on else self.CYAN
        cv2.line(frame, (x1, y1), (x2, y2), col, 2, cv2.LINE_AA)
        if shield_on:
            cv2.circle(frame, (dot_x, dot_y), 22, self.CYAN, 2, cv2.LINE_AA)
        cv2.circle(frame, (dot_x, dot_y), 8, col, -1, cv2.LINE_AA)

    def _draw_item(self, frame: np.ndarray, cx: int, cy: int, radius: int, kind: str):
        if kind == "gem":
            cv2.circle(frame, (cx, cy), radius, self.CYAN_SOFT, -1, cv2.LINE_AA)
            cv2.circle(frame, (cx, cy), radius, (255, 255, 255), 1, cv2.LINE_AA)
            d = max(5, int(radius * 0.36))
            diamond = np.array([[cx, cy - d], [cx + d, cy], [cx, cy + d], [cx - d, cy]], dtype=np.int32)
            cv2.fillConvexPoly(frame, diamond, (12, 16, 22), cv2.LINE_AA)
        else:
            cv2.circle(frame, (cx, cy), radius, self.RED, -1, cv2.LINE_AA)
            cv2.circle(frame, (cx, cy), radius, (255, 230, 230), 1, cv2.LINE_AA)
            a = max(6, int(radius * 0.44))
            cv2.arrowedLine(frame, (cx, cy + a // 2), (cx, cy - a), (15, 15, 20), 2, cv2.LINE_AA, tipLength=0.45)

    def _draw_overlay_box(self, frame: np.ndarray, texts: list[dict], lines: list[tuple[str, int, tuple, bool]],
                          cy: int, accent: tuple, prog: float = 0.0):
        h, w = frame.shape[:2]
        pad_x, pad_y, gap = 22, 14, 8
        metrics = [_text_metrics(txt, sz, bld) for txt, sz, _, bld in lines]
        bw = max(m[0] for m in metrics) + pad_x * 2
        bh = sum(m[1] for m in metrics) + gap * (len(lines) - 1) + pad_y * 2 + (12 if prog > 0 else 0)
        x1 = max(12, (w - bw) // 2)
        y1 = max(12, cy - bh // 2)
        x2 = min(w - 12, x1 + bw)
        y2 = min(h - 12, y1 + bh)

        roi = frame[y1:y2, x1:x2]
        frame[y1:y2, x1:x2] = cv2.addWeighted(np.full_like(roi, self.BAR_BG), 0.86, roi, 0.14, 0.0)
        cv2.rectangle(frame, (x1, y1), (x2, y2), accent, 2)

        cur_y = y1 + pad_y
        for (txt, sz, col, bld), (tw, th, toff) in zip(lines, metrics):
            texts.append({"text": txt, "pos": (x1 + (bw - tw) // 2, cur_y - toff), "size": sz, "color": col, "bold": bld})
            cur_y += th + gap

        if prog > 0.0:
            by = y2 - 12
            cv2.rectangle(frame, (x1 + 16, by), (x2 - 16, by + 5), (45, 50, 65), -1)
            fill = int((x2 - x1 - 32) * max(0.0, min(1.0, prog)))
            if fill > 0:
                cv2.rectangle(frame, (x1 + 16, by), (x1 + 16 + fill, by + 5), accent, -1)

    def _process_lanes(self, frame: np.ndarray, hands: list, pose, now: float, dt: float) -> np.ndarray:
        h, w = frame.shape[:2]
        scale = max(0.90, min(2.2, w / 620.0))
        bar_sz = int(round(16 * scale))
        top_h = max(36, int(round(bar_sz * 2.15)))
        bot_h = max(38, int(round(bar_sz * 2.25)))
        play_y1, play_y2 = top_h, h - bot_h
        play_h = max(40, play_y2 - play_y1)
        lane_w = w / 3.0

        # Отслеживание корпуса и поднятых рук
        raw_x, hands_up, line_pts = self._track_body(frame, pose, hands, dt)
        self.player_x += (raw_x - self.player_x) * min(1.0, dt * 12.0)
        self.lane = 0 if self.player_x < 1.0 / 3.0 else (1 if self.player_x < 2.0 / 3.0 else 2)

        # Обновление щита с энергией
        if self.state == "PLAYING":
            if hands_up and not self.shield_locked and self.shield_energy > 0.04:
                self.shield_active = True
                self.shield_energy = max(0.0, self.shield_energy - 0.36 * dt)
                if self.shield_energy <= 0.01:
                    self.shield_active = False
                    self.shield_locked = True
            else:
                self.shield_active = False
                self.shield_energy = min(1.0, self.shield_energy + 0.28 * dt)
                if self.shield_locked and self.shield_energy >= 0.28:
                    self.shield_locked = False
        else:
            self.shield_active = bool(hands_up)
            self.shield_energy = min(1.0, self.shield_energy + 0.4 * dt)

        # Подсветка активной полосы
        lx1 = int(self.lane * lane_w)
        lx2 = int((self.lane + 1) * lane_w)
        lane_roi = frame[play_y1:play_y2, lx1:lx2]
        tint_col = (18, 42, 48) if not self.shield_active else (22, 58, 38)
        frame[play_y1:play_y2, lx1:lx2] = cv2.addWeighted(
            np.full_like(lane_roi, tint_col), 0.14, lane_roi, 0.86, 0.0
        )

        # Вертикальные разделители 3 полос (как на скрине 1.4)
        for i in (1, 2):
            sx = int(i * lane_w)
            cv2.line(frame, (sx, play_y1 + 10), (sx, play_y2 - 10), (230, 234, 240), 2, cv2.LINE_AA)

        # Логика игры
        if self.state in ("READY", "GAME_OVER"):
            if hands_up:
                self.hands_hold_t += dt
                need = 0.65 if self.state == "READY" else 0.90
                if self.hands_hold_t >= need:
                    self.restart()
            else:
                self.hands_hold_t = max(0.0, self.hands_hold_t - dt * 1.6)
        elif self.state == "PLAYING":
            if now >= self.spawn_t:
                kind = "gem" if random.random() < 0.42 else "hazard"
                spawn_lane = random.randint(0, 2)
                speed = min(0.76, 0.34 + self.score * 0.016)
                self.items.append({"lane": spawn_lane, "y": -0.05, "kind": kind, "speed": speed})
                interval = max(0.62, 1.32 - self.score * 0.024)
                self.spawn_t = now + interval

            remaining: list[dict] = []
            for it in self.items:
                it["y"] += it["speed"] * dt
                hit_window = 0.72 <= it["y"] <= 0.90
                if hit_window and it["lane"] == self.lane:
                    if it["kind"] == "gem":
                        self.score += 1
                        if self.score > self.best_score:
                            self.best_score = self.score
                        self.flash_text = "+1"
                        self.flash_color = self.CYAN
                        self.flash_until = now + 0.45
                        continue
                    else:
                        if self.shield_active:
                            self.score += 1
                            if self.score > self.best_score:
                                self.best_score = self.score
                            self.flash_text = "БЛОК +1"
                            self.flash_color = self.GREEN
                            self.flash_until = now + 0.55
                            continue
                        else:
                            self.lives -= 1
                            self.hit_flash_until = now + 0.32
                            self.flash_text = "-1 ЖИЗНЬ"
                            self.flash_color = self.RED
                            self.flash_until = now + 0.65
                            if self.lives <= 0:
                                self.state = "GAME_OVER"
                                _save_best_score(self.best_score)
                                self.hands_hold_t = 0.0
                            continue
                if it["y"] < 1.08:
                    remaining.append(it)
            self.items = remaining

        # Отрисовка падающих объектов
        gem_r = max(20, int(min(lane_w, play_h) * 0.14))
        haz_r = max(16, int(gem_r * 0.78))
        for it in self.items:
            cx = int((it["lane"] + 0.5) * lane_w)
            cy = int(play_y1 + it["y"] * play_h)
            if play_y1 - gem_r <= cy <= play_y2 + gem_r:
                self._draw_item(frame, cx, cy, gem_r if it["kind"] == "gem" else haz_r, it["kind"])

        # Линия корпуса + точка позиции игрока
        self._draw_body_line(frame, line_pts, int(play_y1 + play_h * 0.78), self.shield_active)

        # Красная вспышка при уроне
        if now < self.hit_flash_until:
            red_ov = np.full_like(frame[play_y1:play_y2, 0:w], (30, 20, 200))
            frame[play_y1:play_y2, 0:w] = cv2.addWeighted(red_ov, 0.28, frame[play_y1:play_y2, 0:w], 0.72, 0.0)

        # Углы внутри игровой области (не перекрывают текст баров)
        _draw_playfield_corners(frame, play_y1, play_y2)

        # Верхняя и нижняя панели
        frame[0:top_h, 0:w] = cv2.addWeighted(np.full_like(frame[0:top_h, 0:w], self.BAR_BG), 0.92, frame[0:top_h, 0:w], 0.08, 0.0)
        frame[play_y2:h, 0:w] = cv2.addWeighted(np.full_like(frame[play_y2:h, 0:w], self.BAR_BG), 0.92, frame[play_y2:h, 0:w], 0.08, 0.0)

        texts: list[dict] = []
        status_word = "Финиш" if self.state == "GAME_OVER" else ("Игра" if self.state == "PLAYING" else "Старт")
        top_text = f"{status_word} • {self.score}    Рекорд {self.best_score}"
        tw, th, toff = _text_metrics(top_text, bar_sz, True)
        texts.append({"text": top_text, "pos": (16, (top_h - th) // 2 - toff), "size": bar_sz, "color": self.WHITE, "bold": True})

        # Индикаторы жизней справа в верхнем баре
        life_r = max(6, int(top_h * 0.20))
        for i in range(3):
            cx = w - 20 - (2 - i) * (life_r * 2 + 8)
            cy = top_h // 2
            col = self.RED if i < self.lives else (55, 60, 72)
            cv2.circle(frame, (cx, cy), life_r, col, -1, cv2.LINE_AA)

        # Полоса энергии щита (тонкая линия под верхним баром)
        cv2.rectangle(frame, (0, top_h - 3), (w, top_h), (38, 42, 54), -1)
        en_w = int(w * self.shield_energy)
        en_col = self.RED if self.shield_locked else (self.GREEN if self.shield_active else self.CYAN)
        if en_w > 0:
            cv2.rectangle(frame, (0, top_h - 3), (en_w, top_h), en_col, -1)

        # Нижний бар (как на скрине 1.4)
        shield_str = "Щит" if self.shield_active else ("Перезарядка" if self.shield_locked else "")
        fb_tag = "  [рука]" if self._using_fallback else ""
        bot_text = f"X {self.player_x:.2f}    Полоса {self.lane + 1}    {shield_str}{fb_tag}"
        btw, bth, btoff = _text_metrics(bot_text, bar_sz, True)
        texts.append({"text": bot_text, "pos": (16, play_y2 + (bot_h - bth) // 2 - btoff), "size": bar_sz, "color": self.CYAN, "bold": True})

        hint_r = "[G] КНБ  [R] Заново"
        h_sz = max(11, int(round(12 * scale)))
        hrw, hrh, hroff = _text_metrics(hint_r, h_sz, False)
        if 16 + btw + 24 + hrw + 14 < w:
            texts.append({"text": hint_r, "pos": (w - 14 - hrw, play_y2 + (bot_h - hrh) // 2 - hroff), "size": h_sz, "color": (175, 185, 205), "bold": False})

        # Центральные плашки (READY / GAME_OVER / краткая вспышка очков)
        if self.state == "READY":
            prog = min(1.0, self.hands_hold_t / 0.65) if self.hands_hold_t > 0.0 else 0.0
            self._draw_overlay_box(
                frame, texts,
                [
                    ("1.4 ИГРА · ПОЛОСЫ", int(round(19 * scale)), self.CYAN, True),
                    ("Ромб: лови (+1)   Красная: уворот или ЩИТ", int(round(13 * scale)), self.WHITE, False),
                    ("Подними обе руки или нажми [R] для старта", int(round(13 * scale)), self.GREEN, True),
                ],
                play_y1 + play_h // 2, self.CYAN, prog,
            )
        elif self.state == "GAME_OVER":
            prog = min(1.0, self.hands_hold_t / 0.90) if self.hands_hold_t > 0.0 else 0.0
            self._draw_overlay_box(
                frame, texts,
                [
                    (f"ФИНИШ • {self.score}", int(round(22 * scale)), self.RED, True),
                    (f"Рекорд: {self.best_score}", int(round(15 * scale)), self.WHITE, True),
                    ("Руки вверх или [R] — ещё раз", int(round(13 * scale)), self.CYAN, False),
                ],
                play_y1 + play_h // 2, self.RED, prog,
            )
        elif now < self.flash_until and self.flash_text:
            fw, fh, foff = _text_metrics(self.flash_text, int(round(22 * scale)), True)
            texts.append({
                "text": self.flash_text,
                "pos": ((w - fw) // 2, play_y1 + 22 - foff),
                "size": int(round(22 * scale)),
                "color": self.flash_color,
                "bold": True,
            })

        return draw_texts_ru(frame, texts)

    # ==========================================================
    # ПОДРЕЖИМ 2: КАМЕНЬ-НОЖНИЦЫ-БУМАГА С КИРОЙ
    # ==========================================================
    def _classify_rps(self, hand) -> str:
        wrist = hand[0]

        def d(p1, p2) -> float:
            return math.hypot(p1.x - p2.x, p1.y - p2.y)

        def ext(tip: int, pip: int) -> bool:
            return d(hand[tip], wrist) > d(hand[pip], wrist) * 1.18

        idx, mid, ring, pinky = ext(8, 6), ext(12, 10), ext(16, 14), ext(20, 18)
        if not idx and not mid and not ring and not pinky:
            return "ROCK"
        if idx and mid and not ring and not pinky:
            return "SCISSORS"
        if idx and mid and ring and pinky:
            return "PAPER"
        return "NONE"

    def _start_rps_round(self, now: float):
        self.rps_phase = "COUNTDOWN"
        self.rps_phase_t = now
        self.rps_grace_until = 0.0
        self._rps_hold_t = 0.0
        self._rps_votes = {"ROCK": 0, "SCISSORS": 0, "PAPER": 0}

    def _finish_rps_round(self, user_move: str, now: float):
        kira_move = random.choice(("ROCK", "SCISSORS", "PAPER"))
        self.rps_last_user = user_move
        self.rps_last_kira = kira_move

        if user_move == kira_move:
            self.rps_draws += 1
            self.rps_outcome = "НИЧЬЯ"
            self.rps_phrase = random.choice(self.RPS_DRAW_LINES)
        elif self.RPS_BEATS[user_move] == kira_move:
            self.rps_user_score += 1
            self.rps_outcome = "ПОБЕДА"
            self.rps_phrase = random.choice(self.RPS_WIN_LINES)
        else:
            self.rps_kira_score += 1
            self.rps_outcome = "КИРА ВЫИГРАЛА"
            self.rps_phrase = random.choice(self.RPS_LOSE_LINES)

        self.rps_phase = "RESULT"
        self.rps_phase_t = now
        self._events.append((
            "RPS_RESULT",
            f"Ты: {self.RPS_NAMES[user_move]} | Кира: {self.RPS_NAMES[kira_move]} -> {self.rps_outcome}. {self.rps_phrase}",
        ))

    def _process_rps(self, frame: np.ndarray, hands: list, now: float, dt: float) -> np.ndarray:
        h, w = frame.shape[:2]
        scale = max(0.90, min(2.2, w / 620.0))
        bar_sz = int(round(16 * scale))
        top_h = max(36, int(round(bar_sz * 2.15)))
        bot_h = max(38, int(round(bar_sz * 2.25)))
        play_y1, play_y2 = top_h, h - bot_h
        play_h = max(40, play_y2 - play_y1)

        user_gesture = "NONE"
        if hands:
            draw_hand_skeleton(frame, hands[0], line_color=self.CYAN, dot_color=self.WHITE)
            user_gesture = self._classify_rps(hands[0])

        _draw_playfield_corners(frame, play_y1, play_y2, color=self.CYAN_SOFT)
        frame[0:top_h, 0:w] = cv2.addWeighted(np.full_like(frame[0:top_h, 0:w], self.BAR_BG), 0.92, frame[0:top_h, 0:w], 0.08, 0.0)
        frame[play_y2:h, 0:w] = cv2.addWeighted(np.full_like(frame[play_y2:h, 0:w], self.BAR_BG), 0.92, frame[play_y2:h, 0:w], 0.08, 0.0)

        texts: list[dict] = []
        top_txt = f"КНБ с Кирой    Ты {self.rps_user_score} : {self.rps_kira_score} Кира    Ничьи {self.rps_draws}"
        _, th, toff = _text_metrics(top_txt, bar_sz, True)
        texts.append({"text": top_txt, "pos": (16, (top_h - th) // 2 - toff), "size": bar_sz, "color": self.WHITE, "bold": True})

        cur_label = self.RPS_NAMES.get(user_gesture, "—")
        bot_txt = f"Жест: {cur_label}"
        btw, bth, btoff = _text_metrics(bot_txt, bar_sz, True)
        texts.append({"text": bot_txt, "pos": (16, play_y2 + (bot_h - bth) // 2 - btoff), "size": bar_sz, "color": self.CYAN, "bold": True})

        hint_r = "[G] Полосы  [R] Раунд"
        h_sz = max(11, int(round(12 * scale)))
        hrw, hrh, hroff = _text_metrics(hint_r, h_sz, False)
        if 16 + btw + 24 + hrw + 14 < w:
            texts.append({"text": hint_r, "pos": (w - 14 - hrw, play_y2 + (bot_h - hrh) // 2 - hroff), "size": h_sz, "color": (175, 185, 205), "bold": False})

        cy = play_y1 + play_h // 2
        if self.rps_phase == "IDLE":
            if user_gesture == "PAPER":
                self._rps_hold_t += dt
                if self._rps_hold_t >= 0.65:
                    self._start_rps_round(now)
            else:
                self._rps_hold_t = max(0.0, self._rps_hold_t - dt * 1.5)
            prog = min(1.0, self._rps_hold_t / 0.65)
            self._draw_overlay_box(
                frame, texts,
                [
                    ("КАМЕНЬ · НОЖНИЦЫ · БУМАГА", int(round(18 * scale)), self.CYAN, True),
                    ("Подержи ладонь (Бумага) или нажми [R]", int(round(13 * scale)), self.WHITE, False),
                ],
                cy, self.CYAN, prog,
            )
        elif self.rps_phase == "COUNTDOWN":
            elapsed = now - self.rps_phase_t
            if elapsed >= 1.9:
                if user_gesture != "NONE":
                    self._rps_votes[user_gesture] += 1
            if elapsed < 2.6:
                num = "3" if elapsed < 0.8 else ("2" if elapsed < 1.6 else ("1" if elapsed < 2.2 else "ХОДИ!"))
                col = self.WHITE if num != "ХОДИ!" else self.GREEN
                self._draw_overlay_box(
                    frame, texts,
                    [
                        (num, int(round(40 * scale)), col, True),
                        (f"Вижу: {cur_label}", int(round(14 * scale)), self.CYAN, False),
                    ],
                    cy, col,
                )
            else:
                best_move = max(self._rps_votes, key=self._rps_votes.get)
                if self._rps_votes[best_move] > 0:
                    self._finish_rps_round(best_move, now)
                elif user_gesture != "NONE":
                    self._finish_rps_round(user_gesture, now)
                else:
                    if self.rps_grace_until == 0.0:
                        self.rps_grace_until = now + 1.0
                    if now < self.rps_grace_until:
                        self._draw_overlay_box(
                            frame, texts,
                            [("ПОКАЖИ ЖЕСТ!", int(round(22 * scale)), self.RED, True)],
                            cy, self.RED,
                        )
                    else:
                        self.rps_phase = "IDLE"
        else:  # RESULT
            elapsed = now - self.rps_phase_t
            accent = self.GREEN if self.rps_outcome == "ПОБЕДА" else (self.RED if self.rps_outcome == "КИРА ВЫИГРАЛА" else self.CYAN)
            self._draw_overlay_box(
                frame, texts,
                [
                    (self.rps_outcome, int(round(22 * scale)), accent, True),
                    (f"Ты: {self.RPS_NAMES[self.rps_last_user]}   |   Кира: {self.RPS_NAMES[self.rps_last_kira]}", int(round(14 * scale)), self.WHITE, True),
                    (self.rps_phrase, int(round(13 * scale)), self.CYAN_SOFT, False),
                ],
                cy, accent,
            )
            if elapsed >= 3.2:
                self.rps_phase = "IDLE"

        return draw_texts_ru(frame, texts)

    def process(self, frame: np.ndarray, hands: list, face=None, pose=None) -> np.ndarray:
        now = time.time()
        dt = max(0.001, min(0.1, now - self._last_t))
        self._last_t = now

        if self.submode == "rps":
            return self._process_rps(frame, hands, now, dt)
        return self._process_lanes(frame, hands, pose, now, dt)