"""
checkpoint_manager.py
---------------------
Crash-recovery session state for Hexedrawer Fable 5.

Persists (pixel index, colour index, timestamp, image path, totals) to
``session_state.json`` every N pixels so an interrupted run can resume.
"""

from __future__ import annotations

import json
import logging
import os
import time
from typing import Any, Dict, Optional

logger = logging.getLogger(__name__)

DEFAULT_STATE_FILE = "session_state.json"


class CheckpointManager:
    """Read / write drawing-session checkpoints."""

    def __init__(self, filepath: str = DEFAULT_STATE_FILE) -> None:
        self.filepath = filepath

    # ------------------------------------------------------------------
    def has_checkpoint(self) -> bool:
        if not os.path.exists(self.filepath):
            return False
        state = self.load()
        if not state:
            return False
        return bool(state.get("incomplete", False))

    def load(self) -> Optional[Dict[str, Any]]:
        if not os.path.exists(self.filepath):
            return None
        try:
            with open(self.filepath, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            if not isinstance(data, dict):
                return None
            return data
        except Exception as exc:  # noqa: BLE001
            logger.error("Failed to load checkpoint %s: %s", self.filepath, exc)
            return None

    def save(
        self,
        *,
        current_pixel_index: int,
        current_color_index: Optional[int],
        total_pixels: int,
        image_path: Optional[str] = None,
        draw_region: Optional[list] = None,
        extra: Optional[Dict[str, Any]] = None,
    ) -> None:
        state: Dict[str, Any] = {
            "incomplete": current_pixel_index < total_pixels,
            "current_pixel_index": int(current_pixel_index),
            "current_color_index": (
                int(current_color_index) if current_color_index is not None else None
            ),
            "total_pixels": int(total_pixels),
            "timestamp": time.time(),
            "timestamp_iso": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "image_path": image_path,
            "draw_region": draw_region,
        }
        if extra:
            state.update(extra)
        try:
            with open(self.filepath, "w", encoding="utf-8") as fh:
                json.dump(state, fh, indent=2)
        except Exception as exc:  # noqa: BLE001
            logger.error("Failed to write checkpoint: %s", exc)

    def mark_complete(self) -> None:
        state = self.load() or {}
        state["incomplete"] = False
        state["current_pixel_index"] = state.get("total_pixels", 0)
        state["timestamp"] = time.time()
        state["timestamp_iso"] = time.strftime("%Y-%m-%dT%H:%M:%S")
        try:
            with open(self.filepath, "w", encoding="utf-8") as fh:
                json.dump(state, fh, indent=2)
        except Exception as exc:  # noqa: BLE001
            logger.error("Failed to mark checkpoint complete: %s", exc)

    def clear(self) -> None:
        try:
            if os.path.exists(self.filepath):
                os.remove(self.filepath)
                logger.info("Cleared checkpoint file %s", self.filepath)
        except Exception as exc:  # noqa: BLE001
            logger.error("Failed to clear checkpoint: %s", exc)

    def summary(self) -> str:
        state = self.load()
        if not state:
            return "No checkpoint."
        idx = state.get("current_pixel_index", 0)
        total = state.get("total_pixels", 0)
        ts = state.get("timestamp_iso", "?")
        img = state.get("image_path") or "(unknown image)"
        pct = (100.0 * idx / total) if total else 0.0
        return (
            f"Checkpoint @ {ts}: {idx}/{total} pixels ({pct:.1f}%) – {img}"
        )
