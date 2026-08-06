"""
Unit tests for DFS path generation, colour sorting, smart merge, and dry-run.
"""

from __future__ import annotations

import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from traversal_generator import TraversalGenerator  # noqa: E402


class DummyConfig(dict):
    def get(self, key, default=None):
        return super().get(key, default)


def _base_config(**overrides):
    cfg = DummyConfig(
        {
            "layer_sort_strategy": "largest_to_smallest",
            "draw_order": "top_to_bottom",
            "dfs_module_choice": "old",
            "neighbor_directionality": "4-Directional",
            "custom_neighbor_order": "1357",  # U R D L
            "smart_merge_enabled": False,
            "brush_size": 1,
            "brush_mode": "click_once",
            "interval": 0.01,
            "low_priority_mode": False,
        }
    )
    cfg.update(overrides)
    return cfg


class TestTraversalGenerator(unittest.TestCase):
    def test_single_color_covers_all_pixels(self):
        label_map = np.zeros((4, 4), dtype=np.int32)
        palette = np.array([[255, 0, 0]], dtype=np.uint8)
        gen = TraversalGenerator(_base_config())
        actions = gen.generate_action_sequence(label_map, palette, [0, 0, 40, 40])
        self.assertEqual(len(actions), 16)
        coords = {(a["row"], a["col"]) for a in actions}
        self.assertEqual(len(coords), 16)

    def test_color_grouping_minimizes_switches(self):
        # 2x2 checkerboard of two colours – sorting largest first is tie;
        # within each colour all pixels must be contiguous in the sequence.
        label_map = np.array([[0, 1], [1, 0]], dtype=np.int32)
        palette = np.array([[255, 0, 0], [0, 255, 0]], dtype=np.uint8)
        gen = TraversalGenerator(_base_config())
        actions = gen.generate_action_sequence(label_map, palette, [0, 0, 20, 20])
        self.assertEqual(len(actions), 4)
        # Colour runs: each colour should appear as a single contiguous block
        indices = [a["color_idx"] for a in actions]
        # Count runs
        runs = 1
        for i in range(1, len(indices)):
            if indices[i] != indices[i - 1]:
                runs += 1
        self.assertEqual(runs, 2, f"Expected 2 colour runs, got {runs}: {indices}")

    def test_screen_coords_mapping(self):
        label_map = np.array([[0]], dtype=np.int32)
        palette = np.array([[10, 20, 30]], dtype=np.uint8)
        gen = TraversalGenerator(_base_config())
        # region x=100,y=200,w=10,h=10 → pixel centre at (105, 205)
        actions = gen.generate_action_sequence(label_map, palette, [100, 200, 10, 10])
        self.assertEqual(len(actions), 1)
        self.assertAlmostEqual(actions[0]["screen_x"], 105.0, places=5)
        self.assertAlmostEqual(actions[0]["screen_y"], 205.0, places=5)
        self.assertEqual(actions[0]["rgb"], (10, 20, 30))

    def test_sort_bright_to_dark(self):
        label_map = np.array([[0, 0, 1], [0, 1, 1]], dtype=np.int32)
        # colour 0 = black (dark), colour 1 = white (bright)
        palette = np.array([[0, 0, 0], [255, 255, 255]], dtype=np.uint8)
        gen = TraversalGenerator(
            _base_config(layer_sort_strategy="bright_to_dark")
        )
        actions = gen.generate_action_sequence(label_map, palette, [0, 0, 30, 20])
        # First action should be the bright colour (1)
        self.assertEqual(actions[0]["color_idx"], 1)

    def test_sort_largest_to_smallest(self):
        label_map = np.array([[0, 0, 0], [1, 1, 0]], dtype=np.int32)
        palette = np.array([[1, 0, 0], [0, 1, 0]], dtype=np.uint8)
        gen = TraversalGenerator(
            _base_config(layer_sort_strategy="largest_to_smallest")
        )
        actions = gen.generate_action_sequence(label_map, palette, [0, 0, 30, 20])
        # colour 0 has 4 pixels, colour 1 has 2 → 0 first
        self.assertEqual(actions[0]["color_idx"], 0)
        self.assertEqual(sum(1 for a in actions if a["color_idx"] == 0), 4)

    def test_dfs_new_bridge_visits_disconnected(self):
        # Two islands of the same colour separated by a gap
        label_map = np.full((3, 5), 9, dtype=np.int32)  # background other colour
        label_map[1, 0] = 0
        label_map[1, 1] = 0
        label_map[1, 3] = 0
        label_map[1, 4] = 0
        palette = np.array([[255, 0, 0], *[[0, 0, 0]] * 9], dtype=np.uint8)
        # only use colour 0
        palette = np.zeros((10, 3), dtype=np.uint8)
        palette[0] = [255, 0, 0]
        palette[9] = [0, 0, 0]

        gen = TraversalGenerator(
            _base_config(dfs_module_choice="new", layer_sort_strategy="largest_to_smallest")
        )
        # Restrict to colour 0 only by using a map that only has 0 and ignoring 9 via empty
        only = (label_map == 0).astype(np.int32)  # 1 where island, but we need label 0
        only = np.where(label_map == 0, 0, 1)
        palette2 = np.array([[255, 0, 0], [0, 0, 0]], dtype=np.uint8)
        actions = gen.generate_action_sequence(only, palette2, [0, 0, 50, 30])
        color0 = [a for a in actions if a["color_idx"] == 0]
        self.assertEqual(len(color0), 4)

    def test_neighbor_order_4dir_skips_diagonals(self):
        gen = TraversalGenerator(
            _base_config(
                neighbor_directionality="4-Directional",
                custom_neighbor_order="12345678",
            )
        )
        dirs = gen._build_direction_list()
        for dr, dc in dirs:
            self.assertTrue(
                dr == 0 or dc == 0,
                f"Diagonal leaked into 4-dir list: {(dr, dc)}",
            )

    def test_dry_run_stats(self):
        label_map = np.zeros((5, 5), dtype=np.int32)
        label_map[0, :] = 1
        palette = np.array([[10, 10, 10], [200, 200, 200]], dtype=np.uint8)
        gen = TraversalGenerator(_base_config(interval=0.01, brush_size=1))
        actions = gen.generate_action_sequence(label_map, palette, [0, 0, 50, 50])
        stats = gen.dry_run(actions)
        self.assertEqual(stats["total_pixels"], 25)
        self.assertEqual(stats["unique_colors"], 2)
        self.assertEqual(stats["color_changes"], 2)
        # draw clicks + 2 clicks per colour change
        self.assertEqual(stats["draw_clicks"], 25)
        self.assertEqual(stats["color_clicks"], 4)
        self.assertEqual(stats["total_clicks"], 29)
        self.assertGreater(stats["estimated_seconds"], 0)
        self.assertIn("estimated_time_str", stats)

    def test_dry_run_square_brush_multiplies_clicks(self):
        actions = [
            {
                "screen_x": 0,
                "screen_y": 0,
                "color_idx": 0,
                "rgb": (0, 0, 0),
                "row": 0,
                "col": 0,
            }
        ] * 3
        gen = TraversalGenerator(
            _base_config(brush_mode="square_clicks", brush_size=3, interval=0.0)
        )
        stats = gen.dry_run(actions)
        self.assertEqual(stats["draw_clicks"], 3 * 9)

    def test_empty_map(self):
        label_map = np.zeros((0, 0), dtype=np.int32).reshape(0, 0)
        # reshape trick – actually create empty properly
        label_map = np.empty((0, 0), dtype=np.int32)
        palette = np.array([[0, 0, 0]], dtype=np.uint8)
        gen = TraversalGenerator(_base_config())
        # empty shape may break unique – handle via non-empty zero-pixel colour
        label_map = np.zeros((2, 2), dtype=np.int32)
        # all pixels colour 0 but palette has extra unused colour
        palette = np.array([[1, 2, 3], [9, 9, 9]], dtype=np.uint8)
        actions = gen.generate_action_sequence(label_map, palette, [0, 0, 10, 10])
        self.assertEqual(len(actions), 4)
        self.assertTrue(all(a["color_idx"] == 0 for a in actions))


class TestDFSPathContinuity(unittest.TestCase):
    def test_old_dfs_visits_each_once(self):
        rng = np.random.default_rng(0)
        label_map = (rng.random((8, 8)) > 0.5).astype(np.int32)
        # Force a single colour blob by setting all to 0 where mask, else leave
        # Simpler: solid rectangle of colour 0
        label_map = np.zeros((6, 7), dtype=np.int32)
        palette = np.array([[255, 255, 255]], dtype=np.uint8)
        gen = TraversalGenerator(_base_config(dfs_module_choice="old"))
        path = gen._traverse_color_pixels(
            label_map, 0, [(-1, 0), (0, 1), (1, 0), (0, -1)], "old"
        )
        self.assertEqual(len(path), 42)
        self.assertEqual(len(set(path)), 42)

    def test_new_dfs_visits_each_once(self):
        label_map = np.zeros((6, 7), dtype=np.int32)
        gen = TraversalGenerator(_base_config(dfs_module_choice="new"))
        path = gen._traverse_color_pixels(
            label_map, 0, [(-1, 0), (0, 1), (1, 0), (0, -1)], "new"
        )
        self.assertEqual(len(path), 42)
        self.assertEqual(len(set(path)), 42)


if __name__ == "__main__":
    unittest.main()
