"""
automation_engine.py
--------------------
Robust mouse-automation engine for Hexedrawer Fable 5.

Features
  * pynput high-speed mouse control
  * Dedicated drawing thread (GUI stays responsive)
  * Pause / resume via threading.Event
  * Checkpointing every N pixels
  * Brush modes: click_once | square_clicks | scale_coords
  * Low-priority mode (extra delays)
  * Error handling with auto-pause + callback alert
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

from checkpoint_manager import CheckpointManager

logger = logging.getLogger(__name__)


def _make_mouse_controller() -> Any:
    """
    Lazily construct a pynput mouse controller.

    Import is deferred so unit tests and headless environments can load this
    module without an X11 / Quartz session. The controller is only required
    when the drawing loop actually runs.
    """
    try:
        from pynput.mouse import Controller  # type: ignore

        return Controller()
    except Exception as exc:  # noqa: BLE001
        logger.warning(
            "pynput mouse backend unavailable (%s). "
            "Drawing is disabled until a display session is present.",
            exc,
        )
        return None


class AutomationEngine:
    """Execute a prepared action sequence via simulated mouse input."""

    def __init__(self, config: Any, color_calibrator: Any) -> None:
        self.config = config
        self.calibrator = color_calibrator
        self.mouse: Any = None  # created on first start()
        self.checkpoint_mgr = CheckpointManager()

        self.actions: List[Dict[str, Any]] = []
        self.current_index: int = 0
        self.total_pixels: int = 0
        self.image_path: Optional[str] = None

        self.is_running: bool = False
        self.is_paused: bool = False
        self.stop_requested: bool = False

        self._thread: Optional[threading.Thread] = None
        self._pause_event = threading.Event()
        self._pause_event.set()
        self._start_time: Optional[float] = None
        self._elapsed_offset: float = 0.0  # accumulated while previously running
        self._last_color_idx: Optional[int] = None

        # GUI callbacks
        self.on_progress_update: Optional[Callable[[int, int, float], None]] = None
        self.on_status_change: Optional[Callable[[str], None]] = None
        self.on_log: Optional[Callable[[str], None]] = None
        self.on_error: Optional[Callable[[str], None]] = None
        self.on_finished: Optional[Callable[[], None]] = None

    # ------------------------------------------------------------------
    # Setup
    # ------------------------------------------------------------------
    def set_actions(
        self,
        actions: List[Dict[str, Any]],
        *,
        image_path: Optional[str] = None,
        resume_index: int = 0,
    ) -> None:
        self.actions = actions
        self.total_pixels = len(actions)
        self.current_index = max(0, min(resume_index, self.total_pixels))
        self.image_path = image_path
        self._last_color_idx = None
        self._elapsed_offset = 0.0
        self._start_time = None
        self._emit_progress()

    def resume_from_checkpoint(self) -> Optional[Dict[str, Any]]:
        """
        If an incomplete checkpoint exists, seek to its pixel index.
        Returns the checkpoint dict, or None if nothing to resume.
        """
        if not self.checkpoint_mgr.has_checkpoint():
            return None
        state = self.checkpoint_mgr.load()
        if not state:
            return None
        idx = int(state.get("current_pixel_index", 0))
        if self.actions:
            self.current_index = max(0, min(idx, len(self.actions)))
            self._last_color_idx = state.get("current_color_index")
            self._log(
                f"Resuming from checkpoint at pixel {self.current_index}/"
                f"{self.total_pixels}."
            )
            self._emit_progress()
        return state

    # ------------------------------------------------------------------
    # Transport controls
    # ------------------------------------------------------------------
    def start(self) -> bool:
        if not self.actions:
            self._log("No actions queued. Quantize an image first.")
            return False

        if self.is_running:
            if self.is_paused:
                self.resume()
                return True
            return True

        if self.mouse is None:
            self.mouse = _make_mouse_controller()
        if self.mouse is None:
            self._log(
                "Cannot start drawing: mouse backend unavailable "
                "(install pynput + display server)."
            )
            self._set_status("Error")
            if self.on_error:
                try:
                    self.on_error("Mouse backend unavailable")
                except Exception:  # noqa: BLE001
                    pass
            return False

        self.stop_requested = False
        self.is_running = True
        self.is_paused = False
        self._pause_event.set()
        self._start_time = time.time()

        self._thread = threading.Thread(target=self._drawing_loop, daemon=True)
        self._thread.start()
        self._set_status("Drawing...")
        self._log("Automation started.")
        return True

    def toggle_pause(self) -> bool:
        """Toggle pause. Returns True if now paused, False if running/started."""
        if not self.is_running:
            self.start()
            return False
        if self.is_paused:
            self.resume()
            return False
        self.pause()
        return True

    def pause(self) -> None:
        if self.is_running and not self.is_paused:
            self.is_paused = True
            self._pause_event.clear()
            if self._start_time is not None:
                self._elapsed_offset += time.time() - self._start_time
                self._start_time = None
            # Persist checkpoint on pause
            self._write_checkpoint()
            self._set_status("Paused")
            self._log("Automation paused.")

    def resume(self) -> None:
        if self.is_running and self.is_paused:
            self.is_paused = False
            self._start_time = time.time()
            self._pause_event.set()
            self._set_status("Drawing...")
            self._log("Automation resumed.")

    def stop(self) -> None:
        if self.is_running or self.is_paused:
            self.stop_requested = True
            self._pause_event.set()
            self.is_running = False
            self.is_paused = False
            if self._start_time is not None:
                self._elapsed_offset += time.time() - self._start_time
                self._start_time = None
            self._write_checkpoint()
            self._set_status("Stopped")
            self._log("Automation stopped.")

    def reset(self) -> None:
        self.stop()
        self.current_index = 0
        self._last_color_idx = None
        self._elapsed_offset = 0.0
        self._start_time = None
        self.checkpoint_mgr.clear()
        self._emit_progress()
        self._set_status("Reset")
        self._log("Progress reset; checkpoint cleared.")

    # ------------------------------------------------------------------
    # Timing helpers
    # ------------------------------------------------------------------
    def elapsed_seconds(self) -> float:
        total = self._elapsed_offset
        if self._start_time is not None and not self.is_paused:
            total += time.time() - self._start_time
        return total

    def eta_seconds(self) -> Optional[float]:
        done = self.current_index
        if done <= 0:
            return None
        remaining = self.total_pixels - done
        if remaining <= 0:
            return 0.0
        rate = done / max(self.elapsed_seconds(), 1e-6)
        if rate <= 0:
            return None
        return remaining / rate

    # ------------------------------------------------------------------
    # Drawing loop
    # ------------------------------------------------------------------
    def _drawing_loop(self) -> None:
        interval = float(self.config.get("interval", 0.0055))
        brush_size = max(1, int(self.config.get("brush_size", 1)))
        brush_mode = self.config.get("brush_mode", "click_once")
        ckpt_every = max(10, int(self.config.get("checkpoint_interval", 500)))
        low_pri = bool(self.config.get("low_priority_mode", False))
        extra_delay = (
            float(self.config.get("low_priority_extra_delay", 0.002))
            if low_pri
            else 0.0
        )

        try:
            while self.current_index < len(self.actions) and not self.stop_requested:
                self._pause_event.wait()
                if self.stop_requested:
                    break

                action = self.actions[self.current_index]
                color_idx = action["color_idx"]
                rgb = action["rgb"]
                sx = float(action["screen_x"])
                sy = float(action["screen_y"])

                # 1. Colour picker switch
                if color_idx != self._last_color_idx:
                    try:
                        wheel_pt, slider_pt = self.calibrator.get_color_picker_coords(
                            rgb
                        )
                        self._click_at(wheel_pt[0], wheel_pt[1], settle=0.012)
                        self._click_at(slider_pt[0], slider_pt[1], settle=0.018)
                        self._last_color_idx = color_idx
                    except Exception as exc:  # noqa: BLE001
                        self._handle_runtime_error(
                            f"Colour picker failed for RGB{rgb}: {exc}"
                        )
                        break

                # 2. Draw pixel(s)
                try:
                    if brush_mode == "square_clicks" and brush_size > 1:
                        half = brush_size // 2
                        for dy in range(-half, half + 1):
                            for dx in range(-half, half + 1):
                                self._click_at(sx + dx, sy + dy, settle=0.0)
                    else:
                        # click_once and scale_coords both single-click the
                        # mapped coordinate (scale already baked into coords)
                        self._click_at(sx, sy, settle=0.0)
                except Exception as exc:  # noqa: BLE001
                    self._handle_runtime_error(f"Mouse draw failed at ({sx},{sy}): {exc}")
                    break

                self.current_index += 1

                # Progress + checkpoint
                if (
                    self.current_index % 10 == 0
                    or self.current_index == len(self.actions)
                ):
                    self._emit_progress()

                if self.current_index % ckpt_every == 0:
                    self._write_checkpoint()

                delay = interval + extra_delay
                if delay > 0:
                    time.sleep(delay)

            if not self.stop_requested and self.current_index >= len(self.actions):
                self._log("Drawing completed successfully!")
                self._set_status("Finished")
                self.checkpoint_mgr.mark_complete()
                self._emit_progress()
                if self.on_finished:
                    try:
                        self.on_finished()
                    except Exception:  # noqa: BLE001
                        pass

        except Exception as exc:  # noqa: BLE001
            logger.error("Error in drawing loop: %s", exc, exc_info=True)
            self._log(f"Error in drawing thread: {exc}")
            self._set_status("Error")
            self._write_checkpoint()
            if self.on_error:
                try:
                    self.on_error(str(exc))
                except Exception:  # noqa: BLE001
                    pass
        finally:
            self.is_running = False
            self.is_paused = False
            if self._start_time is not None:
                self._elapsed_offset += time.time() - self._start_time
                self._start_time = None

    # ------------------------------------------------------------------
    # Mouse helpers
    # ------------------------------------------------------------------
    def _click_at(self, x: float, y: float, settle: float = 0.01) -> None:
        if self.mouse is None:
            raise RuntimeError("Mouse controller is not initialised")
        from pynput.mouse import Button  # type: ignore

        self.mouse.position = (int(round(x)), int(round(y)))
        if settle > 0:
            time.sleep(settle)
        self.mouse.click(Button.left, 1)

    # ------------------------------------------------------------------
    # Checkpoint / progress / logging
    # ------------------------------------------------------------------
    def _write_checkpoint(self) -> None:
        region = None
        try:
            region = list(self.config.get("draw_region", []))
        except Exception:  # noqa: BLE001
            region = None
        self.checkpoint_mgr.save(
            current_pixel_index=self.current_index,
            current_color_index=self._last_color_idx,
            total_pixels=self.total_pixels,
            image_path=self.image_path,
            draw_region=region,
        )

    def _emit_progress(self) -> None:
        if self.on_progress_update:
            elapsed = self.elapsed_seconds()
            try:
                self.on_progress_update(self.current_index, self.total_pixels, elapsed)
            except TypeError:
                # Back-compat if callback still has (current, total) signature
                self.on_progress_update(self.current_index, self.total_pixels)  # type: ignore[call-arg]

    def _handle_runtime_error(self, message: str) -> None:
        logger.error(message)
        self._log(message)
        self._write_checkpoint()
        self.is_paused = True
        self._pause_event.clear()
        if self._start_time is not None:
            self._elapsed_offset += time.time() - self._start_time
            self._start_time = None
        self._set_status("Error")
        if self.on_error:
            try:
                self.on_error(message)
            except Exception:  # noqa: BLE001
                pass

    def _set_status(self, status_str: str) -> None:
        if self.on_status_change:
            self.on_status_change(status_str)

    def _log(self, msg: str) -> None:
        logger.info(msg)
        if self.on_log:
            self.on_log(msg)
