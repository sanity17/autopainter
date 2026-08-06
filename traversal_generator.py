"""
traversal_generator.py
----------------------
Intelligent drawing-order generation for Hexedrawer Fable 5.

  * Color sorting by area or luminance
  * DFS traversal with configurable 4/8-neighbor order
  * Nearest-neighbor bridge logic for disconnected islands ("new" module)
  * Smart-merge of tiny regions
  * Dry-run statistics (clicks, colour changes, estimated duration)
"""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

logger = logging.getLogger(__name__)

# Direction mapping (digits 1-8 → (dr, dc) in image row/col space)
DIRECTION_VECTORS: Dict[str, Tuple[int, int]] = {
    "1": (-1, 0),   # Up
    "2": (-1, 1),   # Up-Right
    "3": (0, 1),    # Right
    "4": (1, 1),    # Down-Right
    "5": (1, 0),    # Down
    "6": (1, -1),   # Down-Left
    "7": (0, -1),   # Left
    "8": (-1, -1),  # Up-Left
}


class TraversalGenerator:
    """Build an ordered list of pixel draw actions from a label map."""

    def __init__(self, config: Any) -> None:
        self.config = config

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    def generate_action_sequence(
        self,
        label_map: np.ndarray,
        rgb_palette: np.ndarray,
        draw_region: Sequence[float],
    ) -> List[Dict[str, Any]]:
        """
        Returns a list of action dicts::

            {
              "screen_x": float, "screen_y": float,
              "color_idx": int, "rgb": (r,g,b),
              "row": int, "col": int
            }
        """
        h, w = label_map.shape
        x0, y0, rw, rh = draw_region

        working_map = label_map
        if self.config.get("smart_merge_enabled", False):
            min_size = int(
                self.config.get(
                    "min_region_size",
                    self.config.get("smart_merge_min_pixels", 5),
                )
            )
            working_map = self._smart_merge(working_map, min_size)

        sorted_color_indices = self._sort_colors(working_map, rgb_palette)
        dirs = self._build_direction_list()
        module_choice = self.config.get("dfs_module_choice", "new")

        # Brush scaling: when brush_mode == scale_coords the image was already
        # downscaled; screen coords still span the full draw region.
        brush = max(1, int(self.config.get("brush_size", 1)))
        mode = self.config.get("brush_mode", "click_once")
        cell_w = (rw / w) * (brush if mode == "scale_coords" else 1)
        cell_h = (rh / h) * (brush if mode == "scale_coords" else 1)
        # For scale_coords, centre each super-pixel in its brush-sized cell
        if mode == "scale_coords":
            origin_x, origin_y = x0, y0
            step_x, step_y = float(brush), float(brush)
        else:
            origin_x, origin_y = x0, y0
            step_x, step_y = rw / w, rh / h

        actions: List[Dict[str, Any]] = []
        for c_idx in sorted_color_indices:
            color_rgb = tuple(int(c) for c in rgb_palette[c_idx])
            pixel_coords = self._traverse_color_pixels(
                working_map, int(c_idx), dirs, module_choice
            )
            for r, c in pixel_coords:
                screen_x = origin_x + (c + 0.5) * step_x
                screen_y = origin_y + (r + 0.5) * step_y
                actions.append(
                    {
                        "screen_x": float(screen_x),
                        "screen_y": float(screen_y),
                        "color_idx": int(c_idx),
                        "rgb": color_rgb,
                        "row": int(r),
                        "col": int(c),
                    }
                )

        logger.info(
            "Generated %d pixel actions across %d colours.",
            len(actions),
            len(sorted_color_indices),
        )
        return actions

    def dry_run(
        self,
        actions: List[Dict[str, Any]],
        *,
        interval: Optional[float] = None,
        brush_size: Optional[int] = None,
        color_switch_overhead: float = 0.05,
    ) -> Dict[str, Any]:
        """
        Simulate the drawing sequence in memory and return statistics
        without moving the mouse.
        """
        if interval is None:
            interval = float(self.config.get("interval", 0.0055))
        if brush_size is None:
            brush_size = int(self.config.get("brush_size", 1))
        mode = self.config.get("brush_mode", "click_once")
        low_pri = bool(self.config.get("low_priority_mode", False))
        extra = float(self.config.get("low_priority_extra_delay", 0.002)) if low_pri else 0.0

        n_pixels = len(actions)
        colour_changes = 0
        last_color: Optional[int] = None
        for act in actions:
            if act["color_idx"] != last_color:
                colour_changes += 1
                last_color = act["color_idx"]

        if mode == "square_clicks" and brush_size > 1:
            clicks_per_pixel = brush_size * brush_size
        else:
            clicks_per_pixel = 1

        draw_clicks = n_pixels * clicks_per_pixel
        # two clicks per colour change (wheel + slider)
        color_clicks = colour_changes * 2
        total_clicks = draw_clicks + color_clicks

        per_pixel = interval + extra
        # rough overhead for colour picker trips
        est_seconds = n_pixels * per_pixel + colour_changes * color_switch_overhead
        if mode == "square_clicks" and brush_size > 1:
            est_seconds += n_pixels * (clicks_per_pixel - 1) * (interval * 0.25)

        unique_colors = len({a["color_idx"] for a in actions}) if actions else 0

        stats = {
            "total_pixels": n_pixels,
            "unique_colors": unique_colors,
            "color_changes": colour_changes,
            "draw_clicks": draw_clicks,
            "color_clicks": color_clicks,
            "total_clicks": total_clicks,
            "estimated_seconds": est_seconds,
            "estimated_time_str": self._format_duration(est_seconds),
            "interval": interval,
            "brush_size": brush_size,
            "brush_mode": mode,
        }
        logger.info(
            "Dry run: %d px, %d colours, %d clicks, ~%s",
            n_pixels,
            unique_colors,
            total_clicks,
            stats["estimated_time_str"],
        )
        return stats

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------
    def _build_direction_list(self) -> List[Tuple[int, int]]:
        is_8dir = (
            self.config.get("neighbor_directionality", "8-Directional")
            == "8-Directional"
        )
        neighbor_order = str(self.config.get("custom_neighbor_order", "12345678"))
        dirs: List[Tuple[int, int]] = []
        for char in neighbor_order:
            if char in DIRECTION_VECTORS:
                vec = DIRECTION_VECTORS[char]
                if not is_8dir and (vec[0] != 0 and vec[1] != 0):
                    continue  # skip diagonals in 4-dir mode
                dirs.append(vec)
        if not dirs:
            dirs = [(-1, 0), (0, 1), (1, 0), (0, -1)]
        return dirs

    def _sort_colors(
        self, label_map: np.ndarray, rgb_palette: np.ndarray
    ) -> List[int]:
        strategy = self.config.get("layer_sort_strategy", "largest_to_smallest")
        unique, counts = np.unique(label_map, return_counts=True)
        counts_dict = dict(zip(unique.tolist(), counts.tolist()))
        n_colors = len(rgb_palette)

        color_info = []
        for i in range(n_colors):
            count = int(counts_dict.get(i, 0))
            if count == 0:
                continue
            r, g, b = (int(x) for x in rgb_palette[i])
            brightness = 0.299 * r + 0.587 * g + 0.114 * b
            color_info.append(
                {"index": i, "count": count, "brightness": brightness}
            )

        if strategy == "largest_to_smallest":
            color_info.sort(key=lambda item: item["count"], reverse=True)
        elif strategy == "smallest_to_largest":
            color_info.sort(key=lambda item: item["count"])
        elif strategy == "bright_to_dark":
            color_info.sort(key=lambda item: item["brightness"], reverse=True)
        elif strategy == "dark_to_bright":
            color_info.sort(key=lambda item: item["brightness"])
        else:
            color_info.sort(key=lambda item: item["count"], reverse=True)

        return [item["index"] for item in color_info]

    def _traverse_color_pixels(
        self,
        label_map: np.ndarray,
        color_idx: int,
        dirs: List[Tuple[int, int]],
        module_choice: str,
    ) -> List[Tuple[int, int]]:
        """DFS or nearest-neighbor traversal of all pixels with the given label."""
        mask = label_map == color_idx
        coords = list(zip(*np.where(mask)))
        if not coords:
            return []

        unvisited = set(coords)
        path: List[Tuple[int, int]] = []

        # Starting preference: honour draw_order
        draw_order = self.config.get("draw_order", "top_to_bottom")
        if draw_order == "bottom_to_top":
            start_key = lambda p: (-p[0], p[1])  # noqa: E731
        elif draw_order == "left_to_right":
            start_key = lambda p: (p[1], p[0])  # noqa: E731
        elif draw_order == "right_to_left":
            start_key = lambda p: (-p[1], p[0])  # noqa: E731
        else:  # top_to_bottom
            start_key = lambda p: (p[0], p[1])  # noqa: E731

        while unvisited:
            curr = min(unvisited, key=start_key)
            unvisited.remove(curr)
            path.append(curr)

            if module_choice == "new":
                # Greedy adjacent walk + nearest-neighbor bridge between islands
                while unvisited:
                    found_adj = False
                    for dr, dc in dirs:
                        neighbor = (curr[0] + dr, curr[1] + dc)
                        if neighbor in unvisited:
                            unvisited.remove(neighbor)
                            path.append(neighbor)
                            curr = neighbor
                            found_adj = True
                            break
                    if not found_adj:
                        # Bridge: jump to closest remaining pixel (Manhattan)
                        curr = min(
                            unvisited,
                            key=lambda p, c=curr: abs(p[0] - c[0])
                            + abs(p[1] - c[1]),
                        )
                        unvisited.remove(curr)
                        path.append(curr)
            else:
                # Standard iterative DFS stack (may jump when stack empties)
                stack = [curr]
                while stack:
                    curr = stack.pop()
                    for dr, dc in dirs:
                        neighbor = (curr[0] + dr, curr[1] + dc)
                        if neighbor in unvisited:
                            unvisited.remove(neighbor)
                            path.append(neighbor)
                            stack.append(neighbor)

        return path

    def _smart_merge(self, label_map: np.ndarray, min_size: int) -> np.ndarray:
        try:
            import scipy.ndimage as ndimage
        except ImportError:
            logger.warning("scipy not available – smart merge skipped")
            return label_map

        merged = label_map.copy()
        for c in np.unique(label_map):
            mask = label_map == c
            labeled_array, num_features = ndimage.label(mask)
            for f in range(1, num_features + 1):
                comp = labeled_array == f
                size = int(np.sum(comp))
                if size < min_size:
                    dilated = ndimage.binary_dilation(comp)
                    border = dilated & (~comp)
                    neighbor_labels = label_map[border]
                    if neighbor_labels.size > 0:
                        most_common = int(
                            np.bincount(neighbor_labels.ravel()).argmax()
                        )
                        merged[comp] = most_common
        return merged

    @staticmethod
    def _format_duration(seconds: float) -> str:
        if seconds < 0:
            seconds = 0
        secs = int(round(seconds))
        h, rem = divmod(secs, 3600)
        m, s = divmod(rem, 60)
        if h:
            return f"{h}h {m:02d}m {s:02d}s"
        if m:
            return f"{m}m {s:02d}s"
        return f"{s}s"
