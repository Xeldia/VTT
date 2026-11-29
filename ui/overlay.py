"""
VTT — floating logo

The VT logo floats bottom-center, just above the taskbar.

  idle        mostly see-through (brightens a little on hover)
  listening   fully visible with a pulsing yellow glow
  processing  fully visible with a slower amber glow
  done        a bright flash, then fades back to see-through
  error       red glow, then fades back

Click the logo (or press the hotkey) to start / stop.

It is a Windows "layered" window drawn with per-pixel alpha, so the logo and
its glow blend smoothly into whatever is behind them. It is also marked
WS_EX_NOACTIVATE: clicking it never steals keyboard focus from the app you
are typing in (the text is pasted there).
"""

import colorsys
import ctypes
import math
import os
import threading
import time
import tkinter as tk
from ctypes import wintypes
from pathlib import Path

from PIL import Image, ImageChops, ImageFilter

LOGO_PATH = Path(__file__).resolve().parent / "logo.png"

# ── Look ─────────────────────────────────────────────
LOGO_W = 56            # logo width in px
GLOW_PAD = 24          # room around the logo for the glow
DRAG_THRESHOLD = 4     # px of mouse movement before a press becomes a drag (otherwise it's a click)
GAP_ABOVE_TASKBAR = 6

IDLE_OPACITY = 0.30
HOVER_OPACITY = 0.75

COLOR_YELLOW = (255, 217, 40)
COLOR_AMBER = (255, 179, 71)
COLOR_RED = (255, 79, 79)

TICK_MS = 33           # ~30 fps

# ── Win32 constants ──────────────────────────────────
_GWL_EXSTYLE = -20
_WS_EX_LAYERED = 0x00080000
_WS_EX_NOACTIVATE = 0x08000000
_WS_EX_TOOLWINDOW = 0x00000080  # keeps it out of Alt+Tab and the taskbar
_GA_ROOT = 2
_ULW_ALPHA = 0x00000002
_AC_SRC_OVER = 0x00
_AC_SRC_ALPHA = 0x01
_SWP_NOSIZE = 0x0001
_SWP_NOMOVE = 0x0002
_SWP_NOACTIVATE = 0x0010
_SWP_FRAMECHANGED = 0x0020
_HWND_TOPMOST = -1
_SPI_GETWORKAREA = 0x0030


class _BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG),
        ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG),
        ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD),
        ("biClrImportant", wintypes.DWORD),
    ]


class _BITMAPINFO(ctypes.Structure):
    _fields_ = [("bmiHeader", _BITMAPINFOHEADER), ("bmiColors", wintypes.DWORD * 3)]


class _BLENDFUNCTION(ctypes.Structure):
    _fields_ = [
        ("BlendOp", ctypes.c_ubyte), ("BlendFlags", ctypes.c_ubyte),
        ("SourceConstantAlpha", ctypes.c_ubyte), ("AlphaFormat", ctypes.c_ubyte),
    ]


class _LayeredWindow:
    """Wraps a Tk toplevel's HWND and pushes premultiplied BGRA frames to it."""

    def __init__(self, tk_root: tk.Tk, width: int, height: int):
        self.w, self.h = width, height
        u32, g32 = ctypes.windll.user32, ctypes.windll.gdi32
        self._u32, self._g32 = u32, g32

        u32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
        u32.GetAncestor.restype = wintypes.HWND
        u32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
        u32.GetWindowLongW.restype = ctypes.c_long
        u32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]
        u32.SetWindowLongW.restype = ctypes.c_long
        u32.SetWindowPos.argtypes = [
            wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
            ctypes.c_int, ctypes.c_int, wintypes.UINT,
        ]
        u32.GetDC.argtypes = [wintypes.HWND]
        u32.GetDC.restype = wintypes.HDC
        u32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
        u32.UpdateLayeredWindow.argtypes = [
            wintypes.HWND, wintypes.HDC, ctypes.POINTER(wintypes.POINT), ctypes.POINTER(wintypes.SIZE),
            wintypes.HDC, ctypes.POINTER(wintypes.POINT), wintypes.COLORREF,
            ctypes.POINTER(_BLENDFUNCTION), wintypes.DWORD,
        ]
        g32.CreateCompatibleDC.argtypes = [wintypes.HDC]
        g32.CreateCompatibleDC.restype = wintypes.HDC
        g32.CreateDIBSection.argtypes = [
            wintypes.HDC, ctypes.POINTER(_BITMAPINFO), wintypes.UINT,
            ctypes.POINTER(ctypes.c_void_p), wintypes.HANDLE, wintypes.DWORD,
        ]
        g32.CreateDIBSection.restype = wintypes.HBITMAP
        g32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
        g32.SelectObject.restype = wintypes.HGDIOBJ

        tk_root.update_idletasks()
        self.hwnd = u32.GetAncestor(tk_root.winfo_id(), _GA_ROOT) or tk_root.winfo_id()
        style = u32.GetWindowLongW(self.hwnd, _GWL_EXSTYLE)
        u32.SetWindowLongW(
            self.hwnd, _GWL_EXSTYLE,
            style | _WS_EX_LAYERED | _WS_EX_NOACTIVATE | _WS_EX_TOOLWINDOW,
        )
        u32.SetWindowPos(
            self.hwnd, None, 0, 0, 0, 0,
            _SWP_NOSIZE | _SWP_NOMOVE | _SWP_NOACTIVATE | _SWP_FRAMECHANGED,
        )

        # One reusable 32-bit top-down DIB the size of the window
        screen_dc = u32.GetDC(None)
        self._mem_dc = g32.CreateCompatibleDC(screen_dc)
        info = _BITMAPINFO()
        info.bmiHeader.biSize = ctypes.sizeof(_BITMAPINFOHEADER)
        info.bmiHeader.biWidth = width
        info.bmiHeader.biHeight = -height  # negative = top-down
        info.bmiHeader.biPlanes = 1
        info.bmiHeader.biBitCount = 32
        info.bmiHeader.biCompression = 0  # BI_RGB
        self._bits = ctypes.c_void_p()
        self._dib = g32.CreateDIBSection(screen_dc, ctypes.byref(info), 0, ctypes.byref(self._bits), None, 0)
        g32.SelectObject(self._mem_dc, self._dib)
        u32.ReleaseDC(None, screen_dc)

    def present(self, bgra_premultiplied: bytes, x: int, y: int):
        ctypes.memmove(self._bits, bgra_premultiplied, self.w * self.h * 4)
        screen_dc = self._u32.GetDC(None)
        blend = _BLENDFUNCTION(_AC_SRC_OVER, 0, 255, _AC_SRC_ALPHA)
        self._u32.UpdateLayeredWindow(
            self.hwnd, screen_dc, ctypes.byref(wintypes.POINT(x, y)),
            ctypes.byref(wintypes.SIZE(self.w, self.h)), self._mem_dc,
            ctypes.byref(wintypes.POINT(0, 0)), 0, ctypes.byref(blend), _ULW_ALPHA,
        )
        self._u32.ReleaseDC(None, screen_dc)

    def keep_on_top(self):
        self._u32.SetWindowPos(
            self.hwnd, wintypes.HWND(_HWND_TOPMOST), 0, 0, 0, 0,
            _SWP_NOSIZE | _SWP_NOMOVE | _SWP_NOACTIVATE,
        )


def _work_area(root: tk.Tk) -> tuple[int, int, int, int]:
    """Screen area not covered by the taskbar: (left, top, right, bottom)."""
    try:
        rect = wintypes.RECT()
        if ctypes.windll.user32.SystemParametersInfoW(_SPI_GETWORKAREA, 0, ctypes.byref(rect), 0):
            return rect.left, rect.top, rect.right, rect.bottom
    except Exception:
        pass
    return 0, 0, root.winfo_screenwidth(), root.winfo_screenheight() - 48


def _virtual_screen(root: tk.Tk) -> tuple[int, int, int, int]:
    """All monitors together: (left, top, right, bottom)."""
    try:
        u32 = ctypes.windll.user32
        left, top, width, height = (u32.GetSystemMetrics(i) for i in (76, 77, 78, 79))  # SM_*VIRTUALSCREEN
        if width and height:
            return left, top, left + width, top + height
    except Exception:
        pass
    return 0, 0, root.winfo_screenwidth(), root.winfo_screenheight()


def _hex_to_rgb(value: str) -> tuple[int, int, int]:
    value = value.lstrip("#")
    return int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16)


class GlaidoOverlay:
    """
    Floating logo, controlled from any thread via set_state().

    States: 'idle' (also 'hidden'), 'listening', 'processing', 'done', 'error'
    on_click: called (on a worker thread) when the logo is clicked.
    pos:      saved (x, y) of the window, or None for bottom-center above the taskbar.
    on_move:  called with the new (x, y) after the user drags the logo, or (None, None) after a reset.
    """

    def __init__(self, on_click=None, accent: str = "#FFD928", pos=None, on_move=None):
        self._on_click = on_click
        self._start_pos = pos
        self._on_move = on_move
        self._drag = None
        # Logo + glow colour (the theme). 'rainbow' cycles through every hue.
        self._rainbow = accent == "rainbow"
        self._accent = _hex_to_rgb("#FFD928" if self._rainbow else accent)
        self._state = "idle"
        self._root = None
        self._win = None
        self._pos = (0, 0)
        self._hover = False

        # Eased display values
        self._opacity = IDLE_OPACITY
        self._glow = 0.0
        self._color = self._accent
        self._last_key = None

        self._base = None
        self._logo_mask = None
        self._glow_mask = None
        self._hit_layer = None
        self._size = (0, 0)

    # ── Public API ───────────────────────────────────

    def set_state(self, state: str):
        """Thread-safe: schedule a state change on the Tk thread."""
        if self._root:
            self._root.after(0, self._apply_state, state)

    def run(self):
        """Build the window and block in the Tk main loop (call from main thread)."""
        self._root = tk.Tk()
        self._build()
        self._root.mainloop()

    def destroy(self):
        """Thread-safe: close the window and end the main loop."""
        if self._root:
            self._root.after(0, self._root.destroy)

    def set_theme(self, accent: str):
        """Thread-safe: recolour the logo and its glow ('#4ADE80', or 'rainbow')."""
        if self._root:
            self._root.after(0, self._apply_theme, accent)

    def _apply_theme(self, accent: str):
        self._rainbow = accent == "rainbow"
        if not self._rainbow:
            self._set_accent(_hex_to_rgb(accent))

    def _set_accent(self, rgb: tuple[int, int, int]):
        self._accent = rgb
        self._base = self._tinted(rgb)
        if self._state in ("listening", "done"):
            self._color = rgb
        self._last_key = None   # force a redraw on the next tick

    def _tinted(self, rgb: tuple[int, int, int]) -> Image.Image:
        """The logo shape filled with one colour."""
        img = Image.new("RGBA", self._size, rgb + (255,))
        img.putalpha(self._logo_mask)
        return img

    # ── Construction ─────────────────────────────────

    def _load_assets(self):
        logo = Image.open(LOGO_PATH).convert("RGBA")
        h = round(LOGO_W * logo.height / logo.width)
        logo = logo.resize((LOGO_W, h), Image.LANCZOS)

        w_win, h_win = LOGO_W + 2 * GLOW_PAD, h + 2 * GLOW_PAD
        self._size = (w_win, h_win)

        canvas = Image.new("RGBA", self._size, (0, 0, 0, 0))
        canvas.alpha_composite(logo, (GLOW_PAD, GLOW_PAD))
        self._logo_mask = canvas.getchannel("A")   # the logo's shape, whatever colour it is
        self._base = self._tinted(self._accent)

        # Soft halo: a wide blur plus a tight blur of the logo shape
        wide = self._logo_mask.filter(ImageFilter.GaussianBlur(9)).point(lambda v: min(255, int(v * 1.7)))
        tight = self._logo_mask.filter(ImageFilter.GaussianBlur(3)).point(lambda v: min(255, int(v * 0.9)))
        self._glow_mask = ImageChops.add(wide, tight)

        # Windows lets clicks fall through zero-alpha pixels. A ~1% opaque backing
        # over the logo box (invisible) keeps the whole logo clickable.
        self._hit_layer = Image.new("RGBA", self._size, (0, 0, 0, 0))
        self._hit_layer.paste((0, 0, 0, 3), (GLOW_PAD, GLOW_PAD, GLOW_PAD + LOGO_W, GLOW_PAD + h))

    def _build(self):
        root = self._root
        self._load_assets()
        w, h = self._size

        root.withdraw()
        root.overrideredirect(True)
        root.attributes("-topmost", True)
        root.resizable(False, False)
        root.config(cursor="hand2")

        x, y = self._clamp(*self._start_pos) if self._start_pos else self._default_pos()
        self._pos = (x, y)
        root.geometry(f"{w}x{h}+{x}+{y}")
        root.deiconify()

        self._win = _LayeredWindow(root, w, h)

        root.bind("<ButtonPress-1>", self._press)
        root.bind("<B1-Motion>", self._motion)
        root.bind("<ButtonRelease-1>", self._release)
        root.bind("<Enter>", lambda e: self._set_hover(True))
        root.bind("<Leave>", lambda e: self._set_hover(False))

        self._render()
        self._tick()
        self._keep_on_top()

    def _keep_on_top(self):
        """The taskbar can climb above topmost windows; re-assert now and then."""
        try:
            self._win.keep_on_top()
        except Exception:
            return
        self._root.after(1500, self._keep_on_top)

    # ── Position ─────────────────────────────────────

    def _default_pos(self) -> tuple[int, int]:
        """Bottom-center, just above the taskbar."""
        left, _top, right, bottom = _work_area(self._root)
        w, h = self._size
        return (left + (right - left - w) // 2,
                bottom - h - GAP_ABOVE_TASKBAR + GLOW_PAD // 2)   # glow margin may overlap the taskbar edge

    def _clamp(self, x: int, y: int) -> tuple[int, int]:
        """Keep the logo itself (not just its glow margin) on a visible screen."""
        left, top, right, bottom = _virtual_screen(self._root)
        w, h = self._size
        return (max(left - GLOW_PAD, min(int(x), right - w + GLOW_PAD)),
                max(top - GLOW_PAD, min(int(y), bottom - h + GLOW_PAD)))

    def reset_position(self):
        """Thread-safe: put the logo back at the bottom center."""
        if self._root:
            self._root.after(0, self._apply_reset)

    def _apply_reset(self):
        self._pos = self._default_pos()
        self._root.geometry(f"+{self._pos[0]}+{self._pos[1]}")
        self._render()
        if self._on_move:
            self._on_move(None, None)

    # ── Interaction ──────────────────────────────────

    def _press(self, event):
        self._drag = {"mx": event.x_root, "my": event.y_root, "x": self._pos[0], "y": self._pos[1], "moved": False}

    def _motion(self, event):
        d = self._drag
        if not d:
            return
        dx, dy = event.x_root - d["mx"], event.y_root - d["my"]
        if not d["moved"]:
            if abs(dx) < DRAG_THRESHOLD and abs(dy) < DRAG_THRESHOLD:
                return
            d["moved"] = True
            self._root.config(cursor="fleur")
        self._pos = self._clamp(d["x"] + dx, d["y"] + dy)
        self._render()

    def _release(self, _event):
        d, self._drag = self._drag, None
        if not d:
            return
        self._root.config(cursor="hand2")
        if d["moved"]:
            self._root.geometry(f"+{self._pos[0]}+{self._pos[1]}")   # keep Tk's idea of the position in sync
            if self._on_move:
                self._on_move(*self._pos)
        else:
            self._handle_click()

    def _handle_click(self, _event=None):
        if self._on_click:
            threading.Thread(target=self._on_click, daemon=True).start()

    def _set_hover(self, inside: bool):
        self._hover = inside

    # ── State handling ───────────────────────────────

    def _apply_state(self, state: str):
        if state == "hidden":
            state = "idle"
        if state not in ("idle", "listening", "processing", "done", "error"):
            return
        self._state = state

        if state == "done":
            self._color = self._accent
            self._root.after(900, lambda: self._back_to_idle("done"))
        elif state == "error":
            self._color = COLOR_RED
            self._root.after(2000, lambda: self._back_to_idle("error"))
        elif state == "listening":
            self._color = self._accent
        elif state == "processing":
            self._color = COLOR_AMBER

    def _back_to_idle(self, from_state: str):
        # A new recording may have started meanwhile; don't clobber it.
        if self._state == from_state:
            self._state = "idle"

    # ── Animation ────────────────────────────────────

    def _targets(self) -> tuple[float, float]:
        """(logo opacity, glow strength) the current state is easing toward."""
        t = time.monotonic()
        if self._state == "listening":
            return 1.0, 0.70 + 0.30 * math.sin(t * 5.0)
        if self._state == "processing":
            return 1.0, 0.50 + 0.25 * math.sin(t * 3.0)
        if self._state == "done":
            return 1.0, 1.0
        if self._state == "error":
            return 1.0, 0.85
        return (HOVER_OPACITY if self._hover else IDLE_OPACITY), 0.0

    def _tick(self):
        if self._rainbow:
            # One full colour cycle every ~16 s, in 240 steps so idle redraws stay cheap.
            hue = (int(time.monotonic() * 15) % 240) / 240
            r, g, b = colorsys.hsv_to_rgb(hue, 0.62, 1.0)
            rgb = (int(r * 255), int(g * 255), int(b * 255))
            if rgb != self._accent:
                self._set_accent(rgb)

        op_t, glow_t = self._targets()
        self._opacity += (op_t - self._opacity) * 0.30
        self._glow += (glow_t - self._glow) * 0.30

        key = (round(self._opacity, 2), round(self._glow, 2), self._color)
        if key != self._last_key:
            self._last_key = key
            self._render()

        self._root.after(TICK_MS, self._tick)

    def _render(self):
        """Compose logo + glow and push it to the layered window."""
        opacity = max(0.0, min(1.0, self._opacity))
        glow = max(0.0, min(1.0, self._glow))

        glow_layer = Image.new("RGBA", self._size, self._color + (0,))
        glow_layer.putalpha(self._glow_mask.point(lambda v: int(v * glow)))

        logo = self._base.copy()
        logo.putalpha(self._logo_mask.point(lambda v: int(v * opacity)))

        frame = Image.alpha_composite(self._hit_layer, glow_layer)
        frame = Image.alpha_composite(frame, logo)

        # UpdateLayeredWindow wants premultiplied BGRA
        r, g, b, a = frame.convert("RGBa").split()
        data = Image.merge("RGBA", (b, g, r, a)).tobytes()
        self._win.present(data, *self._pos)
