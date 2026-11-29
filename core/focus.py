"""
VTT — Target window tracking
Remembers the last window you were working in (anything except VTT's own
speech window) and brings it back to the front before typing, so text never
lands in the VTT window by accident.
"""

import ctypes
import os
import threading
import time
from ctypes import wintypes

# Title of the VTT speech window (the page title in ui/stt.html)
OWN_TITLES = {"VTT — Speech"}

_VK_SHIFT, _VK_CONTROL, _VK_MENU, _VK_LWIN, _VK_RWIN = 0x10, 0x11, 0x12, 0x5B, 0x5C
_SW_RESTORE = 9

_last_target = 0
_tracking = False

if os.name == "nt":
    _u32 = ctypes.windll.user32
    _u32.GetForegroundWindow.restype = wintypes.HWND
    _u32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    _u32.IsWindow.argtypes = [wintypes.HWND]
    _u32.IsWindowVisible.argtypes = [wintypes.HWND]
    _u32.IsIconic.argtypes = [wintypes.HWND]
    _u32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    _u32.SetForegroundWindow.argtypes = [wintypes.HWND]
    _u32.GetAsyncKeyState.argtypes = [ctypes.c_int]
    _u32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.c_void_p]
    _u32.GetWindowThreadProcessId.restype = wintypes.DWORD
    _u32.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
    _u32.BringWindowToTop.argtypes = [wintypes.HWND]
    _u32.GetGUIThreadInfo.argtypes = [wintypes.DWORD, ctypes.c_void_p]
    _k32 = ctypes.windll.kernel32


def _title(hwnd) -> str:
    buf = ctypes.create_unicode_buffer(256)
    _u32.GetWindowTextW(hwnd, buf, 256)
    return buf.value


def _is_own(hwnd) -> bool:
    return _title(hwnd) in OWN_TITLES


def foreground() -> int:
    if os.name != "nt":
        return 0
    return _u32.GetForegroundWindow() or 0


def start_tracking():
    """Poll the foreground window and remember the last one that isn't VTT's."""
    global _tracking
    if _tracking or os.name != "nt":
        return
    _tracking = True

    def loop():
        global _last_target
        while True:
            try:
                fg = foreground()
                if fg and _u32.IsWindowVisible(fg) and not _is_own(fg) and _title(fg):
                    _last_target = fg
            except Exception:
                pass
            time.sleep(0.15)

    threading.Thread(target=loop, daemon=True).start()


def ensure_target_focus() -> int:
    """
    If VTT's own window (or nothing) is in front, return focus to the last
    window the user was working in. Returns the foreground window handle.
    """
    if os.name != "nt":
        return 0
    fg = foreground()
    if (not fg or _is_own(fg)) and _last_target and _u32.IsWindow(_last_target):
        if _u32.IsIconic(_last_target):
            _u32.ShowWindow(_last_target, _SW_RESTORE)
        _force_foreground(_last_target, fg)
        time.sleep(0.12)
        fg = foreground()
    return fg


def _force_foreground(hwnd, current_fg):
    """
    Windows only lets the foreground app change the foreground window. Sharing
    its input queue for a moment lifts that restriction. (Tapping Alt is the
    usual hack, but it leaves the target's menu bar active, so typed letters
    would fire menu shortcuts.)
    """
    me = _k32.GetCurrentThreadId()
    fg_thread = _u32.GetWindowThreadProcessId(current_fg, None) if current_fg else 0
    attached = bool(fg_thread) and fg_thread != me and _u32.AttachThreadInput(me, fg_thread, True)
    try:
        _u32.SetForegroundWindow(hwnd)
        _u32.BringWindowToTop(hwnd)
    finally:
        if attached:
            _u32.AttachThreadInput(me, fg_thread, False)


class _GUIThreadInfo(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("flags", wintypes.DWORD)] + [
        (n, wintypes.HWND) for n in ("hwndActive", "hwndFocus", "hwndCapture", "hwndMenuOwner", "hwndMoveSize", "hwndCaret")
    ] + [("rcCaret", wintypes.RECT)]


def menu_active() -> bool:
    """
    True while the foreground app is showing a menu. Typed letters would then
    fire menu shortcuts instead of entering text, so VTT waits.
    """
    if os.name != "nt":
        return False
    fg = foreground()
    if not fg:
        return False
    info = _GUIThreadInfo()
    info.cbSize = ctypes.sizeof(info)
    thread = _u32.GetWindowThreadProcessId(fg, None)
    if not _u32.GetGUIThreadInfo(thread, ctypes.byref(info)):
        return False
    return bool(info.hwndMenuOwner)


def wait_modifiers_released(timeout: float = 1.5):
    """
    Typing while Ctrl/Alt/Shift/Win is physically held (e.g. you are still
    letting go of the hotkey) would trigger shortcuts, so wait for them to be
    released, then give the app a beat to see the release.
    """
    if os.name != "nt":
        return
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not any(_u32.GetAsyncKeyState(vk) & 0x8000 for vk in (_VK_SHIFT, _VK_CONTROL, _VK_MENU, _VK_LWIN, _VK_RWIN)):
            time.sleep(0.06)
            return
        time.sleep(0.02)
