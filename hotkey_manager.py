"""
hotkey_manager.py
-----------------
Global hotkey registration (F1–F6) for Hexedrawer Fable 5.

Falls back gracefully when the ``keyboard`` package cannot hook events
(e.g. missing privileges on Linux).
"""

from __future__ import annotations

import logging
from typing import Callable, Dict, Optional

logger = logging.getLogger(__name__)

CallbackMap = Dict[str, Optional[Callable[[], None]]]


class HotkeyManager:
    """Register / unregister global function-key hotkeys."""

    HOTKEYS = ("F1", "F2", "F3", "F4", "F6")

    def __init__(self, callbacks: Optional[CallbackMap] = None) -> None:
        """
        callbacks dictionary example::

            {
              "F1": area_selection_fn,
              "F2": start_pause_fn,
              "F3": stop_exit_fn,
              "F4": reset_fn,
              "F6": quantize_fn,
            }
        """
        self.callbacks: CallbackMap = callbacks or {}
        self.registered = False
        self._backend = None  # "keyboard" | None

    def register_hotkeys(self) -> bool:
        try:
            import keyboard  # type: ignore

            for key in self.HOTKEYS:
                keyboard.add_hotkey(key, lambda k=key: self._trigger(k))
            self.registered = True
            self._backend = "keyboard"
            logger.info(
                "Global hotkeys %s registered successfully.",
                ", ".join(self.HOTKEYS),
            )
            return True
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "Could not register global hotkeys via keyboard module "
                "(may require admin/root privileges): %s",
                exc,
            )
            self.registered = False
            self._backend = None
            return False

    def unregister_hotkeys(self) -> None:
        if not self.registered:
            return
        try:
            if self._backend == "keyboard":
                import keyboard  # type: ignore

                keyboard.unhook_all()
            self.registered = False
            logger.info("Global hotkeys unregistered.")
        except Exception as exc:  # noqa: BLE001
            logger.error("Error unregistering hotkeys: %s", exc)

    def set_callback(self, key: str, fn: Optional[Callable[[], None]]) -> None:
        self.callbacks[key] = fn

    def _trigger(self, key: str) -> None:
        cb = self.callbacks.get(key)
        if not cb:
            return
        try:
            cb()
        except Exception as exc:  # noqa: BLE001
            logger.error("Error executing callback for hotkey %s: %s", key, exc)
