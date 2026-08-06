import keyboard
import logging

logger = logging.getLogger(__name__)

class HotkeyManager:
    def __init__(self, callbacks=None):
        """
        callbacks dictionary:
        {
          "F1": area_selection_fn,
          "F2": start_pause_fn,
          "F3": stop_exit_fn,
          "F4": reset_fn,
          "F6": quantize_fn
        }
        """
        self.callbacks = callbacks or {}
        self.registered = False

    def register_hotkeys(self):
        try:
            keyboard.add_hotkey("F1", lambda: self._trigger("F1"))
            keyboard.add_hotkey("F2", lambda: self._trigger("F2"))
            keyboard.add_hotkey("F3", lambda: self._trigger("F3"))
            keyboard.add_hotkey("F4", lambda: self._trigger("F4"))
            keyboard.add_hotkey("F6", lambda: self._trigger("F6"))
            self.registered = True
            logger.info("Global hotkeys (F1, F2, F3, F4, F6) registered successfully.")
        except Exception as e:
            logger.warning(f"Could not register global hotkeys via keyboard module (may require admin privileges): {e}")

    def unregister_hotkeys(self):
        if self.registered:
            try:
                keyboard.unhook_all()
                self.registered = False
                logger.info("Global hotkeys unregistered.")
            except Exception as e:
                logger.error(f"Error unregistering hotkeys: {e}")

    def _trigger(self, key):
        if key in self.callbacks and self.callbacks[key]:
            try:
                self.callbacks[key]()
            except Exception as e:
                logger.error(f"Error executing callback for hotkey {key}: {e}")
