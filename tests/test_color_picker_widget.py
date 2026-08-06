"""Unit tests for HSV wheel rendering and colour conversion helpers."""

from __future__ import annotations

import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from color_picker_widget import (  # noqa: E402
    hsv_to_rgb,
    rgb_to_hex,
    rgb_to_hsv,
    _render_value_bar,
    _render_wheel,
)


class TestColorConversions(unittest.TestCase):
    def test_red_roundtrip(self):
        h, s, v = rgb_to_hsv(255, 0, 0)
        self.assertAlmostEqual(h, 0.0, places=4)
        self.assertAlmostEqual(s, 1.0, places=4)
        r, g, b = hsv_to_rgb(h, s, v)
        self.assertEqual((r, g, b), (255, 0, 0))

    def test_green_hue(self):
        h, s, v = rgb_to_hsv(0, 255, 0)
        self.assertAlmostEqual(h, 120.0, places=4)
        self.assertEqual(hsv_to_rgb(120, 1, 1), (0, 255, 0))

    def test_hex(self):
        self.assertEqual(rgb_to_hex((255, 128, 0)), "#FF8000")
        self.assertEqual(rgb_to_hex((0, 0, 0)), "#000000")


class TestWheelRender(unittest.TestCase):
    def test_wheel_shape_and_centre(self):
        img = _render_wheel(64, value=1.0)
        self.assertEqual(img.size, (64, 64))
        self.assertEqual(img.mode, "RGBA")
        arr = np.array(img)
        # Centre should be opaque white-ish (S=0, V=1)
        cx = cy = 32
        centre = arr[cy, cx]
        self.assertGreater(int(centre[3]), 200)
        # Near-white (low saturation)
        self.assertGreater(int(centre[0]), 240)
        self.assertGreater(int(centre[1]), 240)
        self.assertGreater(int(centre[2]), 240)

    def test_wheel_corner_transparent(self):
        img = _render_wheel(64, value=1.0)
        arr = np.array(img)
        # Corner outside circle
        self.assertLess(int(arr[0, 0, 3]), 30)

    def test_wheel_red_at_plus_x(self):
        # Point near right rim should be reddish (hue ~ 0°)
        size = 101
        img = _render_wheel(size, value=1.0)
        arr = np.array(img)
        cx = size // 2
        # a few pixels left of the right edge, on the equator
        x = size - 4
        y = cx
        r, g, b, a = [int(v) for v in arr[y, x]]
        self.assertGreater(a, 100)
        self.assertGreater(r, g)
        self.assertGreater(r, b)

    def test_value_bar_top_bright(self):
        bar = _render_value_bar(10, 50, h=0, s=1)
        arr = np.array(bar)
        top = arr[0, 5]
        bot = arr[-1, 5]
        # Top = full red, bottom = black
        self.assertGreater(int(top[0]), 200)
        self.assertLess(int(bot[0]), 20)


if __name__ == "__main__":
    unittest.main()
