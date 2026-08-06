"""Unit tests for session checkpoint persistence."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from checkpoint_manager import CheckpointManager  # noqa: E402


class TestCheckpointManager(unittest.TestCase):
    def test_save_load_clear(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "session_state.json")
            mgr = CheckpointManager(path)
            self.assertFalse(mgr.has_checkpoint())

            mgr.save(
                current_pixel_index=120,
                current_color_index=3,
                total_pixels=1000,
                image_path="/tmp/img.png",
                draw_region=[1, 2, 3, 4],
            )
            self.assertTrue(mgr.has_checkpoint())
            state = mgr.load()
            self.assertIsNotNone(state)
            self.assertEqual(state["current_pixel_index"], 120)
            self.assertEqual(state["current_color_index"], 3)
            self.assertEqual(state["total_pixels"], 1000)
            self.assertTrue(state["incomplete"])
            self.assertIn("timestamp", state)

            summary = mgr.summary()
            self.assertIn("120/1000", summary)

            mgr.mark_complete()
            self.assertFalse(mgr.has_checkpoint())

            mgr.clear()
            self.assertFalse(os.path.exists(path))

    def test_complete_when_index_equals_total(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "s.json")
            mgr = CheckpointManager(path)
            mgr.save(
                current_pixel_index=50,
                current_color_index=0,
                total_pixels=50,
            )
            # incomplete flag should be False when done
            with open(path, encoding="utf-8") as fh:
                data = json.load(fh)
            self.assertFalse(data["incomplete"])


if __name__ == "__main__":
    unittest.main()
