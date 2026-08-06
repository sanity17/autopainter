import time
import threading
import logging
from pynput.mouse import Controller, Button

logger = logging.getLogger(__name__)

class AutomationEngine:
    def __init__(self, config, color_calibrator):
        self.config = config
        self.calibrator = color_calibrator
        self.mouse = Controller()

        self.actions = []
        self.current_index = 0
        self.total_pixels = 0

        self.is_running = False
        self.is_paused = False
        self.stop_requested = False

        self._thread = None
        self._pause_event = threading.Event()
        self._pause_event.set()

        # Callbacks for GUI
        self.on_progress_update = None
        self.on_status_change = None
        self.on_log = None

    def set_actions(self, actions):
        self.actions = actions
        self.total_pixels = len(actions)
        self.current_index = 0
        if self.on_progress_update:
            self.on_progress_update(0, self.total_pixels)

    def start(self):
        if not self.actions:
            self._log("No actions queued to draw. Please quantize an image first!")
            return False

        if self.is_running:
            if self.is_paused:
                self.resume()
                return True
            return True

        self.stop_requested = False
        self.is_running = True
        self.is_paused = False
        self._pause_event.set()

        self._thread = threading.Thread(target=self._drawing_loop, daemon=True)
        self._thread.start()
        self._set_status("Drawing...")
        self._log("Automation started.")
        return True

    def toggle_pause(self):
        if not self.is_running:
            return self.start()

        if self.is_paused:
            self.resume()
        else:
            self.pause()
        return self.is_paused

    def pause(self):
        if self.is_running and not self.is_paused:
            self.is_paused = True
            self._pause_event.clear()
            self._set_status("Paused")
            self._log("Automation paused.")

    def resume(self):
        if self.is_running and self.is_paused:
            self.is_paused = False
            self._pause_event.set()
            self._set_status("Drawing...")
            self._log("Automation resumed.")

    def stop(self):
        if self.is_running:
            self.stop_requested = True
            self._pause_event.set()  # Unblock thread if paused
            self.is_running = False
            self.is_paused = False
            self._set_status("Stopped")
            self._log("Automation stopped.")

    def reset(self):
        self.stop()
        self.current_index = 0
        if self.on_progress_update:
            self.on_progress_update(0, self.total_pixels)
        self._set_status("Reset")
        self._log("Progress reset.")

    def _drawing_loop(self):
        last_color_idx = None
        interval = float(self.config.get("interval", 0.0055))
        brush_size = int(self.config.get("brush_size", 1))

        try:
            while self.current_index < len(self.actions) and not self.stop_requested:
                self._pause_event.wait()
                if self.stop_requested:
                    break

                action = self.actions[self.current_index]
                color_idx = action["color_idx"]
                rgb = action["rgb"]
                sx = action["screen_x"]
                sy = action["screen_y"]

                # 1. Color Picker Switch if color changed
                if color_idx != last_color_idx:
                    wheel_pt, slider_pt = self.calibrator.get_color_picker_coords(rgb)

                    # Click Wheel
                    self.mouse.position = (int(wheel_pt[0]), int(wheel_pt[1]))
                    time.sleep(0.01)
                    self.mouse.click(Button.left, 1)
                    time.sleep(0.01)

                    # Click Slider
                    self.mouse.position = (int(slider_pt[0]), int(slider_pt[1]))
                    time.sleep(0.01)
                    self.mouse.click(Button.left, 1)
                    time.sleep(0.02)

                    last_color_idx = color_idx

                # 2. Draw pixel on target canvas
                self.mouse.position = (int(sx), int(sy))

                if brush_size <= 1:
                    self.mouse.click(Button.left, 1)
                else:
                    # Draw small cluster for larger brush size
                    half = brush_size // 2
                    for dx in range(-half, half + 1):
                        for dy in range(-half, half + 1):
                            self.mouse.position = (int(sx + dx), int(sy + dy))
                            self.mouse.click(Button.left, 1)

                self.current_index += 1

                if self.on_progress_update and (self.current_index % 10 == 0 or self.current_index == len(self.actions)):
                    self.on_progress_update(self.current_index, self.total_pixels)

                if interval > 0:
                    time.sleep(interval)

            if not self.stop_requested and self.current_index >= len(self.actions):
                self._log("Drawing completed successfully!")
                self._set_status("Finished")

        except Exception as e:
            logger.error(f"Error in drawing loop: {e}", exc_info=True)
            self._log(f"Error in drawing thread: {e}")
            self._set_status("Error")
        finally:
            self.is_running = False
            self.is_paused = False

    def _set_status(self, status_str):
        if self.on_status_change:
            self.on_status_change(status_str)

    def _log(self, msg):
        logger.info(msg)
        if self.on_log:
            self.on_log(msg)
