"""
VTT — Live typer
Types the speech transcript into whatever input field has the cursor, word for
word while you are still talking.

The recognizer keeps revising its latest guess, so this keeps track of what it
has typed so far and, on each update, backspaces only the part that changed and
types the new tail. To keep corrections rare, the last (still-forming) word is
held back until the next word arrives or you stop.
"""

import ctypes
import os
import threading
import time
from ctypes import wintypes

from pynput.keyboard import Controller, Key

from core import focus

_KEYEVENTF_KEYUP = 0x0002
_KEYEVENTF_UNICODE = 0x0004
_INPUT_KEYBOARD = 1


class _KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_void_p),
    ]


class _INPUT(ctypes.Structure):
    # Padded to the size of the real INPUT union (MOUSEINPUT is the largest member)
    _fields_ = [("type", wintypes.DWORD), ("ki", _KEYBDINPUT), ("_pad", ctypes.c_ubyte * 8)]


def _send_unicode(ch: str) -> bool:
    """
    Type one character as raw Unicode input. Unlike key presses this ignores
    Caps Lock, Shift and the keyboard layout, so the text always comes out as
    spoken. Returns False if Windows rejected the input.
    """
    units = ch.encode("utf-16-le")
    inputs = []
    for i in range(0, len(units), 2):
        code = int.from_bytes(units[i:i + 2], "little")
        for flags in (_KEYEVENTF_UNICODE, _KEYEVENTF_UNICODE | _KEYEVENTF_KEYUP):
            inputs.append(_INPUT(_INPUT_KEYBOARD, _KEYBDINPUT(0, code, flags, 0, None)))
    arr = (_INPUT * len(inputs))(*inputs)
    return ctypes.windll.user32.SendInput(len(inputs), arr, ctypes.sizeof(_INPUT)) == len(inputs)


_CHAR_DELAY = 0.003
_BACKSPACE_DELAY = 0.002
HOLD_BACK_WORDS = 1  # unfinished trailing words not typed yet


def _join(a: str, b: str) -> str:
    a, b = a.strip(), b.strip()
    if not a:
        return b
    if not b:
        return a
    return a + " " + b


def _hold(interim: str) -> str:
    """Drop the last, still-forming word(s) of the interim text."""
    words = interim.split()
    return " ".join(words[:-HOLD_BACK_WORDS]) if len(words) > HOLD_BACK_WORDS else ""


def _common_prefix(a: str, b: str) -> int:
    n = min(len(a), len(b))
    i = 0
    while i < n and a[i] == b[i]:
        i += 1
    return i


class LiveTyper:
    def __init__(self):
        self._kb = Controller()
        self._cv = threading.Condition()
        self._pending: str | None = None
        self._busy = False
        self._typed = ""
        self._hwnd = None
        self.active = False  # True once any live update arrived this recording
        threading.Thread(target=self._run, daemon=True).start()

    # ── Public API ───────────────────────────────────

    def reset(self):
        """Call at the start of every recording."""
        with self._cv:
            self._pending = None
            self._typed = ""
            self._hwnd = None
            self.active = False

    def update(self, final: str, interim: str, done: bool = False):
        """Latest transcript from the recognizer. Only the newest update matters."""
        target = _join(final, interim if done else _hold(interim))
        with self._cv:
            self._pending = target
            self.active = True
            self._cv.notify()

    def flush(self, timeout: float = 4.0):
        """Wait until everything queued has been typed."""
        deadline = time.monotonic() + timeout
        with self._cv:
            while (self._pending is not None or self._busy) and time.monotonic() < deadline:
                self._cv.wait(0.05)

    # ── Worker ───────────────────────────────────────

    def _run(self):
        while True:
            with self._cv:
                while self._pending is None:
                    self._cv.wait()
                target, self._pending = self._pending, None
                self._busy = True
            try:
                self._apply(target)
            except Exception:
                pass
            finally:
                with self._cv:
                    self._busy = False
                    self._cv.notify_all()

    def _apply(self, target: str):
        hwnd = focus.ensure_target_focus()

        # A menu is open: letters would trigger menu shortcuts. Skip this update;
        # the next one (or the final one) catches up because _typed is unchanged.
        if focus.menu_active():
            return

        if self._hwnd is not None and hwnd != self._hwnd:
            # You moved to another window mid-dictation: never backspace into it.
            self._typed = target[: _common_prefix(self._typed, target)]
        self._hwnd = hwnd

        k = _common_prefix(self._typed, target)
        back, add = len(self._typed) - k, target[k:]
        if back or add:
            focus.wait_modifiers_released()
            for _ in range(back):
                self._kb.press(Key.backspace)
                self._kb.release(Key.backspace)
                time.sleep(_BACKSPACE_DELAY)
            for ch in add:
                if ch == "\n":
                    self._kb.press(Key.enter)
                    self._kb.release(Key.enter)
                elif os.name != "nt" or not _send_unicode(ch):
                    self._kb.type(ch)  # fallback if raw Unicode input is rejected
                time.sleep(_CHAR_DELAY)
        self._typed = target
