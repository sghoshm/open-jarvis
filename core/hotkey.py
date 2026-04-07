"""
JARVIS — Global Hotkey Hook
Registers Alt+Z as a system-wide hotkey that works in all contexts:
- Desktop, fullscreen games, other apps, UAC prompts
- Uses pynput for cross-application keyboard hooks
"""

import threading
from typing import Callable, Optional
from loguru import logger

try:
    from pynput import keyboard
    PYNPUT_OK = True
except ImportError:
    PYNPUT_OK = False
    logger.warning("pynput not installed. Hotkey support disabled.")


class HotkeyManager:
    """
    Global hotkey manager using pynput.
    
    Registered hotkeys work regardless of which application is focused,
    including fullscreen DirectX games and elevated UAC windows.
    
    Configured via config/settings.yaml under the 'hotkey' key.
    """

    def __init__(self, config: dict):
        self._config = config
        self._listener: Optional[keyboard.GlobalHotKeys] = None
        self._callbacks: dict[str, Callable] = {}
        self._active_keys: set = set()
        self._running = False

        # Hotkey bindings from config
        self.toggle_overlay_key = config.get("toggle_overlay", "<alt>+z")
        self.stop_speaking_key = config.get("stop_speaking", "<alt>+x")
        self.screenshot_key = config.get("screenshot_mode", "<alt>+s")

    def register(self, hotkey: str, callback: Callable) -> None:
        """Register a hotkey with a callback."""
        self._callbacks[hotkey] = callback
        logger.debug(f"Hotkey registered: {hotkey}")

    def start(
        self,
        on_toggle_overlay: Optional[Callable] = None,
        on_stop_speaking: Optional[Callable] = None,
        on_screenshot: Optional[Callable] = None,
    ) -> None:
        """Start listening for global hotkeys."""
        if not PYNPUT_OK:
            logger.error("pynput not installed — hotkeys disabled.")
            return

        hotkeys = {}

        if on_toggle_overlay:
            hotkeys[self.toggle_overlay_key] = on_toggle_overlay
            logger.info(f"Alt+Z overlay: {self.toggle_overlay_key}")

        if on_stop_speaking:
            hotkeys[self.stop_speaking_key] = on_stop_speaking
            logger.info(f"Stop speaking: {self.stop_speaking_key}")

        if on_screenshot:
            hotkeys[self.screenshot_key] = on_screenshot
            logger.info(f"Screenshot mode: {self.screenshot_key}")

        # Add any extra registered callbacks
        hotkeys.update(self._callbacks)

        if not hotkeys:
            logger.warning("No hotkeys configured.")
            return

        self._running = True

        def _run():
            try:
                self._listener = keyboard.GlobalHotKeys(hotkeys)
                self._listener.start()
                self._listener.join()
            except Exception as e:
                logger.error(f"Hotkey listener error: {e}")

        self._thread = threading.Thread(
            target=_run, daemon=True, name="HotkeyListener"
        )
        self._thread.start()
        logger.info("Global hotkey listener started.")

    def stop(self) -> None:
        self._running = False
        if self._listener:
            self._listener.stop()
        logger.info("Hotkey listener stopped.")
