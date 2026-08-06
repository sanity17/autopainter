"""
color_calibrator.py
-------------------
Precision colour-wheel / brightness-slider mapping and auto-calibration
for Hexedrawer Fable 5.

Mapping
  Hue        → angle on the wheel (with rotation offset & cw/ccw)
  Saturation → radial distance from centre
  Value      → position along the brightness slider

Auto-calibration
  User clicks three known colours (R, G, B) on the wheel; a linear /
  circular regression estimates centre, radius and rotation offset.
"""

from __future__ import annotations

import colorsys
import logging
import math
from typing import Any, List, Optional, Sequence, Tuple

import numpy as np

logger = logging.getLogger(__name__)

Point = Tuple[float, float]
RGB = Tuple[int, int, int]


class ColorCalibrator:
    """Map palette RGB colours onto on-screen picker coordinates."""

    def __init__(self, config: Any) -> None:
        self.config = config

    # ------------------------------------------------------------------
    # Colour math
    # ------------------------------------------------------------------
    @staticmethod
    def rgb_to_hsv(r: float, g: float, b: float) -> Tuple[float, float, float]:
        """RGB (0-255) → HSV (H: 0..360, S: 0..1, V: 0..1)."""
        h, s, v = colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)
        return h * 360.0, s, v

    def get_color_picker_coords(
        self, rgb_tuple: Sequence[float]
    ) -> Tuple[Point, Point]:
        """
        Map an RGB triple to screen coordinates.

        Returns
        -------
        (wheel_xy, slider_xy)
        """
        r, g, b = (float(c) for c in rgb_tuple)
        h_deg, s, v = self.rgb_to_hsv(r, g, b)

        circle_params = self.config.get("circle_params_calib", [500, 500, 100, 0.0])
        cx = float(circle_params[0])
        cy = float(circle_params[1])
        radius = float(circle_params[2])
        rot_offset = float(circle_params[3])
        direction = self.config.get("palette_rotation_direction_calib", "ccw")

        # Hue → angle
        h_rad = math.radians(h_deg)
        if direction == "cw":
            h_rad = -h_rad
        final_angle = h_rad + rot_offset
        dist = s * radius

        # Screen Y grows downward → invert sin
        wheel_x = cx + dist * math.cos(final_angle)
        wheel_y = cy - dist * math.sin(final_angle)

        # Brightness slider
        slider_params = self.config.get("slider_params_calib", [400, 650, 600, 650])
        x_start = float(slider_params[0])
        y_start = float(slider_params[1])
        if len(slider_params) >= 4:
            x_end = float(slider_params[2])
            y_end = float(slider_params[3])
        elif len(slider_params) == 3:
            x_end = float(slider_params[2])
            y_end = y_start
        else:
            x_end = x_start + 200.0
            y_end = y_start

        slider_x = x_start + v * (x_end - x_start)
        slider_y = y_start + v * (y_end - y_start)

        return (wheel_x, wheel_y), (slider_x, slider_y)

    # ------------------------------------------------------------------
    # Manual calibration helpers
    # ------------------------------------------------------------------
    def calibrate_circle(
        self, center_pt: Point, perimeter_pt: Point
    ) -> List[float]:
        """
        From centre + a perimeter point at 0° hue, compute
        ``[cx, cy, radius, rotation_offset]``.
        """
        cx, cy = float(center_pt[0]), float(center_pt[1])
        px, py = float(perimeter_pt[0]), float(perimeter_pt[1])

        dx = px - cx
        dy = cy - py  # invert screen Y → cartesian
        radius = math.hypot(dx, dy)
        rot_offset = math.atan2(dy, dx)

        circle_params = [cx, cy, radius, rot_offset]
        self.config.set("circle_params_calib", circle_params)
        logger.info(
            "Calibrated circle: cx=%.1f cy=%.1f r=%.2f rot=%.4f rad",
            cx,
            cy,
            radius,
            rot_offset,
        )
        return circle_params

    def calibrate_slider(self, start_pt: Point, end_pt: Point) -> List[float]:
        """From 0% and 100% brightness endpoints, store slider params."""
        x_start, y_start = float(start_pt[0]), float(start_pt[1])
        x_end, y_end = float(end_pt[0]), float(end_pt[1])
        slider_params = [x_start, y_start, x_end, y_end]
        self.config.set("slider_params_calib", slider_params)
        logger.info(
            "Calibrated slider: start=(%.1f,%.1f) end=(%.1f,%.1f)",
            x_start,
            y_start,
            x_end,
            y_end,
        )
        return slider_params

    # ------------------------------------------------------------------
    # Auto-calibration from 3 known colours (R, G, B)
    # ------------------------------------------------------------------
    def auto_calibrate_from_rgb_clicks(
        self,
        clicks: Sequence[Tuple[RGB, Point]],
    ) -> Optional[List[float]]:
        """
        Estimate wheel centre / radius / rotation from ≥3 (rgb, screen_pt)
        samples. Ideal input is fully-saturated Red, Green, Blue.

        Uses a geometric circle fit on the click positions for (cx, cy, r),
        then solves for the mean rotation offset that aligns each sample's
        hue angle with its observed bearing from the centre.
        """
        if len(clicks) < 3:
            logger.error("Auto-calibration requires at least 3 sample clicks.")
            return None

        pts = np.array([[p[0], p[1]] for _, p in clicks], dtype=np.float64)
        cx, cy, radius = self._fit_circle(pts)
        if radius <= 1e-3:
            logger.error("Auto-calibration produced degenerate radius.")
            return None

        direction = self.config.get("palette_rotation_direction_calib", "ccw")
        offsets: List[float] = []
        for rgb, (px, py) in clicks:
            h_deg, s, _v = self.rgb_to_hsv(*rgb)
            if s < 0.05:
                continue  # near-grey – angle undefined
            h_rad = math.radians(h_deg)
            if direction == "cw":
                h_rad = -h_rad
            # Observed bearing in cartesian (Y up)
            dx = px - cx
            dy = cy - py
            bearing = math.atan2(dy, dx)
            # final_angle = h_rad + rot  ⇒  rot = bearing - h_rad
            offsets.append(bearing - h_rad)

        if not offsets:
            logger.error("No saturated samples available for rotation fit.")
            return None

        # Circular mean of offsets
        rot_offset = float(
            math.atan2(
                sum(math.sin(o) for o in offsets) / len(offsets),
                sum(math.cos(o) for o in offsets) / len(offsets),
            )
        )

        circle_params = [float(cx), float(cy), float(radius), rot_offset]
        self.config.set("circle_params_calib", circle_params)
        logger.info(
            "Auto-calibrated circle from %d samples: %s",
            len(clicks),
            circle_params,
        )
        return circle_params

    @staticmethod
    def _fit_circle(pts: np.ndarray) -> Tuple[float, float, float]:
        """
        Algebraic circle fit (Kåsa method).
        pts: (N, 2) array. Returns (cx, cy, radius).
        """
        x = pts[:, 0]
        y = pts[:, 1]
        A = np.column_stack([2 * x, 2 * y, np.ones_like(x)])
        b = x ** 2 + y ** 2
        try:
            sol, _, _, _ = np.linalg.lstsq(A, b, rcond=None)
            cx, cy, c = sol
            radius = math.sqrt(max(cx * cx + cy * cy + c, 0.0))
            return float(cx), float(cy), float(radius)
        except np.linalg.LinAlgError:
            # Fallback: centroid + mean radius
            cx = float(np.mean(x))
            cy = float(np.mean(y))
            radius = float(np.mean(np.hypot(x - cx, y - cy)))
            return cx, cy, radius

    # ------------------------------------------------------------------
    # Overlay geometry helpers (for visual calibration feedback)
    # ------------------------------------------------------------------
    def wheel_geometry(self) -> dict:
        params = self.config.get("circle_params_calib", [500, 500, 100, 0.0])
        return {
            "cx": float(params[0]),
            "cy": float(params[1]),
            "radius": float(params[2]),
            "rot_offset": float(params[3]),
            "direction": self.config.get(
                "palette_rotation_direction_calib", "ccw"
            ),
        }

    def slider_geometry(self) -> dict:
        params = self.config.get("slider_params_calib", [400, 650, 600, 650])
        x0, y0 = float(params[0]), float(params[1])
        if len(params) >= 4:
            x1, y1 = float(params[2]), float(params[3])
        elif len(params) == 3:
            x1, y1 = float(params[2]), y0
        else:
            x1, y1 = x0 + 200.0, y0
        return {"x0": x0, "y0": y0, "x1": x1, "y1": y1}
