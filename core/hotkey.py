"""
VTT — Hotkey handler
Listens for a global hotkey. On each press: toggles recording on/off.

Default hotkey: Ctrl + Shift + Space (Ctrl + Alt + Space opens the Claude desktop app)
Change it in .env: HOTKEY=ctrl+shift+space
"""

import os
import threading
import time
from pynput import keyboard


def _parse_hotkey(hotkey_str: str) -> frozenset:
    """Turn 'ctrl+alt+space' into a frozenset of pynput keys."""
    mapping = {
        "ctrl": keyboard.Key.ctrl,
        "alt": keyboard.Key.alt,
        "shift": keyboard.Key.shift,
        "space": keyboard.Key.space,
        "f1": keyboard.Key.f1,
        "f2": keyboard.Key.f2,
        "f3": keyboard.Key.f3,
        "f4": keyboard.Key.f4,
        "f5": keyboard.Key.f5,
        "f6": keyboard.Key.f6,
        "f7": keyboard.Key.f7,
        "f8": keyboard.Key.f8,
        "f9": keyboard.Key.f9,
        "f10": keyboard.Key.f10,
        "f11": keyboard.Key.f11,
        "f12": keyboard.Key.f12,
    }

    keys = set()
    for part in hotkey_str.lower().split("+"):
        part = part.strip()
        if part in mapping:
            keys.add(mapping[part])
        elif len(part) == 1:
            keys.add(keyboard.KeyCode.from_char(part))
    return frozenset(keys)


class HotkeyListener:
    """
    Listens for a configurable global hotkey and calls a callback on each activation.

    The hotkey fires when ALL required keys are pressed simultaneously.
    A 350ms debounce prevents double-firing.
    """

    DEBOUNCE_SECS = 0.35

    def __init__(self, hotkey_str: str, on_trigger):
        self._target = _parse_hotkey(hotkey_str)
        self._on_trigger = on_trigger
        self._pressed = set()
        self._listener = None
        self._last_trigger = 0.0
        self._lock = threading.Lock()
        # While True (e.g. the user is picking a new hotkey) presses never trigger.
        self.paused = False

    def start(self):
        """Start listening in a background thread."""
        self._listener = keyboard.Listener(
            on_press=self._on_press,
            on_release=self._on_release,
            suppress=False,
        )
        self._listener.daemon = True
        self._listener.start()

    def stop(self):
        """Stop the listener."""
        if self._listener:
            self._listener.stop()

    def _canonical(self, key):
        """Normalize a key to match against our target set."""
        try:
            if key in (keyboard.Key.ctrl_l, keyboard.Key.ctrl_r):
                return keyboard.Key.ctrl
            if key in (keyboard.Key.alt_l, keyboard.Key.alt_r, keyboard.Key.alt_gr):
                return keyboard.Key.alt
            if key in (keyboard.Key.shift_l, keyboard.Key.shift_r):
                return keyboard.Key.shift
            return key
        except Exception:
            return key

    def _on_press(self, key):
        canon = self._canonical(key)
        with self._lock:
            self._pressed.add(canon)
            if not self.paused and self._target and self._target.issubset(self._pressed):
                now = time.monotonic()
                if now - self._last_trigger >= self.DEBOUNCE_SECS:
                    self._last_trigger = now
                    threading.Thread(target=self._on_trigger, daemon=True).start()

    def _on_release(self, key):
        canon = self._canonical(key)
        with self._lock:
            self._pressed.discard(canon)
