"""
VTT — Text injection module
Types transcribed text at the current cursor position using clipboard paste.

Strategy: copy text to clipboard → send Ctrl+V → restore original clipboard.
This works in virtually every Windows app (browsers, editors, chat apps, etc.)
"""

import time
import threading
import pyperclip
from pynput.keyboard import Controller, Key

from core import focus

_keyboard = Controller()

_KEY_DELAY = 0.05
_PASTE_DELAY = 0.08


def inject_text(text: str):
    """Paste text at the cursor without blocking the caller."""
    threading.Thread(target=_do_inject, args=(text,), daemon=True).start()


def _do_inject(text: str):
    """Internal: saves clipboard, pastes text, restores clipboard."""
    try:
        original_clipboard = pyperclip.paste()
    except Exception:
        original_clipboard = ""

    try:
        # If VTT's own window is in front, go back to the app you were typing in
        focus.ensure_target_focus()

        # Put our text on the clipboard
        pyperclip.copy(text)
        time.sleep(_PASTE_DELAY)

        # Send Ctrl+V
        with _keyboard.pressed(Key.ctrl):
            _keyboard.press("v")
            _keyboard.release("v")

        time.sleep(_PASTE_DELAY)
    finally:
        # Restore whatever was on the clipboard before
        try:
            pyperclip.copy(original_clipboard)
        except Exception:
            pass
