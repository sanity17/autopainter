"""
Unit tests for colour-wheel / slider mapping math and auto-calibration.
"""

from __future__ import annotations

import math
import os
import sys
import tempfile
import unittest

import numpy as np

# Allow importing project modules from repo root
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from color_calibrator import ColorCalibrator  # noqa: E402
from config_manager import ConfigManager  # noqa: E402


class DummyConfig:
    """Minimal config stand-in with get/set."""

    def __init__(self, data=None):
        self.data = data or {
            "circle_params_calib": [100.0, 200.0, 50.0, 0.0],
            "slider_params_calib": [10.0, 300.0, 110.0, 300.0],
            "palette_rotation_direction_calib": "ccw",
        }

    def get(self, key, default=None):
        return self.data.get(key, default)

    def set(self, key, value):
        self.data[key] = value


class TestColorMapping(unittest.TestCase):
    def setUp(self):
        self.cfg = DummyConfig()
        self.cal = ColorCalibrator(self.cfg)

    def test_rgb_to_hsv_primary_red(self):
        h, s, v = self.cal.rgb_to_hsv(255, 0, 0)
        self.assertAlmostEqual(h, 0.0, places=5)
        self.assertAlmostEqual(s, 1.0, places=5)
        self.assertAlmostEqual(v, 1.0, places=5)

    def test_rgb_to_hsv_primary_green(self):
        h, s, v = self.cal.rgb_to_hsv(0, 255, 0)
        self.assertAlmostEqual(h, 120.0, places=5)
        self.assertAlmostEqual(s, 1.0, places=5)
        self.assertAlmostEqual(v, 1.0, places=5)

    def test_rgb_to_hsv_black_and_white(self):
        h, s, v = self.cal.rgb_to_hsv(0, 0, 0)
        self.assertAlmostEqual(v, 0.0, places=5)
        h, s, v = self.cal.rgb_to_hsv(255, 255, 255)
        self.assertAlmostEqual(s, 0.0, places=5)
        self.assertAlmostEqual(v, 1.0, places=5)

    def test_wheel_coords_pure_red_at_radius(self):
        # With rot_offset=0 and ccw, hue 0° → angle 0 → +X from centre
        (wx, wy), _slider = self.cal.get_color_picker_coords((255, 0, 0))
        self.assertAlmostEqual(wx, 100.0 + 50.0, places=4)  # cx + r
        self.assertAlmostEqual(wy, 200.0, places=4)  # cy

    def test_wheel_coords_grey_at_centre(self):
        # S=0 → distance 0 → centre
        (wx, wy), _ = self.cal.get_color_picker_coords((128, 128, 128))
        self.assertAlmostEqual(wx, 100.0, places=3)
        self.assertAlmostEqual(wy, 200.0, places=3)

    def test_slider_value_endpoints(self):
        # Black V=0 → start; White V=1 → end
        _, (sx0, sy0) = self.cal.get_color_picker_coords((0, 0, 0))
        _, (sx1, sy1) = self.cal.get_color_picker_coords((255, 255, 255))
        self.assertAlmostEqual(sx0, 10.0, places=3)
        self.assertAlmostEqual(sy0, 300.0, places=3)
        self.assertAlmostEqual(sx1, 110.0, places=3)
        self.assertAlmostEqual(sy1, 300.0, places=3)

    def test_cw_direction_flips_angle(self):
        self.cfg.data["palette_rotation_direction_calib"] = "cw"
        # Green hue 120° with cw → angle = -120°
        (wx, wy), _ = self.cal.get_color_picker_coords((0, 255, 0))
        angle = -math.radians(120)
        exp_x = 100.0 + 50.0 * math.cos(angle)
        exp_y = 200.0 - 50.0 * math.sin(angle)
        self.assertAlmostEqual(wx, exp_x, places=4)
        self.assertAlmostEqual(wy, exp_y, places=4)

    def test_calibrate_circle_sets_params(self):
        params = self.cal.calibrate_circle((50, 50), (80, 50))
        # perimeter is 30 px to the right → radius 30, rot ~ 0
        self.assertEqual(params[0], 50)
        self.assertEqual(params[1], 50)
        self.assertAlmostEqual(params[2], 30.0, places=5)
        self.assertAlmostEqual(params[3], 0.0, places=5)
        self.assertEqual(self.cfg.data["circle_params_calib"], params)

    def test_calibrate_slider_sets_params(self):
        params = self.cal.calibrate_slider((1, 2), (3, 4))
        self.assertEqual(params, [1.0, 2.0, 3.0, 4.0])

    def test_auto_calibrate_from_equilateral_rgb(self):
        # Synthetic wheel: centre (200,200), radius 100, rot=0, ccw
        cx, cy, r = 200.0, 200.0, 100.0
        # R at 0°, G at 120°, B at 240° (cartesian Y up → screen Y inverted)
        samples = []
        for rgb, deg in [((255, 0, 0), 0), ((0, 255, 0), 120), ((0, 0, 255), 240)]:
            rad = math.radians(deg)
            px = cx + r * math.cos(rad)
            py = cy - r * math.sin(rad)
            samples.append((rgb, (px, py)))

        params = self.cal.auto_calibrate_from_rgb_clicks(samples)
        self.assertIsNotNone(params)
        self.assertAlmostEqual(params[0], cx, places=1)
        self.assertAlmostEqual(params[1], cy, places=1)
        self.assertAlmostEqual(params[2], r, places=1)
        # rotation offset near 0
        self.assertAlmostEqual(params[3], 0.0, delta=0.15)

    def test_fit_circle_simple(self):
        # Unit circle points
        angles = np.linspace(0, 2 * math.pi, 12, endpoint=False)
        pts = np.column_stack([3 + np.cos(angles), 4 + np.sin(angles)])
        cx, cy, radius = ColorCalibrator._fit_circle(pts)
        self.assertAlmostEqual(cx, 3.0, places=5)
        self.assertAlmostEqual(cy, 4.0, places=5)
        self.assertAlmostEqual(radius, 1.0, places=5)


class TestConfigManager(unittest.TestCase):
    def test_defaults_and_validation(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "cfg.json")
            mgr = ConfigManager(path)
            self.assertEqual(mgr.get("k_clusters"), 10)
            self.assertIn("calibration_presets", mgr.get_all())
            self.assertIn("color_tolerance", mgr.get_all())
            self.assertIn("checkpoint_interval", mgr.get_all())
            self.assertIn("theme", mgr.get_all())

            mgr.set("k_clusters", 9999)
            warnings = mgr.validate()
            self.assertTrue(any("k_clusters" in w for w in warnings))

            mgr.clamp_to_bounds()
            self.assertEqual(mgr.get("k_clusters"), 256)

    def test_preset_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "cfg.json")
            mgr = ConfigManager(path)
            mgr.set("circle_params_calib", [1, 2, 3, 0.5])
            mgr.save_preset("TestProfile")
            self.assertIn("TestProfile", mgr.list_preset_names())

            mgr.set("circle_params_calib", [0, 0, 1, 0])
            self.assertTrue(mgr.load_preset("TestProfile"))
            self.assertEqual(mgr.get("circle_params_calib"), [1, 2, 3, 0.5])
            self.assertTrue(mgr.delete_preset("TestProfile"))
            self.assertNotIn("TestProfile", mgr.list_preset_names())


if __name__ == "__main__":
    unittest.main()
