"""
VTT — floating button + status pill

Idle: a small round mic button sits bottom-center, just above the taskbar.

        ( 🎙 )

Click it (or press the hotkey) and it grows into a status pill:

  ╭──────────────────────────────────────────╮
  │  ●  LISTENING                ▁▃▅▃▁       │
  ╰──────────────────────────────────────────╯

Black background · Neon lime (#C9FF4F). Click the pill again to stop.
States: idle → listening → processing → done / error → idle

The window is marked WS_EX_NOACTIVATE, so clicking it never takes keyboard
focus away from the app you are typing in (the text is pasted there).
"""

import math
import os
import random
import threading
import tkinter as tk
from ctypes import wintypes
import ctypes

# ── Palette ──────────────────────────────────────────
BG_PILL = "#0D0D0D"
ACCENT_GREEN = "#C9FF4F"
ACCENT_AMBER = "#FFB347"
ACCENT_RED = "#FF4F4F"
ACCENT_GRAY = "#555555"
TEXT_COLOR = "#FFFFFF"
RING_IDLE = "#3A5200"

# ── Geometry ─────────────────────────────────────────
PILL_W = 300
PILL_H = 54
RADIUS = 27
BTN_SIZE = 48
GAP_ABOVE_TASKBAR = 10

# ── Waveform bars ────────────────────────────────────
BAR_COUNT = 5
BAR_W = 5
BAR_GAP = 4
BAR_MAX_H = 22
BAR_MIN_H = 4

# Colour made transparent by Windows so the corners look round
_CHROMA = "#010101"

# ── Win32 constants ──────────────────────────────────
_GWL_EXSTYLE = -20
_WS_EX_NOACTIVATE = 0x08000000
_WS_EX_TOOLWINDOW = 0x00000080  # keeps it out of Alt+Tab and the taskbar
_GA_ROOT = 2
_SWP_FLAGS = 0x0001 | 0x0002 | 0x0004 | 0x0010 | 0x0020  # NOSIZE|NOMOVE|NOZORDER|NOACTIVATE|FRAMECHANGED
_SPI_GETWORKAREA = 0x0030


def _make_non_activating(root: tk.Tk):
    """Stop clicks on this window from stealing keyboard focus."""
    if os.name != "nt":
        return
    try:
        user32 = ctypes.windll.user32
        user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
        user32.GetAncestor.restype = wintypes.HWND
        user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
        user32.GetWindowLongW.restype = ctypes.c_long
        user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]
        user32.SetWindowLongW.restype = ctypes.c_long
        user32.SetWindowPos.argtypes = [
            wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
            ctypes.c_int, ctypes.c_int, wintypes.UINT,
        ]

        root.update_idletasks()
        hwnd = user32.GetAncestor(root.winfo_id(), _GA_ROOT) or root.winfo_id()
        style = user32.GetWindowLongW(hwnd, _GWL_EXSTYLE)
        user32.SetWindowLongW(hwnd, _GWL_EXSTYLE, style | _WS_EX_NOACTIVATE | _WS_EX_TOOLWINDOW)
        user32.SetWindowPos(hwnd, None, 0, 0, 0, 0, _SWP_FLAGS)
    except Exception:
        pass


def _work_area(root: tk.Tk) -> tuple[int, int, int, int]:
    """Screen area not covered by the taskbar: (left, top, right, bottom)."""
    if os.name == "nt":
        try:
            rect = wintypes.RECT()
            if ctypes.windll.user32.SystemParametersInfoW(_SPI_GETWORKAREA, 0, ctypes.byref(rect), 0):
                return rect.left, rect.top, rect.right, rect.bottom
        except Exception:
            pass
    return 0, 0, root.winfo_screenwidth(), root.winfo_screenheight() - 48


class GlaidoOverlay:
    """
    Floating mic button / status pill, controlled from any thread via set_state().

    States:
        'idle'        — small round mic button (also accepts 'hidden')
        'listening'   — green dot + "LISTENING" + animated bars
        'processing'  — amber dot + "THINKING..." + slow bars
        'done'        — green "DONE" → back to the button after 1 s
        'error'       — red "ERROR" → back to the button after 2 s

    on_click: called (on a worker thread) when the button or pill is clicked.
    """

    def __init__(self, on_click=None):
        self._on_click = on_click
        self._state = "idle"
        self._mode = None  # 'button' or 'pill'
        self._root = None
        self._canvas = None
        self._anim_id = None
        self._phase = 0.0
        self._bar_phases = [i * 0.6 for i in range(BAR_COUNT)]
        self._dot_alpha = 1.0
        self._dot_dir = -1
        self._tick_interval = 45

        # Canvas item ids for the current mode
        self._ids = {}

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

    # ── Construction ─────────────────────────────────

    def _build(self):
        root = self._root

        # Borderless, always on top, transparent corners
        root.withdraw()
        root.overrideredirect(True)
        root.attributes("-topmost", True)
        root.attributes("-transparentcolor", _CHROMA)
        root.configure(bg=_CHROMA)
        root.resizable(False, False)

        self._canvas = tk.Canvas(
            root, width=BTN_SIZE, height=BTN_SIZE, bg=_CHROMA, highlightthickness=0,
        )
        self._canvas.pack()
        self._canvas.bind("<Button-1>", self._handle_click)
        self._canvas.bind("<Enter>", lambda e: self._hover(True))
        self._canvas.bind("<Leave>", lambda e: self._hover(False))

        _make_non_activating(root)
        self._apply_state("idle")
        root.deiconify()
        self._keep_on_top()

    def _keep_on_top(self):
        """The taskbar can climb above topmost windows; re-assert now and then."""
        try:
            self._root.attributes("-topmost", True)
            self._root.lift()
        except Exception:
            return
        self._root.after(1500, self._keep_on_top)

    def _place(self, w: int, h: int):
        """Size the window and centre it above the taskbar."""
        left, _top, right, bottom = _work_area(self._root)
        x = left + (right - left - w) // 2
        y = bottom - h - GAP_ABOVE_TASKBAR
        self._root.geometry(f"{w}x{h}+{x}+{y}")
        self._canvas.config(width=w, height=h)

    def _set_mode(self, mode: str):
        if mode == self._mode:
            return
        self._mode = mode
        self._canvas.delete("all")
        self._ids = {}
        if mode == "button":
            self._place(BTN_SIZE, BTN_SIZE)
            self._draw_button()
        else:
            self._place(PILL_W, PILL_H)
            self._draw_initial()

    # ── Drawing ──────────────────────────────────────

    def _draw_button(self):
        """Round button with a mic glyph."""
        c = self._canvas
        s = BTN_SIZE
        cx, cy = s // 2, s // 2

        self._ids["bg"] = c.create_oval(
            2, 2, s - 2, s - 2, fill=BG_PILL, outline=RING_IDLE, width=2,
        )
        # Mic capsule
        c.create_oval(cx - 5, cy - 12, cx + 5, cy - 2, fill=ACCENT_GREEN, outline="")
        c.create_oval(cx - 5, cy - 6, cx + 5, cy + 4, fill=ACCENT_GREEN, outline="")
        c.create_rectangle(cx - 5, cy - 7, cx + 5, cy - 1, fill=ACCENT_GREEN, outline="")
        # Cradle, stem, base
        c.create_arc(cx - 9, cy - 8, cx + 9, cy + 10, start=180, extent=180,
                     style="arc", outline=ACCENT_GREEN, width=2)
        c.create_line(cx, cy + 10, cx, cy + 14, fill=ACCENT_GREEN, width=2)
        c.create_line(cx - 5, cy + 14, cx + 5, cy + 14, fill=ACCENT_GREEN, width=2)

        c.config(cursor="hand2")

    def _draw_initial(self):
        """Status pill: dot, label and waveform bars."""
        c = self._canvas

        self._ids["pill"] = self._draw_pill(c, 0, 0, PILL_W, PILL_H, RADIUS, fill=BG_PILL)

        dx, dy, dr = 18, PILL_H // 2, 5
        self._ids["dot"] = c.create_oval(
            dx - dr, dy - dr, dx + dr, dy + dr, fill=ACCENT_GREEN, outline="",
        )

        self._ids["label"] = c.create_text(
            36, PILL_H // 2,
            text="LISTENING",
            anchor="w",
            font=("Inter", 11, "bold") if self._font_exists("Inter") else ("Segoe UI", 11, "bold"),
            fill=ACCENT_GREEN,
        )

        bar_ids = []
        bx_start = PILL_W - (BAR_COUNT * (BAR_W + BAR_GAP)) - 16
        for i in range(BAR_COUNT):
            bx = bx_start + i * (BAR_W + BAR_GAP)
            cy = PILL_H // 2
            h = BAR_MIN_H
            bid = c.create_rectangle(
                bx, cy - h // 2, bx + BAR_W, cy + h // 2,
                fill=ACCENT_GREEN, outline="",
            )
            bar_ids.append((bid, bx))
        self._ids["bars"] = bar_ids

        c.config(cursor="hand2")

    # ── Interaction ──────────────────────────────────

    def _handle_click(self, _event=None):
        if self._on_click:
            threading.Thread(target=self._on_click, daemon=True).start()

    def _hover(self, inside: bool):
        if self._mode == "button" and "bg" in self._ids:
            self._canvas.itemconfig(self._ids["bg"], outline=ACCENT_GREEN if inside else RING_IDLE)

    # ── State handling ───────────────────────────────

    def _apply_state(self, state: str):
        if state == "hidden":
            state = "idle"
        self._state = state

        if state == "idle":
            self._stop_animation()
            self._set_mode("button")
            return

        if state not in ("listening", "processing", "done", "error"):
            return

        self._set_mode("pill")
        c = self._canvas

        if state == "listening":
            color = ACCENT_GREEN
            text = "LISTENING"
            self._start_animation(fast=True)
        elif state == "processing":
            color = ACCENT_AMBER
            text = "THINKING..."
            self._start_animation(fast=False)
        elif state == "done":
            color = ACCENT_GREEN
            text = "DONE"
            self._stop_animation()
            self._freeze_bars(height=8, color=ACCENT_GREEN)
            self._root.after(900, lambda: self._back_to_idle("done"))
        else:  # error
            color = ACCENT_RED
            text = "ERROR"
            self._stop_animation()
            self._freeze_bars(height=BAR_MAX_H, color=ACCENT_RED)
            self._root.after(2000, lambda: self._back_to_idle("error"))

        c.itemconfig(self._ids["dot"], fill=color)
        c.itemconfig(self._ids["label"], fill=color, text=text)
        for bid, _ in self._ids["bars"]:
            c.itemconfig(bid, fill=color)

    def _back_to_idle(self, from_state: str):
        # A new recording may have started meanwhile; don't clobber it.
        if self._state == from_state:
            self._apply_state("idle")

    # ── Animation ────────────────────────────────────

    def _start_animation(self, fast: bool = True):
        self._stop_animation()
        self._tick_interval = 45 if fast else 90
        self._animate()

    def _stop_animation(self):
        if self._anim_id and self._root:
            try:
                self._root.after_cancel(self._anim_id)
            except Exception:
                pass
        self._anim_id = None

    def _animate(self):
        if self._state not in ("listening", "processing") or self._mode != "pill":
            return

        self._phase += 0.18
        c = self._canvas
        cy = PILL_H // 2

        color = ACCENT_GREEN if self._state == "listening" else ACCENT_AMBER

        for i, (bid, bx) in enumerate(self._ids["bars"]):
            # Sine wave per bar, offset by its own phase, plus a little jitter
            raw = math.sin(self._phase + self._bar_phases[i])
            h = int(BAR_MIN_H + (BAR_MAX_H - BAR_MIN_H) * (raw * 0.5 + 0.5))
            h = max(BAR_MIN_H, min(BAR_MAX_H, h + random.randint(-2, 2)))

            c.coords(bid, bx, cy - h // 2, bx + BAR_W, cy + h // 2)
            c.itemconfig(bid, fill=color)

        # Pulse the dot
        self._dot_alpha = max(0.3, min(1.0, self._dot_alpha + self._dot_dir * 0.05))
        if self._dot_alpha <= 0.3:
            self._dot_dir = 1
        elif self._dot_alpha >= 1.0:
            self._dot_dir = -1

        if self._state == "listening":
            pulse_color = self._lerp_color("#3A5200", ACCENT_GREEN, self._dot_alpha)
        else:
            pulse_color = self._lerp_color("#5A3A00", ACCENT_AMBER, self._dot_alpha)
        c.itemconfig(self._ids["dot"], fill=pulse_color)

        self._anim_id = self._root.after(self._tick_interval, self._animate)

    def _freeze_bars(self, height: int, color: str):
        c = self._canvas
        cy = PILL_H // 2
        for bid, bx in self._ids["bars"]:
            c.coords(bid, bx, cy - height // 2, bx + BAR_W, cy + height // 2)
            c.itemconfig(bid, fill=color)

    # ── Helpers ──────────────────────────────────────

    @staticmethod
    def _draw_pill(canvas, x1, y1, x2, y2, r, **kwargs):
        """Draw a stadium shape from two end-cap circles and a middle rectangle."""
        fill = kwargs.get("fill", "black")
        outline = kwargs.get("outline", "")

        items = []
        items.append(canvas.create_oval(x1, y1, x1 + 2 * r, y2, fill=fill, outline=outline))
        items.append(canvas.create_oval(x2 - 2 * r, y1, x2, y2, fill=fill, outline=outline))
        items.append(canvas.create_rectangle(x1 + r, y1, x2 - r, y2, fill=fill, outline=outline))
        return items[-1]

    @staticmethod
    def _lerp_color(c1: str, c2: str, t: float) -> str:
        """Linearly interpolate between two hex colors."""
        r1, g1, b1 = int(c1[1:3], 16), int(c1[3:5], 16), int(c1[5:7], 16)
        r2, g2, b2 = int(c2[1:3], 16), int(c2[3:5], 16), int(c2[5:7], 16)
        r = int(r1 + (r2 - r1) * t)
        g = int(g1 + (g2 - g1) * t)
        b = int(b1 + (b2 - b1) * t)
        return f"#{r:02x}{g:02x}{b:02x}"

    @staticmethod
    def _font_exists(name: str) -> bool:
        try:
            import tkinter.font as tkfont
            return name in tkfont.families()
        except Exception:
            return False
