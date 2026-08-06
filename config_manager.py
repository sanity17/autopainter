import json
import os
import logging

logger = logging.getLogger(__name__)

DEFAULT_CONFIG = {
    "k_clusters": 10,
    "interval": 0.0055,
    "brush_size": 1,
    "quantized_preview": True,
    "enhancer_enabled": False,
    "realesrgan_path": "./realesrgan-ncnn-vulkan.exe",
    "enhancer_custom_scale": 2,
    "quantization_color_space": "sRGB",
    "quantization_method": "very_fast",
    "kmeans_iterations": 100,
    "stray_pixel_removal_enabled": False,
    "bilateral_filter_d": 9,
    "bilateral_filter_sigma_color": 75,
    "bilateral_filter_sigma_space": 75,
    "layer_sort_strategy": "largest_to_smallest",
    "draw_order": "top_to_bottom",
    "dfs_module_choice": "old",
    "neighbor_directionality": "8-Directional",
    "custom_neighbor_order": "12345678",
    "circle_params_calib": [500, 500, 100, 0.0],
    "slider_params_calib": [400, 650, 600, 650],
    "palette_rotation_direction_calib": "ccw",
    "draw_region": [100, 100, 500, 500],
    "language": "English",
    "smart_merge_enabled": False,
    "smart_merge_min_pixels": 5
}

class ConfigManager:
    def __init__(self, filepath="config.json"):
        self.filepath = filepath
        self.config = DEFAULT_CONFIG.copy()
        self.load()

    def load(self):
        if os.path.exists(self.filepath):
            try:
                with open(self.filepath, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    for k, v in data.items():
                        self.config[k] = v
                logger.info(f"Loaded config from {self.filepath}")
            except Exception as e:
                logger.error(f"Error loading config file {self.filepath}: {e}")
                self.save()
        else:
            logger.info(f"Config file {self.filepath} not found. Creating default.")
            self.save()

    def save(self):
        try:
            with open(self.filepath, "w", encoding="utf-8") as f:
                json.dump(self.config, f, indent=2)
            logger.info(f"Saved config to {self.filepath}")
        except Exception as e:
            logger.error(f"Error saving config file {self.filepath}: {e}")

    def get(self, key, default=None):
        return self.config.get(key, DEFAULT_CONFIG.get(key, default))

    def set(self, key, value):
        self.config[key] = value
        self.save()

    def update(self, new_dict):
        for k, v in new_dict.items():
            self.config[k] = v
        self.save()

    def get_all(self):
        return self.config.copy()
