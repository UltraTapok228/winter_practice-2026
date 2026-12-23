"""
Опыт 1.2 «Галактика»: спиральное облако частиц между двумя ладонями.
Расстояние между основаниями указательных пальцев (05) задаёт радиус и наклон диска.
При сближении рук вращение ускоряется. Работает и внутри K.I.R.A., и автономно.
"""

import math
import time
import cv2
import numpy as np

try:
    from .hud_utils import draw_hand_skeleton, draw_hud_corners, draw_texts_ru
except ImportError:
    from hud_utils import draw_hand_skeleton, draw_hud_corners, draw_texts_ru


class GalaxyMode:
    NAME = "1.2 Галактика"
    NEED_FACE = False

    # Палитра (BGR) в стиле референса: лавандовый скелет и бело-розово-фиолетовая спираль
    SKELETON_LINE = (220, 40, 150)
    SKELETON_DOT = (255, 110, 220)
    ANCHOR_DOT = (255, 220, 0)
    TEXT_ACCENT = (255, 150, 245)

    FLATTEN_Y = 0.54
    RADIUS_SCALE = 0.435  # 250 / 576 ≈ 0.434 как на макете

    def __init__(self, num_particles: int = 4200, seed: int = 42):
        rng = np.random.default_rng(seed)

        n_arm = int(num_particles * 0.78)
        n_core = int(num_particles * 0.12)
        n_dust = num_particles - n_arm - n_core

        # 1. Два плотных спиральных рукава (1.55 оборота -> 3 чётких витка по краям)
        t_arm = np.linspace(0.03, 1.0, n_arm)
        arm_idx = np.arange(n_arm) % 2
        angle_arm = arm_idx * np.pi - t_arm * (3.1 * np.pi)
        angle_arm += rng.normal(0.0, 0.035 + 0.075 * t_arm, n_arm)
        r_arm = (t_arm ** 0.94) + rng.normal(0.0, 0.012 + 0.022 * t_arm, n_arm)
        r_arm = np.clip(r_arm, 0.0, 1.08)

        # 2. Яркое плотное ядро (S-образный центр)
        t_core = rng.uniform(0.0, 0.24, n_core)
        core_idx = rng.integers(0, 2, n_core)
        angle_core = core_idx * np.pi - t_core * (3.1 * np.pi) + rng.normal(0.0, 0.22, n_core)
        r_core = np.clip(t_core * 0.95 + rng.normal(0.0, 0.018, n_core), 0.0, 0.28)

        # 3. Редкая звёздная пыль по краям
        t_dust = rng.uniform(0.18, 1.06, n_dust)
        dust_idx = rng.integers(0, 2, n_dust)
        angle_dust = dust_idx * np.pi - t_dust * (3.1 * np.pi) + rng.normal(0.0, 0.28, n_dust)
        r_dust = np.clip(t_dust + rng.normal(0.0, 0.055, n_dust), 0.08, 1.15)

        # Объединяем частицы (порядок важен: яркое ядро рисуется поверх внешних рукавов)
        self._r = np.concatenate([r_dust, r_arm, r_core]).astype(np.float32)
        self._theta = np.concatenate([angle_dust, angle_arm, angle_core]).astype(np.float32)
        self._phase = rng.uniform(0.0, 2.0 * np.pi, num_particles).astype(np.float32)

        # Цвета BGR: горячее белое ядро -> пастельно-розовый -> фиолетовый + редкие бирюзовые искры
        colors = np.zeros((num_particles, 3), dtype=np.float32)
        r_norm = np.clip(self._r, 0.0, 1.0)

        c_white = np.array([255.0, 235.0, 255.0], dtype=np.float32)   # яркое ядро
        c_pink = np.array([230.0, 30.0, 255.0], dtype=np.float32)     # насыщенный неон-маджента
        c_violet = np.array([200.0, 10.0, 130.0], dtype=np.float32)   # глубокий фиолетовый
        c_mint = np.array([255.0, 220.0, 0.0], dtype=np.float32)      # яркий циан для искр

        inner_mask = r_norm < 0.30
        k_in = (r_norm[inner_mask] / 0.30)[:, None]
        colors[inner_mask] = c_white * (1.0 - k_in) + c_pink * k_in

        outer_mask = ~inner_mask
        k_out = ((r_norm[outer_mask] - 0.30) / 0.70)[:, None]
        colors[outer_mask] = c_pink * (1.0 - k_out) + c_violet * k_out

        # Лёгкие бирюзово-белые искорки на внешних витках
        mint_mask = (r_norm > 0.55) & (rng.random(num_particles) < 0.17)
        colors[mint_mask] = c_mint

        # Небольшой разброс яркости
        colors *= rng.uniform(0.82, 1.0, (num_particles, 1)).astype(np.float32)
        self._colors = np.clip(colors, 0, 255).astype(np.float32)

        # Маска более «толстых» частиц (хребет спирали и центр)
        self._bold_mask = np.zeros(num_particles, dtype=bool)
        self._bold_mask[n_dust:] = (rng.random(n_arm + n_core) < 0.55) | (self._r[n_dust:] < 0.35)

        # Состояние анимации и сглаживания
        self._cx = None
        self._cy = None
        self._radius = 0.0
        self._dist_px = 0.0
        self._tilt = 0.0
        self._spin = 0.0
        self._alpha = 0.0
        self._last_t = time.time()

    def release(self):
        self._alpha = 0.0
        self._dist_px = 0.0
        self._last_t = time.time()

    def _render_galaxy(self, frame: np.ndarray, now: float):
        if self._alpha < 0.02 or self._radius < 12.0 or self._cx is None:
            return

        h, w = frame.shape[:2]
        cos_t = math.cos(self._tilt)
        sin_t = math.sin(self._tilt)

        # Полярные -> наклонённый эллипс -> координаты экрана
        angles = self._theta + self._spin
        rad = self._r * self._radius
        lx = rad * np.cos(angles)
        ly = rad * np.sin(angles) * self.FLATTEN_Y

        xs = (self._cx + lx * cos_t - ly * sin_t).astype(np.int32)
        ys = (self._cy + lx * sin_t + ly * cos_t).astype(np.int32)

        # Мерцание частиц
        twinkle = (0.82 + 0.18 * np.sin(now * 4.5 + self._phase))[:, None]
        cols = np.clip(self._colors * twinkle, 0, 255)

        # 1. Мягкое свечение внутри ограничивающего прямоугольника (быстро на 1/4 масштаба)
        rx1 = max(0, int(self._cx - self._radius * 1.25))
        ry1 = max(0, int(self._cy - self._radius * 1.25))
        rx2 = min(w, int(self._cx + self._radius * 1.25))
        ry2 = min(h, int(self._cy + self._radius * 1.25))

        if (rx2 - rx1) > 10 and (ry2 - ry1) > 10:
            roi_w = rx2 - rx1
            roi_h = ry2 - ry1
            glow = np.zeros((roi_h, roi_w, 3), dtype=np.uint8)
            gxs = xs - rx1
            gys = ys - ry1
            gval = (gxs >= 0) & (gxs < roi_w) & (gys >= 0) & (gys < roi_h)
            glow[gys[gval], gxs[gval]] = cols[gval].astype(np.uint8)

            small = cv2.resize(glow, (max(2, roi_w // 4), max(2, roi_h // 4)))
            small = cv2.GaussianBlur(small, (7, 7), 0)
            glow = cv2.resize(small, (roi_w, roi_h))

            roi = frame[ry1:ry2, rx1:rx2]
            frame[ry1:ry2, rx1:rx2] = cv2.addWeighted(roi, 1.0, glow, 0.50 * self._alpha, 0.0)

        # 2. Чёткие частицы (сначала утолщённый хребет, затем основные точки)
        valid = (xs >= 1) & (xs < w - 1) & (ys >= 1) & (ys < h - 1)
        a = 1.0 * self._alpha

        bold = valid & self._bold_mask
        if np.any(bold):
            bx, by = xs[bold], ys[bold]
            bc = cols[bold]
            for ox, oy in ((1, 0), (0, 1)):
                px_orig = frame[by + oy, bx + ox].astype(np.float32)
                frame[by + oy, bx + ox] = np.clip(px_orig * (1.0 - a * 0.72) + bc * (a * 0.72), 0, 255).astype(np.uint8)

        vx, vy = xs[valid], ys[valid]
        vc = cols[valid]
        if len(vx) > 0:
            px_orig = frame[vy, vx].astype(np.float32)
            frame[vy, vx] = np.clip(px_orig * (1.0 - a) + vc * a, 0, 255).astype(np.uint8)

    def process(self, frame: np.ndarray, hands: list, face=None) -> np.ndarray:
        h, w = frame.shape[:2]
        now = time.time()
        dt = max(0.001, min(0.1, now - self._last_t))
        self._last_t = now

        draw_hud_corners(frame)
        status_hint = ""

        if len(hands) >= 2:
            # Берём две руки и сортируем слева направо по основанию указательного пальца (05)
            h_data = []
            for hand in hands[:2]:
                pts = draw_hand_skeleton(
                    frame, hand, line_color=self.SKELETON_LINE, dot_color=self.SKELETON_DOT
                )
                h_data.append(pts[5])
            h_data.sort(key=lambda p: p[0])
            p1, p2 = h_data[0], h_data[1]

            # Тонкая соединительная линия и крупные опорные точки на обеих ладонях
            line_overlay = frame.copy()
            cv2.line(line_overlay, p1, p2, (255, 255, 255), 1, cv2.LINE_AA)
            frame = cv2.addWeighted(line_overlay, 0.70, frame, 0.30, 0)
            cv2.circle(frame, p1, 7, self.ANCHOR_DOT, -1, cv2.LINE_AA)
            cv2.circle(frame, p2, 7, self.ANCHOR_DOT, -1, cv2.LINE_AA)

            target_cx = (p1[0] + p2[0]) * 0.5
            target_cy = (p1[1] + p2[1]) * 0.5
            dx = p2[0] - p1[0]
            dy = p2[1] - p1[1]
            dist_px = math.hypot(dx, dy)
            target_radius = max(55.0, min(min(w, h) * 0.48, dist_px * self.RADIUS_SCALE))
            target_tilt = math.atan2(dy, dx) * 0.75

            if self._cx is None or self._alpha < 0.05:
                self._cx, self._cy = target_cx, target_cy
                self._radius = target_radius
                self._tilt = target_tilt
            else:
                self._cx += (target_cx - self._cx) * 0.30
                self._cy += (target_cy - self._cy) * 0.30
                self._radius += (target_radius - self._radius) * 0.25
                self._tilt += (target_tilt - self._tilt) * 0.20

            self._dist_px = dist_px
            self._alpha = min(1.0, self._alpha + dt * 5.0)
        else:
            if len(hands) == 1:
                pts = draw_hand_skeleton(
                    frame, hands[0], line_color=self.SKELETON_LINE, dot_color=self.SKELETON_DOT
                )
                cv2.circle(frame, pts[5], 7, self.ANCHOR_DOT, -1, cv2.LINE_AA)
                status_hint = "Покажи вторую ладонь"
            else:
                status_hint = "Покажи две ладони"

            self._dist_px = 0.0
            self._alpha = max(0.0, self._alpha - dt * 3.5)

        # Чем ближе ладони — тем быстрее вращается галактика
        max_r = max(120.0, min(w, h) * 0.48)
        spin_speed = 0.65 + (1.0 - min(1.0, self._radius / max_r)) * 1.45
        self._spin -= spin_speed * dt

        self._render_galaxy(frame, now)

        # Нижняя строка телеметрии
        bar_h = 38
        bar_overlay = frame.copy()
        cv2.rectangle(bar_overlay, (0, h - bar_h), (w, h), (12, 13, 18), -1)
        frame = cv2.addWeighted(bar_overlay, 0.84, frame, 0.16, 0)

        disp_rad = int(round(self._radius)) if self._alpha > 0.05 else 0
        telemetry = f"Галактика    Расстояние {int(round(self._dist_px)):>3} px    Радиус {disp_rad:>3} px"
        if status_hint:
            telemetry += f"    • {status_hint}"

        return draw_texts_ru(
            frame,
            [{"text": telemetry, "pos": (16, h - 29), "size": 15, "color": self.TEXT_ACCENT, "bold": True}],
        )