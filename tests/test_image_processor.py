"""
Unit tests for smart crop, colour-tolerance merge, and quantization smoke tests.
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from image_processor import (  # noqa: E402
    ImageProcessor,
    oklab_to_rgb,
    rgb_to_oklab,
    smart_crop,
)


class DummyConfig(dict):
    def get(self, key, default=None):
        return super().get(key, default)


def _cfg(**kw):
    base = {
        "k_clusters": 4,
        "quantization_method": "very_fast",
        "kmeans_iterations": 20,
        "quantization_color_space": "sRGB",
        "stray_pixel_removal_enabled": False,
        "enhancer_enabled": False,
        "smart_crop_enabled": False,
        "smart_merge_enabled": False,
        "color_tolerance": 0.0,
        "brush_size": 1,
        "brush_mode": "click_once",
    }
    base.update(kw)
    return DummyConfig(base)


class TestOklabRoundtrip(unittest.TestCase):
    def test_roundtrip_primaries(self):
        rgb = np.array(
            [[[255, 0, 0], [0, 255, 0], [0, 0, 255], [255, 255, 255], [0, 0, 0]]],
            dtype=np.uint8,
        )
        ok = rgb_to_oklab(rgb / 255.0)
        back = oklab_to_rgb(ok)
        # Allow small quantization error
        self.assertTrue(np.allclose(rgb.astype(np.float32), back.astype(np.float32), atol=3))


class TestSmartCrop(unittest.TestCase):
    def test_strips_uniform_border(self):
        arr = np.full((40, 40, 3), 255, dtype=np.uint8)  # white border
        arr[10:30, 10:30] = [200, 50, 50]  # red content
        img = Image.fromarray(arr, mode="RGB")
        cropped = smart_crop(img, tol=8)
        self.assertLess(cropped.size[0], 40)
        self.assertLess(cropped.size[1], 40)
        # Content should survive
        self.assertGreaterEqual(cropped.size[0], 18)
        self.assertGreaterEqual(cropped.size[1], 18)

    def test_alpha_padding(self):
        arr = np.zeros((30, 30, 4), dtype=np.uint8)
        arr[5:25, 5:25] = [10, 20, 30, 255]
        img = Image.fromarray(arr, mode="RGBA")
        cropped = smart_crop(img)
        self.assertEqual(cropped.mode, "RGB")
        self.assertLessEqual(cropped.size[0], 22)
        self.assertLessEqual(cropped.size[1], 22)


class TestQuantization(unittest.TestCase):
    def _make_image(self, path, size=(32, 32)):
        arr = np.zeros((size[1], size[0], 3), dtype=np.uint8)
        arr[: size[1] // 2, : size[0] // 2] = [255, 0, 0]
        arr[: size[1] // 2, size[0] // 2 :] = [0, 255, 0]
        arr[size[1] // 2 :, : size[0] // 2] = [0, 0, 255]
        arr[size[1] // 2 :, size[0] // 2 :] = [255, 255, 0]
        Image.fromarray(arr, mode="RGB").save(path)

    def test_process_smoke_srgb(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "t.png")
            self._make_image(path)
            proc = ImageProcessor(_cfg(k_clusters=4))
            qimg, labels, palette = proc.process_image(path, draw_region=[0, 0, 32, 32])
            self.assertEqual(qimg.size, (32, 32))
            self.assertEqual(labels.shape, (32, 32))
            self.assertEqual(palette.shape[1], 3)
            self.assertLessEqual(palette.shape[0], 4)

    def test_process_oklab_and_cielab(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "t.png")
            self._make_image(path)
            for cs in ("Oklab", "CIELAB"):
                proc = ImageProcessor(
                    _cfg(k_clusters=4, quantization_color_space=cs, quantization_method="classic")
                )
                qimg, labels, palette = proc.process_image(
                    path, draw_region=[0, 0, 24, 24]
                )
                self.assertEqual(labels.shape, (24, 24))
                self.assertGreaterEqual(len(palette), 1)

    def test_color_tolerance_reduces_clusters(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "t.png")
            # Many near-red shades
            arr = np.zeros((20, 20, 3), dtype=np.uint8)
            for i in range(20):
                arr[i, :] = [200 + i % 10, 10, 10]
            Image.fromarray(arr, mode="RGB").save(path)

            proc_hi = ImageProcessor(
                _cfg(k_clusters=8, color_tolerance=0.0, quantization_method="kmeans++")
            )
            _, _, pal0 = proc_hi.process_image(path, draw_region=[0, 0, 20, 20])

            proc_tol = ImageProcessor(
                _cfg(k_clusters=8, color_tolerance=80.0, quantization_method="kmeans++")
            )
            _, _, pal1 = proc_tol.process_image(path, draw_region=[0, 0, 20, 20])
            self.assertLessEqual(len(pal1), len(pal0))


if __name__ == "__main__":
    unittest.main()
