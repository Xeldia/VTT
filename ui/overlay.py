"""
VTT — Glaido-style floating overlay
A borderless pill-shaped window that appears on hotkey:

  ╭──────────────────────────────────────────╮
  │  ●  LISTENING                ▁▃▅▃▁       │
  ╰──────────────────────────────────────────╯

Black background · Neon lime (#C9FF4F) · Bottom-center of screen
States: listening → processing → done / error → hidden
"""

import math
import random
import threading
import tkinter as tk

# ── Palette ──────────────────────────────────────────
BG_PILL = "#0D0D0D"
ACCENT_GREEN = "#C9FF4F"
ACCENT_AMBER = "#FFB347"
ACCENT_RED = "#FF4F4F"
ACCENT_GRAY = "#555555"
TEXT_COLOR = "#FFFFFF"

# ── Geometry ─────────────────────────────────────────
PILL_W = 300
PILL_H = 54
RADIUS = 27
MARGIN_BOTTOM = 80

# ── Waveform bars ────────────────────────────────────
BAR_COUNT = 5
BAR_W = 5
BAR_GAP = 4
BAR_MAX_H = 22
BAR_MIN_H = 4

# Colour made transparent by Windows so the pill corners look round
_CHROMA = "#010101"


class GlaidoOverlay:
    """
    Floating pill overlay, controlled from any thread via set_state().

    States:
        'hidden'      — window withdrawn (invisible)
        'listening'   — green dot + "LISTENING" + animated bars
        'processing'  — amber dot + "THINKING..." + slow bars
        'done'        — green "DONE" → auto-hides after 1 s
        'error'       — red "ERROR" → auto-hides after 2 s
    """

    def __init__(self):
        self._state = "hidden"
        self._root = None
        self._canvas = None
        self._anim_id = None
        self._phase = 0.0
        self._bar_heights = [BAR_MIN_H] * BAR_COUNT
        self._bar_phases = [i * 0.6 for i in range(BAR_COUNT)]
        self._dot_alpha = 1.0
        self._dot_dir = -1
        self._tick_interval = 45

        # Canvas item ids: pill, dot, label, bars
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
        root.overrideredirect(True)
        root.attributes("-topmost", True)
        root.attributes("-transparentcolor", _CHROMA)
        root.configure(bg=_CHROMA)
        root.resizable(False, False)

        # Bottom-center of the screen
        sw = root.winfo_screenwidth()
        sh = root.winfo_screenheight()
        x = (sw - PILL_W) // 2
        y = sh - PILL_H - MARGIN_BOTTOM
        root.geometry(f"{PILL_W}x{PILL_H}+{x}+{y}")

        self._canvas = tk.Canvas(
            root,
            width=PILL_W,
            height=PILL_H,
            bg=_CHROMA,
            highlightthickness=0,
        )
        self._canvas.pack()

        self._draw_initial()
        self._apply_state("hidden")

    def _draw_initial(self):
        c = self._canvas

        # Pill background
        self._ids["pill"] = self._draw_pill(
            c, 0, 0, PILL_W, PILL_H, RADIUS, fill=BG_PILL
        )

        # Status dot
        dx, dy, dr = 18, PILL_H // 2, 5
        self._ids["dot"] = c.create_oval(
            dx - dr, dy - dr, dx + dr, dy + dr,
            fill=ACCENT_GREEN, outline="", tags="dot",
        )

        # Label
        self._ids["label"] = c.create_text(
            36, PILL_H // 2,
            text="LISTENING",
            anchor="w",
            font=("Inter", 11, "bold") if self._font_exists("Inter") else ("Segoe UI", 11, "bold"),
            fill=ACCENT_GREEN,
            tags="label",
        )

        # Waveform bars, right-aligned
        bar_ids = []
        bx_start = PILL_W - (BAR_COUNT * (BAR_W + BAR_GAP)) - 16
        for i in range(BAR_COUNT):
            bx = bx_start + i * (BAR_W + BAR_GAP)
            cy = PILL_H // 2
            h = BAR_MIN_H
            bid = c.create_rectangle(
                bx, cy - h // 2,
                bx + BAR_W, cy + h // 2,
                fill=ACCENT_GREEN, outline="", tags="bar",
            )
            bar_ids.append((bid, bx))

        self._ids["bars"] = bar_ids

    # ── State handling ───────────────────────────────

    def _apply_state(self, state: str):
        self._state = state
        c = self._canvas

        if state == "hidden":
            self._stop_animation()
            self._root.withdraw()
            return

        # Any visible state: show the window
        self._root.deiconify()
        self._root.lift()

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
            self._root.after(900, lambda: self._apply_state("hidden"))
        elif state == "error":
            color = ACCENT_RED
            text = "ERROR"
            self._stop_animation()
            self._freeze_bars(height=BAR_MAX_H, color=ACCENT_RED)
            self._root.after(2000, lambda: self._apply_state("hidden"))
        else:
            return

        c.itemconfig(self._ids["dot"], fill=color)
        c.itemconfig(self._ids["label"], fill=color, text=text)
        for bid, _ in self._ids["bars"]:
            c.itemconfig(bid, fill=color)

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
        if self._state not in ("listening", "processing"):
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
        # Left and right caps
        items.append(canvas.create_oval(x1, y1, x1 + 2 * r, y2, fill=fill, outline=outline))
        items.append(canvas.create_oval(x2 - 2 * r, y1, x2, y2, fill=fill, outline=outline))
        # Body
        items.append(canvas.create_rectangle(x1 + r, y1, x2 - r, y2, fill=fill, outline=outline))
        return items[-1]

    @staticmethod
    def _lerp_color(c1: str, c2: str, t: float) -> str:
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
