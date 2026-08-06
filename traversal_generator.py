import logging
import numpy as np

logger = logging.getLogger(__name__)

# Direction mapping (1-8)
DIRECTION_VECTORS = {
    '1': (-1, 0),   # Up
    '2': (-1, 1),   # Up-Right
    '3': (0, 1),    # Right
    '4': (1, 1),    # Down-Right
    '5': (1, 0),    # Down
    '6': (1, -1),   # Down-Left
    '7': (0, -1),   # Left
    '8': (-1, -1)   # Up-Left
}

class TraversalGenerator:
    def __init__(self, config):
        self.config = config

    def generate_action_sequence(self, label_map, rgb_palette, draw_region):
        """
        Generates the full ordered list of drawing actions:
        [{"screen_x": float, "screen_y": float, "color_idx": int, "rgb": (r,g,b)}, ...]
        """
        h, w = label_map.shape
        x0, y0, rw, rh = draw_region

        # Optional Smart Merge post-processing for stray pixels
        if self.config.get("smart_merge_enabled", False):
            min_size = self.config.get("smart_merge_min_pixels", 5)
            label_map = self._smart_merge(label_map, min_size)

        # Sort color clusters
        sorted_color_indices = self._sort_colors(label_map, rgb_palette)

        actions = []
        is_8dir = self.config.get("neighbor_directionality", "8-Directional") == "8-Directional"
        neighbor_order = str(self.config.get("custom_neighbor_order", "12345678"))
        module_choice = self.config.get("dfs_module_choice", "old")

        # Parse neighbor order vectors
        dirs = []
        for char in neighbor_order:
            if char in DIRECTION_VECTORS:
                vec = DIRECTION_VECTORS[char]
                if not is_8dir and (vec[0] != 0 and vec[1] != 0):
                    continue  # Skip diagonal if 4-directional
                dirs.append(vec)

        if not dirs:
            dirs = [(-1, 0), (0, 1), (1, 0), (0, -1)]  # fallback 4-dir

        # Process each color in sorted order
        for c_idx in sorted_color_indices:
            color_rgb = tuple(int(c) for c in rgb_palette[c_idx])
            pixel_coords = self._traverse_color_pixels(label_map, c_idx, dirs, module_choice)

            for (r, c) in pixel_coords:
                screen_x = x0 + (c + 0.5) * (rw / w)
                screen_y = y0 + (r + 0.5) * (rh / h)
                actions.append({
                    "screen_x": screen_x,
                    "screen_y": screen_y,
                    "color_idx": int(c_idx),
                    "rgb": color_rgb,
                    "row": r,
                    "col": c
                })

        logger.info(f"Generated action sequence with {len(actions)} total pixel actions across {len(sorted_color_indices)} colors.")
        return actions

    def _sort_colors(self, label_map, rgb_palette):
        strategy = self.config.get("layer_sort_strategy", "largest_to_smallest")
        unique, counts = np.unique(label_map, return_counts=True)
        counts_dict = dict(zip(unique, counts))
        n_colors = len(rgb_palette)

        color_info = []
        for i in range(n_colors):
            count = counts_dict.get(i, 0)
            if count == 0:
                continue
            r, g, b = rgb_palette[i]
            brightness = 0.299 * r + 0.587 * g + 0.114 * b
            color_info.append({
                "index": i,
                "count": count,
                "brightness": brightness
            })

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

    def _traverse_color_pixels(self, label_map, color_idx, dirs, module_choice):
        """DFS or Nearest-Neighbor traversal of all pixels with label == color_idx."""
        h, w = label_map.shape
        mask = (label_map == color_idx)
        unvisited = set(zip(*np.where(mask)))

        path = []
        if not unvisited:
            return path

        while unvisited:
            # Pick starting pixel (top-leftmost in unvisited)
            curr = min(unvisited, key=lambda p: (p[0], p[1]))
            unvisited.remove(curr)
            path.append(curr)

            if module_choice == "new":
                # Nearest Neighbor / A* style pathing
                while unvisited:
                    # Look for adjacent neighbor in dirs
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
                        # Find closest unvisited pixel by Manhattan distance
                        curr = min(unvisited, key=lambda p: abs(p[0] - curr[0]) + abs(p[1] - curr[1]))
                        unvisited.remove(curr)
                        path.append(curr)
            else:
                # Standard iterative DFS stack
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

    def _smart_merge(self, label_map, min_size):
        import scipy.ndimage as ndimage
        h, w = label_map.shape
        merged = label_map.copy()

        unique_colors = np.unique(label_map)
        for c in unique_colors:
            mask = (label_map == c)
            labeled_array, num_features = ndimage.label(mask)
            for f in range(1, num_features + 1):
                comp = (labeled_array == f)
                size = np.sum(comp)
                if size < min_size:
                    # Find neighbor colors around comp
                    dilated = ndimage.binary_dilation(comp)
                    border = dilated & (~comp)
                    neighbor_labels = label_map[border]
                    if len(neighbor_labels) > 0:
                        most_common = np.bincount(neighbor_labels).argmax()
                        merged[comp] = most_common

        return merged
