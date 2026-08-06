"""
config_manager.py
-----------------
Configuration load/save, defaults, validation (linter), and calibration
preset management for Hexedrawer Fable 5.
"""

from __future__ import annotations

import copy
import json
import logging
import os
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Default configuration – legacy keys + Fable 5 extensions
# ---------------------------------------------------------------------------
DEFAULT_CONFIG: Dict[str, Any] = {
    # --- Core drawing ---
    "k_clusters": 10,
    "interval": 0.0055,
    "brush_size": 1,
    "brush_mode": "click_once",  # "click_once" | "square_clicks" | "scale_coords"
    "quantized_preview": True,

    # --- Enhancement ---
    "enhancer_enabled": False,
    "realesrgan_path": "./realesrgan-ncnn-vulkan",
    "enhancer_custom_scale": 2,

    # --- Quantization ---
    "quantization_color_space": "sRGB",
    "quantization_method": "very_fast",
    "kmeans_iterations": 100,
    "color_tolerance": 0.0,  # 0..100 – merge clusters within ΔE / RGB distance

    # --- Pre-processing ---
    "stray_pixel_removal_enabled": False,
    "bilateral_filter_d": 9,
    "bilateral_filter_sigma_color": 75.0,
    "bilateral_filter_sigma_space": 75.0,
    "smart_crop_enabled": True,
    "smart_merge_enabled": False,
    "smart_merge_min_pixels": 5,
    "min_region_size": 5,

    # --- Traversal / pathing ---
    "layer_sort_strategy": "largest_to_smallest",
    "draw_order": "top_to_bottom",
    "dfs_module_choice": "new",
    "neighbor_directionality": "8-Directional",
    "custom_neighbor_order": "12345678",

    # --- Calibration ---
    "circle_params_calib": [500, 500, 100, 0.0],
    "slider_params_calib": [400, 650, 600, 650],
    "palette_rotation_direction_calib": "ccw",
    "calibration_presets": [],

    # --- Draw region (x, y, w, h) ---
    "draw_region": [100, 100, 500, 500],

    # --- Reliability ---
    "checkpoint_interval": 500,  # pixels between session_state saves
    "low_priority_mode": False,
    "low_priority_extra_delay": 0.002,

    # --- UI ---
    "theme": "Dark",
    "language": "English",
}

# Bounds used by the config linter: key -> (min, max) or allowed set
_BOUNDS_NUMERIC: Dict[str, Tuple[float, float]] = {
    "k_clusters": (2, 256),
    "interval": (0.0, 1.0),
    "brush_size": (1, 64),
    "enhancer_custom_scale": (1, 8),
    "kmeans_iterations": (1, 1000),
    "color_tolerance": (0.0, 100.0),
    "bilateral_filter_d": (1, 31),
    "bilateral_filter_sigma_color": (0.0, 500.0),
    "bilateral_filter_sigma_space": (0.0, 500.0),
    "smart_merge_min_pixels": (1, 10000),
    "min_region_size": (1, 10000),
    "checkpoint_interval": (10, 1_000_000),
    "low_priority_extra_delay": (0.0, 1.0),
}

_ALLOWED_ENUMS: Dict[str, set] = {
    "quantization_color_space": {"sRGB", "Oklab", "CIELAB"},
    "quantization_method": {"very_fast", "kmeans++", "classic"},
    "layer_sort_strategy": {
        "largest_to_smallest",
        "smallest_to_largest",
        "bright_to_dark",
        "dark_to_bright",
    },
    "dfs_module_choice": {"old", "new"},
    "neighbor_directionality": {"4-Directional", "8-Directional"},
    "palette_rotation_direction_calib": {"cw", "ccw"},
    "theme": {"Dark", "Light", "System"},
    "brush_mode": {"click_once", "square_clicks", "scale_coords"},
}


class ConfigManager:
    """Load, save, validate, and expose application configuration."""

    def __init__(self, filepath: str = "config.json") -> None:
        self.filepath = filepath
        self.config: Dict[str, Any] = copy.deepcopy(DEFAULT_CONFIG)
        self.lint_warnings: List[str] = []
        self.load()

    # ------------------------------------------------------------------
    # I/O
    # ------------------------------------------------------------------
    def load(self) -> List[str]:
        """Load config from disk. Returns list of linter warnings."""
        self.lint_warnings = []
        if os.path.exists(self.filepath):
            try:
                with open(self.filepath, "r", encoding="utf-8") as fh:
                    data = json.load(fh)
                if not isinstance(data, dict):
                    raise ValueError("Config root must be a JSON object")
                # Merge onto defaults so new keys always exist
                merged = copy.deepcopy(DEFAULT_CONFIG)
                for key, value in data.items():
                    merged[key] = value
                self.config = merged
                self.lint_warnings = self.validate()
                logger.info("Loaded config from %s", self.filepath)
                if self.lint_warnings:
                    for warn in self.lint_warnings:
                        logger.warning("Config linter: %s", warn)
            except Exception as exc:  # noqa: BLE001
                logger.error("Error loading config %s: %s", self.filepath, exc)
                self.config = copy.deepcopy(DEFAULT_CONFIG)
                self.save()
                self.lint_warnings = [f"Config load failed ({exc}); defaults restored."]
        else:
            logger.info("Config file %s not found – writing defaults.", self.filepath)
            self.save()
        return list(self.lint_warnings)

    def save(self) -> None:
        try:
            with open(self.filepath, "w", encoding="utf-8") as fh:
                json.dump(self.config, fh, indent=2)
            logger.info("Saved config to %s", self.filepath)
        except Exception as exc:  # noqa: BLE001
            logger.error("Error saving config %s: %s", self.filepath, exc)

    # ------------------------------------------------------------------
    # Accessors
    # ------------------------------------------------------------------
    def get(self, key: str, default: Any = None) -> Any:
        if key in self.config:
            return self.config[key]
        return DEFAULT_CONFIG.get(key, default)

    def set(self, key: str, value: Any) -> None:
        self.config[key] = value
        self.save()

    def update(self, new_dict: Dict[str, Any]) -> None:
        for key, value in new_dict.items():
            self.config[key] = value
        self.save()

    def get_all(self) -> Dict[str, Any]:
        return copy.deepcopy(self.config)

    # ------------------------------------------------------------------
    # Validation / linter
    # ------------------------------------------------------------------
    def validate(self) -> List[str]:
        """Return human-readable warnings for out-of-bounds or invalid values."""
        warnings: List[str] = []

        for key, (lo, hi) in _BOUNDS_NUMERIC.items():
            if key not in self.config:
                continue
            try:
                val = float(self.config[key])
            except (TypeError, ValueError):
                warnings.append(f"'{key}' is not numeric (got {self.config[key]!r})")
                continue
            if val < lo or val > hi:
                warnings.append(
                    f"'{key}'={val} is out of bounds [{lo}, {hi}]"
                )

        for key, allowed in _ALLOWED_ENUMS.items():
            if key not in self.config:
                continue
            val = self.config[key]
            if val not in allowed:
                warnings.append(
                    f"'{key}'={val!r} not in allowed set {sorted(allowed)}"
                )

        # Structural checks
        circle = self.config.get("circle_params_calib")
        if not (isinstance(circle, (list, tuple)) and len(circle) >= 4):
            warnings.append(
                "'circle_params_calib' must be a list of 4 numbers "
                "[cx, cy, radius, rotation_offset]"
            )

        slider = self.config.get("slider_params_calib")
        if not (isinstance(slider, (list, tuple)) and len(slider) >= 3):
            warnings.append(
                "'slider_params_calib' must be a list of at least 3 numbers"
            )

        region = self.config.get("draw_region")
        if not (isinstance(region, (list, tuple)) and len(region) == 4):
            warnings.append("'draw_region' must be [x, y, w, h]")
        elif any(not isinstance(v, (int, float)) for v in region):
            warnings.append("'draw_region' values must be numeric")

        order = str(self.config.get("custom_neighbor_order", ""))
        if order and not all(ch in "12345678" for ch in order):
            warnings.append(
                f"'custom_neighbor_order'={order!r} may only contain digits 1-8"
            )

        presets = self.config.get("calibration_presets", [])
        if not isinstance(presets, list):
            warnings.append("'calibration_presets' must be a list")

        return warnings

    def clamp_to_bounds(self) -> None:
        """Force numeric values into their declared bounds (in-place)."""
        for key, (lo, hi) in _BOUNDS_NUMERIC.items():
            if key not in self.config:
                continue
            try:
                val = float(self.config[key])
                clamped = max(lo, min(hi, val))
                # Preserve int-ness for integer keys
                if isinstance(DEFAULT_CONFIG.get(key), int):
                    self.config[key] = int(round(clamped))
                else:
                    self.config[key] = clamped
            except (TypeError, ValueError):
                self.config[key] = DEFAULT_CONFIG[key]

    # ------------------------------------------------------------------
    # Calibration presets
    # ------------------------------------------------------------------
    def list_preset_names(self) -> List[str]:
        presets = self.config.get("calibration_presets") or []
        return [p.get("name", f"Preset {i}") for i, p in enumerate(presets)]

    def save_preset(self, name: str) -> None:
        """Snapshot current calibration-related keys under *name*."""
        snapshot = {
            "name": name,
            "circle_params_calib": list(self.get("circle_params_calib")),
            "slider_params_calib": list(self.get("slider_params_calib")),
            "palette_rotation_direction_calib": self.get(
                "palette_rotation_direction_calib"
            ),
            "interval": self.get("interval"),
            "brush_size": self.get("brush_size"),
            "brush_mode": self.get("brush_mode"),
            "draw_region": list(self.get("draw_region")),
        }
        presets: List[Dict[str, Any]] = list(
            self.config.get("calibration_presets") or []
        )
        # Replace existing preset with same name
        presets = [p for p in presets if p.get("name") != name]
        presets.append(snapshot)
        self.config["calibration_presets"] = presets
        self.save()
        logger.info("Saved calibration preset '%s'", name)

    def load_preset(self, name: str) -> bool:
        """Apply a named preset. Returns True on success."""
        presets = self.config.get("calibration_presets") or []
        for preset in presets:
            if preset.get("name") == name:
                for key in (
                    "circle_params_calib",
                    "slider_params_calib",
                    "palette_rotation_direction_calib",
                    "interval",
                    "brush_size",
                    "brush_mode",
                    "draw_region",
                ):
                    if key in preset:
                        self.config[key] = copy.deepcopy(preset[key])
                self.save()
                logger.info("Loaded calibration preset '%s'", name)
                return True
        logger.warning("Calibration preset '%s' not found", name)
        return False

    def delete_preset(self, name: str) -> bool:
        presets = list(self.config.get("calibration_presets") or [])
        new_presets = [p for p in presets if p.get("name") != name]
        if len(new_presets) == len(presets):
            return False
        self.config["calibration_presets"] = new_presets
        self.save()
        return True
