import colorsys
import math
import logging

logger = logging.getLogger(__name__)

class ColorCalibrator:
    def __init__(self, config):
        self.config = config

    def rgb_to_hsv(self, r, g, b):
        """Converts RGB (0-255) to HSV (H: 0..360, S: 0..1, V: 0..1)."""
        h, s, v = colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)
        return h * 360.0, s, v

    def get_color_picker_coords(self, rgb_tuple):
        """
        Maps an RGB tuple (r, g, b) to target screen coordinates:
        returns ((wheel_x, wheel_y), (slider_x, slider_y))
        """
        r, g, b = rgb_tuple
        h_deg, s, v = self.rgb_to_hsv(r, g, b)

        # Color Wheel parameters
        circle_params = self.config.get("circle_params_calib", [500, 500, 100, 0.0])
        cx, cy, radius, rot_offset = circle_params[0], circle_params[1], circle_params[2], circle_params[3]
        direction = self.config.get("palette_rotation_direction_calib", "ccw")

        # Compute Hue angle
        h_rad = math.radians(h_deg)
        if direction == "cw":
            h_rad = -h_rad

        final_angle = h_rad + rot_offset
        dist = s * radius

        wheel_x = cx + dist * math.cos(final_angle)
        wheel_y = cy - dist * math.sin(final_angle)  # Screen Y goes downwards

        # Brightness Slider parameters
        slider_params = self.config.get("slider_params_calib", [400, 650, 600, 650])
        x_start, y_start = slider_params[0], slider_params[1]
        if len(slider_params) >= 4:
            x_end, y_end = slider_params[2], slider_params[3]
        elif len(slider_params) == 3:
            x_end, y_end = slider_params[2], y_start
        else:
            x_end, y_end = x_start + 200, y_start

        slider_x = x_start + v * (x_end - x_start)
        slider_y = y_start + v * (y_end - y_start)

        return (wheel_x, wheel_y), (slider_x, slider_y)

    def calibrate_circle(self, center_pt, perimeter_pt):
        """
        Given center (cx, cy) and perimeter point (px, py) corresponding to 0° hue,
        computes and updates circle_params_calib: [cx, cy, radius, rotation_offset].
        """
        cx, cy = center_pt
        px, py = perimeter_pt

        dx = px - cx
        dy = cy - py  # Standard Cartesian Y (inverted screen Y)
        radius = math.hypot(dx, dy)
        rot_offset = math.atan2(dy, dx)

        circle_params = [cx, cy, radius, rot_offset]
        self.config.set("circle_params_calib", circle_params)
        logger.info(f"Calibrated Circle: cx={cx}, cy={cy}, radius={radius:.1f}, rot_offset={rot_offset:.4f} rad")
        return circle_params

    def calibrate_slider(self, start_pt, end_pt):
        """
        Given start (0% brightness) and end (100% brightness) points,
        updates slider_params_calib: [x_start, y_start, x_end, y_end].
        """
        x_start, y_start = start_pt
        x_end, y_end = end_pt

        slider_params = [x_start, y_start, x_end, y_end]
        self.config.set("slider_params_calib", slider_params)
        logger.info(f"Calibrated Slider: start=({x_start},{y_start}), end=({x_end},{y_end})")
        return slider_params
