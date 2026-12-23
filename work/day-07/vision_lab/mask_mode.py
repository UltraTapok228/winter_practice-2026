"""
Опыт 1.5 «Маска»:
  • Очки и новогодняя шапка (поворачиваются и масштабируются по точкам FaceLandmarker)
  • Отношение Губы / глаза: при открытии рта (>= 0.12) из нижней губы сыплется снег
  • Контроль усталости (EAR / MAR): предупреждение при закрытых глазах или зевке
  • [M] — переключить маску (Очки + Шапка / Шапка / Очки)
  • [P] — сохранить снимок PNG в senses/vision_lab/snapshots/

Не зависит от модулей K.I.R.A.
"""

from datetime import datetime
import math
import os
import random
import time
import cv2
import numpy as np

try:
    from .hud_utils import draw_texts_ru, _get_font
except ImportError:
    from hud_utils import draw_texts_ru, _get_font

SNAPSHOT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "snapshots")


def _text_metrics(text: str, size: int, bold: bool = False) -> tuple[int, int, int]:
    if not text:
        return 0, 0, 0
    font = _get_font(size, bold)
    left, top, right, bottom = font.getbbox(text)
    return int(right - left), int(bottom - top), int(top)


def _dist(p1, p2) -> float:
    return math.hypot(p1[0] - p2[0], p1[1] - p2[1])


def _quad_bezier(p0: np.ndarray, p1: np.ndarray, p2: np.ndarray, steps: int = 12) -> list[np.ndarray]:
    ts = np.linspace(0.0, 1.0, steps)
    return [((1.0 - t) ** 2) * p0 + 2.0 * (1.0 - t) * t * p1 + (t ** 2) * p2 for t in ts]


def _save_png_unicode(path: str, frame: np.ndarray) -> bool:
    """Безопасное сохранение PNG на Windows даже при кириллице в пути."""
    ok, buf = cv2.imencode(".png", frame)
    if not ok:
        return False
    with open(path, "wb") as f:
        f.write(buf.tobytes())
    return True


class MaskMode:
    NAME = "1.5 Маска"
    NEED_FACE = True
    NEED_POSE = False

    # Индексы FaceMesh (совпадают с senses/face_monitor.py)
    LEFT_EYE = (362, 385, 387, 263, 373, 380)
    RIGHT_EYE = (33, 160, 158, 133, 153, 144)
    MOUTH = (78, 81, 13, 311, 308, 402, 14, 178)

    PRESETS = (
        ("both", "Очки + Шапка"),
        ("hat", "Шапка"),
        ("glasses", "Очки"),
    )

    SNOW_ON_RATIO = 0.12
    SNOW_OFF_RATIO = 0.08
    EAR_DROWSY = 0.16
    MAR_YAWN = 0.62
    DROWSY_HOLD_SEC = 1.8

    # Цвета (BGR)
    BAR_BG = (14, 16, 22)
    HUD_PINK = (195, 115, 255)
    CYAN = (255, 225, 0)
    RED_HAT = (52, 42, 232)
    RED_HAT_HI = (90, 82, 252)
    WHITE = (248, 250, 255)
    WARN_BLUE = (255, 190, 75)

    def __init__(self, initial_preset: str = "both"):
        keys = [k for k, _ in self.PRESETS]
        self._preset_idx = keys.index(initial_preset) if initial_preset in keys else 0
        self._particles: list[dict] = []
        self._events: list[tuple[str, object]] = []

        self._snow_active = False
        self._ratio = 0.0
        self._ear = 0.0
        self._mar = 0.0
        self._eyes_closed_start: float | None = None
        self._drowsy_alert = False

        self._want_snapshot = False
        self._flash_text = ""
        self._flash_until = 0.0
        self._last_t = time.time()

    @property
    def preset_key(self) -> str:
        return self.PRESETS[self._preset_idx][0]

    @property
    def preset_title(self) -> str:
        return self.PRESETS[self._preset_idx][1]

    def cycle_preset(self) -> str:
        self._preset_idx = (self._preset_idx + 1) % len(self.PRESETS)
        print(f"[Маска] Режим: {self.preset_title}")
        return self.preset_title

    def request_snapshot(self):
        self._want_snapshot = True

    def pop_events(self) -> list[tuple[str, object]]:
        if not self._events:
            return []
        out = self._events
        self._events = []
        return out

    def release(self):
        self._particles.clear()
        self._snow_active = False
        self._eyes_closed_start = None
        self._drowsy_alert = False
        self._want_snapshot = False
        self._events.clear()
        self._last_t = time.time()

    def _calc_ear(self, pts: list[tuple[float, float]], idx: tuple[int, ...]) -> float:
        v1 = _dist(pts[idx[1]], pts[idx[5]])
        v2 = _dist(pts[idx[2]], pts[idx[4]])
        h = _dist(pts[idx[0]], pts[idx[3]])
        return (v1 + v2) / (2.0 * h) if h > 0 else 0.3

    def _calc_mar(self, pts: list[tuple[float, float]]) -> float:
        idx = self.MOUTH
        v1 = _dist(pts[idx[1]], pts[idx[7]])
        v2 = _dist(pts[idx[2]], pts[idx[6]])
        v3 = _dist(pts[idx[3]], pts[idx[5]])
        h = _dist(pts[idx[0]], pts[idx[4]])
        return (v1 + v2 + v3) / (3.0 * h) if h > 0 else 0.0

    def _face_basis(self, pts: list[tuple[float, float]]) -> tuple[np.ndarray, np.ndarray, float, float]:
        """Возвращает (right, up, eye_span, face_w) в координатах кадра."""
        pa = np.array(pts[33], dtype=np.float32)
        pb = np.array(pts[263], dtype=np.float32)
        if pa[0] > pb[0]:
            pa, pb = pb, pa
        vec = pb - pa
        eye_span = float(np.linalg.norm(vec))
        if eye_span < 1e-3:
            right = np.array([1.0, 0.0], dtype=np.float32)
            eye_span = 80.0
        else:
            right = vec / eye_span
        # В OpenCV ось Y вниз, поэтому поворот (ux, uy) -> (uy, -ux) указывает вверх к макушке
        up = np.array([right[1], -right[0]], dtype=np.float32)
        face_w = max(eye_span * 1.48, _dist(pts[234], pts[454]))
        return right, up, eye_span, float(face_w)

    def _draw_santa_hat(self, frame: np.ndarray, pts: list[tuple[float, float]], right: np.ndarray, up: np.ndarray, face_w: float):
        forehead = np.array(pts[10], dtype=np.float32)
        base = forehead + up * (face_w * 0.06)
        hw = face_w * 0.54
        brim_t = max(10, int(round(face_w * 0.145)))

        p_left = base - right * (hw * 0.92) + up * (brim_t * 0.12)
        p_right = base + right * (hw * 0.92) + up * (brim_t * 0.12)
        p_tip = base + up * (face_w * 0.68) + right * (face_w * 0.38)
        c_left = base - right * (hw * 0.14) + up * (face_w * 0.78)
        c_right = base + right * (hw * 0.64) + up * (face_w * 0.36)

        poly_pts = _quad_bezier(p_left, c_left, p_tip, 14) + _quad_bezier(p_tip, c_right, p_right, 12)[1:]
        cap_poly = np.array([[int(round(p[0])), int(round(p[1]))] for p in poly_pts], dtype=np.int32)
        cv2.fillPoly(frame, [cap_poly], self.RED_HAT, cv2.LINE_AA)

        # Мягкий блик вдоль левой стороны колпака
        hi_a = base - right * (hw * 0.62) + up * (brim_t * 0.55)
        hi_c = base - right * (hw * 0.12) + up * (face_w * 0.58)
        hi_b = base + up * (face_w * 0.56) + right * (face_w * 0.12)
        hi_pts = np.array([[int(round(p[0])), int(round(p[1]))] for p in _quad_bezier(hi_a, hi_c, hi_b, 10)], dtype=np.int32)
        cv2.polylines(frame, [hi_pts], False, self.RED_HAT_HI, max(2, int(face_w * 0.035)), cv2.LINE_AA)

        # Белая пушистая опушка с лёгкой тенью
        b1 = base - right * hw
        b2 = base + right * hw
        sh1 = (int(round(b1[0] - up[0] * 3)), int(round(b1[1] - up[1] * 3)))
        sh2 = (int(round(b2[0] - up[0] * 3)), int(round(b2[1] - up[1] * 3)))
        cv2.line(frame, sh1, sh2, (200, 204, 215), brim_t + 2, cv2.LINE_AA)
        cv2.line(
            frame,
            (int(round(b1[0])), int(round(b1[1]))),
            (int(round(b2[0])), int(round(b2[1]))),
            self.WHITE,
            brim_t,
            cv2.LINE_AA,
        )

        # Помпон
        tip_xy = (int(round(p_tip[0])), int(round(p_tip[1])))
        pom_r = max(7, int(round(face_w * 0.095)))
        cv2.circle(frame, tip_xy, pom_r + 1, (205, 210, 222), -1, cv2.LINE_AA)
        cv2.circle(frame, tip_xy, pom_r, self.WHITE, -1, cv2.LINE_AA)

    def _lens_polygon(self, center: np.ndarray, right: np.ndarray, up: np.ndarray, lw: float, lh: float) -> np.ndarray:
        ch = 0.28
        raw = [
            (-lw * (1 - ch), lh),
            (lw * (1 - ch), lh),
            (lw, lh * (1 - ch * 1.1)),
            (lw * 0.94, -lh * (1 - ch * 1.2)),
            (lw * (1 - ch * 1.4), -lh),
            (-lw * (1 - ch * 1.4), -lh),
            (-lw * 0.94, -lh * (1 - ch * 1.2)),
            (-lw, lh * (1 - ch * 1.1)),
        ]
        pts = [center + right * rx + up * ry for rx, ry in raw]
        return np.array([[int(round(p[0])), int(round(p[1]))] for p in pts], dtype=np.int32)

    def _draw_glasses(self, frame: np.ndarray, pts: list[tuple[float, float]], right: np.ndarray, up: np.ndarray, eye_span: float):
        h, w = frame.shape[:2]
        ea = (np.array(pts[33], dtype=np.float32) + np.array(pts[133], dtype=np.float32)) * 0.5
        eb = (np.array(pts[362], dtype=np.float32) + np.array(pts[263], dtype=np.float32)) * 0.5
        gl_l, gl_r = (ea, eb) if ea[0] <= eb[0] else (eb, ea)

        span = max(36.0, float(np.linalg.norm(gl_r - gl_l)))
        lw = span * 0.36
        lh = span * 0.23
        poly_l = self._lens_polygon(gl_l, right, up, lw, lh)
        poly_r = self._lens_polygon(gl_r, right, up, lw, lh)

        # Полупрозрачная тонировка линз только в ROI вокруг очков
        all_p = np.vstack([poly_l, poly_r])
        rx1 = max(0, int(np.min(all_p[:, 0])) - 8)
        ry1 = max(0, int(np.min(all_p[:, 1])) - 8)
        rx2 = min(w, int(np.max(all_p[:, 0])) + 8)
        ry2 = min(h, int(np.max(all_p[:, 1])) + 8)
        if rx2 > rx1 and ry2 > ry1:
            roi = frame[ry1:ry2, rx1:rx2]
            overlay = roi.copy()
            off = np.array([rx1, ry1], dtype=np.int32)
            cv2.fillPoly(overlay, [poly_l - off, poly_r - off], (18, 22, 34), cv2.LINE_AA)
            frame[ry1:ry2, rx1:rx2] = cv2.addWeighted(overlay, 0.62, roi, 0.38, 0.0)

        # Лёгкие блики на стёклах
        for gc in (gl_l, gl_r):
            s1 = gc - right * (lw * 0.45) - up * (lh * 0.55)
            s2 = gc - right * (lw * 0.08) + up * (lh * 0.55)
            cv2.line(
                frame,
                (int(round(s1[0])), int(round(s1[1]))),
                (int(round(s2[0])), int(round(s2[1]))),
                (170, 215, 230),
                max(1, int(span * 0.03)),
                cv2.LINE_AA,
            )

        rim_t = max(2, int(round(span * 0.038)))
        cv2.polylines(frame, [poly_l, poly_r], True, self.CYAN, rim_t, cv2.LINE_AA)

        # Переносица
        br_l = gl_l + right * (lw * 0.94) + up * (lh * 0.25)
        br_r = gl_r - right * (lw * 0.94) + up * (lh * 0.25)
        cv2.line(
            frame,
            (int(round(br_l[0])), int(round(br_l[1]))),
            (int(round(br_r[0])), int(round(br_r[1]))),
            self.CYAN,
            rim_t,
            cv2.LINE_AA,
        )

        # Дужки к вискам
        ta, tb = np.array(pts[234], dtype=np.float32), np.array(pts[454], dtype=np.float32)
        t_l, t_r = (ta, tb) if ta[0] <= tb[0] else (tb, ta)
        el_l = gl_l - right * (lw * 0.96) + up * (lh * 0.30)
        el_r = gl_r + right * (lw * 0.96) + up * (lh * 0.30)
        cv2.line(frame, (int(round(el_l[0])), int(round(el_l[1]))), (int(round(t_l[0])), int(round(t_l[1]))), self.CYAN, max(1, rim_t - 1), cv2.LINE_AA)
        cv2.line(frame, (int(round(el_r[0])), int(round(el_r[1]))), (int(round(t_r[0])), int(round(t_r[1]))), self.CYAN, max(1, rim_t - 1), cv2.LINE_AA)

    def _update_and_draw_snow(self, frame: np.ndarray, origin: tuple[float, float] | None, mouth_w: float, scale: float, dt: float):
        h, w = frame.shape[:2]

        if self._snow_active and origin is not None:
            ox, oy = origin
            count = 9 if w >= 800 else 7
            spread = max(14.0, mouth_w * 0.28)
            for _ in range(count):
                dx = random.uniform(-spread, spread)
                vx = dx * random.uniform(2.6, 5.2) + random.uniform(-18.0, 18.0) * scale
                vy = random.uniform(95.0, 210.0) * scale
                life = random.uniform(0.65, 1.35)
                self._particles.append({
                    "x": ox + dx,
                    "y": oy + random.uniform(-2.0, 6.0),
                    "vx": vx,
                    "vy": vy,
                    "r": random.uniform(2.4, 5.8) * scale * 0.82,
                    "life": life,
                    "max_life": life,
                    "drift": random.uniform(0.0, math.pi * 2.0),
                })

        if len(self._particles) > 280:
            self._particles = self._particles[-280:]

        now_s = time.time()
        alive: list[dict] = []
        for p in self._particles:
            p["life"] -= dt
            if p["life"] <= 0:
                continue
            p["x"] += (p["vx"] + math.sin(now_s * 5.0 + p["drift"]) * 18.0 * scale) * dt
            p["y"] += p["vy"] * dt
            p["vy"] += 155.0 * scale * dt
            if -12 <= p["x"] <= w + 12 and -12 <= p["y"] <= h + 12:
                alive.append(p)
        self._particles = alive

        if not alive:
            return

        xs = [int(p["x"]) for p in alive]
        ys = [int(p["y"]) for p in alive]
        rx1 = max(0, min(xs) - 10)
        ry1 = max(0, min(ys) - 10)
        rx2 = min(w, max(xs) + 10)
        ry2 = min(h, max(ys) + 10)
        if rx2 <= rx1 or ry2 <= ry1:
            return

        for p in alive:
            alpha = max(0.0, min(1.0, p["life"] / p["max_life"]))
            rad = max(2, int(round(p["r"] * (0.55 + 0.45 * alpha))))
            cx, cy = int(round(p["x"])), int(round(p["y"]))
            shade = int(195 + 60 * alpha)
            cv2.circle(frame, (cx, cy), rad, (shade, shade, 255), -1, cv2.LINE_AA)

    def _draw_top_badge(self, frame: np.ndarray, texts: list[dict], label: str, accent: tuple, scale: float, y_top: int = 16):
        h, w = frame.shape[:2]
        sz = int(round(14 * scale))
        tw, th, toff = _text_metrics(label, sz, True)
        px = int(round(12 * scale))
        py = int(round(7 * scale))
        bx1 = max(12, (w - tw) // 2 - px)
        by1 = y_top
        bx2 = min(w - 12, bx1 + tw + px * 2)
        by2 = by1 + th + py * 2
        if bx2 > bx1 and by2 < h:
            roi = frame[by1:by2, bx1:bx2]
            frame[by1:by2, bx1:bx2] = cv2.addWeighted(np.full_like(roi, self.BAR_BG), 0.84, roi, 0.16, 0.0)
            cv2.rectangle(frame, (bx1, by1), (bx2, by2), accent, 1)
            texts.append({"text": label, "pos": (bx1 + px, by1 + py - toff), "size": sz, "color": accent, "bold": True})

    def process(self, frame: np.ndarray, hands: list, face=None) -> np.ndarray:
        h, w = frame.shape[:2]
        now = time.time()
        dt = max(0.001, min(0.1, now - self._last_t))
        self._last_t = now
        scale = max(0.92, min(2.2, w / 620.0))

        snow_origin = None
        mouth_w = 0.0
        yawn_now = False

        if face is not None and len(face) >= 455:
            pts = [(lm.x * w, lm.y * h) for lm in face]
            right, up, eye_span, face_w = self._face_basis(pts)

            # Отношение раскрытия губ к ширине глаз (как в задании 1.5)
            lip_gap = _dist(pts[13], pts[14])
            eye_dist = max(1e-4, _dist(pts[33], pts[263]))
            self._ratio = lip_gap / eye_dist

            if self._ratio >= self.SNOW_ON_RATIO:
                self._snow_active = True
            elif self._ratio <= self.SNOW_OFF_RATIO:
                self._snow_active = False

            # EAR (глаза) и MAR (зевок) — связь с контролем усталости K.I.R.A.
            self._ear = (self._calc_ear(pts, self.LEFT_EYE) + self._calc_ear(pts, self.RIGHT_EYE)) * 0.5
            self._mar = self._calc_mar(pts)
            yawn_now = self._mar > self.MAR_YAWN

            if self._ear < self.EAR_DROWSY:
                if self._eyes_closed_start is None:
                    self._eyes_closed_start = now
                elif (now - self._eyes_closed_start) >= self.DROWSY_HOLD_SEC:
                    self._drowsy_alert = True
            else:
                self._eyes_closed_start = None
                self._drowsy_alert = False

            preset = self.preset_key
            if preset in ("both", "glasses"):
                self._draw_glasses(frame, pts, right, up, eye_span)
            if preset in ("both", "hat"):
                self._draw_santa_hat(frame, pts, right, up, face_w)

            snow_origin = pts[14]
            mouth_w = _dist(pts[78], pts[308])
        else:
            self._snow_active = False
            self._ratio = 0.0
            self._drowsy_alert = False
            self._eyes_closed_start = None

        self._update_and_draw_snow(frame, snow_origin, mouth_w, scale, dt)

        # Нижний HUD-бар в стиле превью 1.5
        bar_sz = int(round(16 * scale))
        bar_h = min(h // 3, max(40, int(round(bar_sz * 2.2))))
        bar_y1 = h - bar_h
        bar_roi = frame[bar_y1:h, 0:w]
        frame[bar_y1:h, 0:w] = cv2.addWeighted(np.full_like(bar_roi, self.BAR_BG), 0.90, bar_roi, 0.10, 0.0)

        texts: list[dict] = []
        if face is not None:
            snow_lbl = "   Снег" if self._snow_active else ""
            status = f"{self.preset_title}   Губы / глаза {self._ratio:.2f}{snow_lbl}"
        else:
            status = f"{self.preset_title}   Лицо не найдено"

        tw, th, toff = _text_metrics(status, bar_sz, True)
        texts.append({
            "text": status,
            "pos": (16, bar_y1 + (bar_h - th) // 2 - toff),
            "size": bar_sz,
            "color": self.HUD_PINK,
            "bold": True,
        })

        hint_r = "[M] Маска  [P] Снимок"
        h_sz = max(11, int(round(12 * scale)))
        hrw, hrh, hroff = _text_metrics(hint_r, h_sz, False)
        if 16 + tw + 24 + hrw + 14 < w:
            texts.append({
                "text": hint_r,
                "pos": (w - 14 - hrw, bar_y1 + (bar_h - hrh) // 2 - hroff),
                "size": h_sz,
                "color": (185, 192, 210),
                "bold": False,
            })

        # Сохраняем чистый снимок ДО рисования временной плашки уведомления
        if self._want_snapshot:
            self._want_snapshot = False
            snap_frame = draw_texts_ru(frame.copy(), texts)
            os.makedirs(SNAPSHOT_DIR, exist_ok=True)
            fname = f"mask_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
            fpath = os.path.join(SNAPSHOT_DIR, fname)
            if _save_png_unicode(fpath, snap_frame):
                self._flash_text = f"Снимок сохранён: {fname}"
                self._events.append(("MASK_SNAPSHOT", fpath))
            else:
                self._flash_text = "Ошибка сохранения снимка"
            self._flash_until = now + 1.25

        if now < self._flash_until and self._flash_text:
            self._draw_top_badge(frame, texts, self._flash_text, (130, 255, 180), scale, 16)
        elif self._drowsy_alert:
            # Лёгкая пульсирующая рамка усталости
            cv2.rectangle(frame, (4, 4), (w - 5, bar_y1 - 4), self.WARN_BLUE, 2)
            self._draw_top_badge(frame, texts, f"Сонливость (EAR {self._ear:.2f}) — пора спать?", self.WARN_BLUE, scale, 16)
        elif yawn_now:
            self._draw_top_badge(frame, texts, f"Зевок (MAR {self._mar:.2f})", self.CYAN, scale, 16)

        return draw_texts_ru(frame, texts)