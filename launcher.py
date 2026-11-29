"""
VTT Launcher — Setup & Configuration UI
Dark-themed tkinter window that lets you configure mic, hotkey,
model, and API key before launching the main VTT app.
"""

import os
import sys
import subprocess
import threading
import tkinter as tk
from tkinter import ttk, messagebox
from pathlib import Path
from dotenv import load_dotenv, set_key

import sounddevice as sd

# ── Paths ────────────────────────────────────────────
ROOT_DIR = Path(__file__).parent
ENV_FILE = ROOT_DIR / ".env"

# ── Palette ──────────────────────────────────────────
BG_BASE = "#0D0D0D"
BG_SURFACE = "#161616"
BG_INPUT = "#1E1E1E"
BG_HOVER = "#252525"
ACCENT = "#C9FF4F"
ACCENT_DIM = "#8AAB34"
TEXT_PRI = "#F0F0F0"
TEXT_SEC = "#888888"
TEXT_MUTED = "#444444"
BORDER = "#2A2A2A"
RED = "#FF4F4F"
AMBER = "#FFB347"
GREEN = "#C9FF4F"

FONT_BOLD = ("Segoe UI", 10, "bold")
FONT_LABEL = ("Segoe UI", 9)
FONT_SMALL = ("Segoe UI", 8)
FONT_TITLE = ("Segoe UI", 15, "bold")
FONT_SUB = ("Segoe UI", 9)
FONT_MONO = ("Consolas", 9)

MODELS = [
    ("gemini-2.0-flash", "Gemini 2.0 Flash  — Fastest, recommended"),
    ("gemini-1.5-flash", "Gemini 1.5 Flash  — Balanced"),
    ("gemini-1.5-pro", "Gemini 1.5 Pro    — Most accurate, slower"),
]


# ── .env helpers ─────────────────────────────────────

def load_env() -> dict:
    load_dotenv(ENV_FILE, override=True)
    return {
        "GEMINI_API_KEY": os.environ.get("GEMINI_API_KEY", ""),
        "HOTKEY": os.environ.get("HOTKEY", "ctrl+shift+space"),
        "MODEL": os.environ.get("MODEL", "gemini-2.0-flash"),
        "MIC_DEVICE": os.environ.get("MIC_DEVICE", ""),
    }


def save_env(cfg: dict):
    ENV_FILE.touch(exist_ok=True)
    for key, val in cfg.items():
        set_key(str(ENV_FILE), key, str(val))


# ── Audio device helpers ─────────────────────────────

def get_input_devices() -> list[tuple[int, str]]:
    """Return list of (index, name) for all input devices."""
    devices = []
    try:
        for i, dev in enumerate(sd.query_devices()):
            if dev["max_input_channels"] > 0:
                devices.append((i, dev["name"]))
    except Exception:
        pass
    return devices


def get_default_input_index() -> int:
    try:
        return sd.query_devices(kind="input")["index"]
    except Exception:
        return 0


# ── Small widget factories ───────────────────────────

def styled_frame(parent, **kwargs) -> tk.Frame:
    return tk.Frame(parent, bg=kwargs.get("bg", BG_BASE),
                    **{k: v for k, v in kwargs.items() if k != "bg"})


def label(parent, text, font=FONT_LABEL, color=TEXT_PRI, **kwargs) -> tk.Label:
    return tk.Label(parent, text=text, font=font, fg=color,
                    bg=kwargs.pop("bg", BG_BASE), **kwargs)


def section_label(parent, text) -> tk.Label:
    return tk.Label(parent, text=text.upper(), font=("Segoe UI", 7, "bold"),
                    fg=TEXT_MUTED, bg=BG_BASE, anchor="w")


def divider(parent) -> tk.Frame:
    return tk.Frame(parent, bg=BORDER, height=1)


# ── Main window ──────────────────────────────────────

class LauncherApp:
    def __init__(self):
        self.cfg = load_env()
        self.devices = get_input_devices()

        self.root = tk.Tk()
        self._build()

    # ── Layout ───────────────────────────────────────

    def _build(self):
        root = self.root
        root.title("VTT — Setup")
        root.configure(bg=BG_BASE)
        root.resizable(False, False)

        # Center on screen
        w, h = 460, 580
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        root.geometry(f"{w}x{h}+{(sw - w) // 2}+{(sh - h) // 2}")

        try:
            root.iconbitmap("")
        except Exception:
            pass

        # Header
        hdr = styled_frame(root, bg=BG_SURFACE)
        hdr.pack(fill="x")

        tk.Label(hdr, text="✦  VTT", font=FONT_TITLE, fg=ACCENT, bg=BG_SURFACE
                 ).pack(side="left", padx=20, pady=16)

        tk.Label(hdr, text="Voice to Text", font=FONT_SUB, fg=TEXT_SEC, bg=BG_SURFACE
                 ).pack(side="left", padx=0, pady=16)

        tk.Label(hdr, text="v1.0", font=FONT_SMALL, fg=TEXT_MUTED, bg=BG_SURFACE
                 ).pack(side="right", padx=20)

        # Divider under header
        tk.Frame(root, bg=BORDER, height=1).pack(fill="x")

        # Body
        body = styled_frame(root)
        body.pack(fill="both", expand=True, padx=24, pady=20)

        # API key
        self._api_key_var = tk.StringVar(value=self.cfg["GEMINI_API_KEY"])
        self._build_api_key_row(body)

        self._spacer(body, 16)

        # Microphone
        self._mic_var = tk.StringVar()
        self._build_mic_row(body)

        self._spacer(body, 16)

        # Hotkey
        self._hotkey_var = tk.StringVar(value=self.cfg["HOTKEY"])
        self._build_hotkey_row(body)

        self._spacer(body, 16)

        # Model
        self._model_var = tk.StringVar(value=self.cfg["MODEL"])
        self._build_model_row(body)

        self._spacer(body, 20)

        # Status line
        self._status_var = tk.StringVar(value="")
        self._status_lbl = tk.Label(
            body, textvariable=self._status_var,
            font=FONT_SMALL, fg=TEXT_SEC, bg=BG_BASE, anchor="w",
        )
        self._status_lbl.pack(fill="x")

        # Footer
        tk.Frame(root, bg=BORDER, height=1).pack(fill="x")

        footer = styled_frame(root, bg=BG_SURFACE)
        footer.pack(fill="x", padx=24, pady=14)

        self._test_btn = self._mk_btn(
            footer, "Test Mic", self._test_mic,
            bg=BG_INPUT, fg=TEXT_SEC, width=10,
        )
        self._test_btn.pack(side="left")

        self._launch_btn = self._mk_btn(
            footer, "Launch VTT  ▶", self._launch,
            bg=ACCENT, fg=BG_BASE, width=16,
        )
        self._launch_btn.pack(side="right")

        self._mk_btn(
            footer, "Save", self._save_only,
            bg=BG_INPUT, fg=TEXT_SEC, width=8,
        ).pack(side="right", padx=(0, 8))

    def _build_api_key_row(self, parent):
        section_label(parent, "Gemini API Key").pack(fill="x")
        self._spacer(parent, 4)

        row = styled_frame(parent)
        row.pack(fill="x")

        # Masked entry
        self._api_entry = tk.Entry(
            row, textvariable=self._api_key_var, show="•",
            font=FONT_MONO, bg=BG_INPUT, fg=TEXT_PRI,
            insertbackground=ACCENT, relief="flat", bd=0,
        )
        self._api_entry.pack(side="left", fill="x", expand=True, ipady=8, padx=(0, 8))
        self._style_entry_border(self._api_entry)

        # Show / hide toggle
        self._show_key = False
        self._toggle_btn = tk.Button(
            row, text="Show", font=FONT_SMALL, fg=TEXT_SEC, bg=BG_INPUT,
            relief="flat", bd=0, cursor="hand2",
            command=self._toggle_key_visibility, padx=10,
        )
        self._toggle_btn.pack(side="left", ipady=8)
        self._style_entry_border(self._toggle_btn)

        # Valid / invalid dot
        self._key_dot = tk.Label(row, text="●", font=("Segoe UI", 8), bg=BG_BASE)
        self._key_dot.pack(side="left", padx=(6, 0))
        self._update_key_dot()

        self._api_key_var.trace_add("write", lambda *_: self._update_key_dot())

        self._spacer(parent, 6)
        tk.Label(
            parent, text="Get a free key at  aistudio.google.com/apikey",
            font=FONT_SMALL, fg=TEXT_MUTED, bg=BG_BASE, anchor="w",
        ).pack(fill="x")

    def _build_mic_row(self, parent):
        section_label(parent, "Microphone").pack(fill="x")
        self._spacer(parent, 4)

        # Dropdown entries look like "[1]  Microphone (Realtek(R) Audio)"
        device_names = [f"[{i}]  {name}" for i, name in self.devices]
        if not device_names:
            device_names = ["No input devices found"]

        # Pre-select the saved mic, else the system default
        saved_mic = self.cfg.get("MIC_DEVICE", "")
        default_idx = 0
        for j, (i, name) in enumerate(self.devices):
            if saved_mic and saved_mic in name:
                default_idx = j
                break
            elif i == get_default_input_index() and not saved_mic:
                default_idx = j

        self._mic_var.set(device_names[default_idx] if device_names else "")

        self._mic_menu = tk.OptionMenu(parent, self._mic_var, *device_names)
        self._style_dropdown(self._mic_menu)
        self._mic_menu.pack(fill="x")

        self._spacer(parent, 4)
        tk.Label(
            parent, text="System default is pre-selected. Change only if needed.",
            font=FONT_SMALL, fg=TEXT_MUTED, bg=BG_BASE, anchor="w",
        ).pack(fill="x")

    def _build_hotkey_row(self, parent):
        section_label(parent, "Hotkey  (toggle recording)").pack(fill="x")
        self._spacer(parent, 4)

        row = styled_frame(parent)
        row.pack(fill="x")

        self._hotkey_entry = tk.Entry(
            row, textvariable=self._hotkey_var,
            font=FONT_MONO, bg=BG_INPUT, fg=ACCENT,
            insertbackground=ACCENT, relief="flat", bd=0,
        )
        self._hotkey_entry.pack(side="left", fill="x", expand=True, ipady=8)
        self._style_entry_border(self._hotkey_entry)

        self._spacer(parent, 4)
        tk.Label(
            parent, text="Examples:  ctrl+shift+space   ctrl+shift+v   f9   ctrl+alt+r",
            font=FONT_SMALL, fg=TEXT_MUTED, bg=BG_BASE, anchor="w",
        ).pack(fill="x")

    def _build_model_row(self, parent):
        section_label(parent, "Transcription Model").pack(fill="x")
        self._spacer(parent, 4)

        for val, display in MODELS:
            row = styled_frame(parent)
            row.pack(fill="x", pady=2)

            rb = tk.Radiobutton(
                row, variable=self._model_var, value=val,
                bg=BG_BASE, activebackground=BG_BASE, selectcolor=BG_BASE,
                fg=TEXT_SEC, activeforeground=ACCENT, font=FONT_LABEL,
                relief="flat", bd=0, cursor="hand2", indicatoron=True,
            )
            rb.pack(side="left")

            def on_select(v=val, r=rb):
                self._update_radio_colors()

            rb.config(command=on_select)

            tk.Label(
                row, text=display, font=FONT_MONO,
                fg=TEXT_PRI if val == self.cfg["MODEL"] else TEXT_SEC,
                bg=BG_BASE, anchor="w",
            ).pack(side="left", padx=4)

        self._update_radio_colors()

    # ── Actions ──────────────────────────────────────

    def _toggle_key_visibility(self):
        self._show_key = not self._show_key
        self._api_entry.config(show="" if self._show_key else "•")
        self._toggle_btn.config(text="Hide" if self._show_key else "Show")

    def _update_key_dot(self):
        key = self._api_key_var.get().strip()
        if len(key) > 10 and key != "your_api_key_here":
            self._key_dot.config(fg=GREEN)
        else:
            self._key_dot.config(fg=RED)

    def _test_mic(self):
        self._set_status("Recording 2 seconds...", AMBER)
        self._test_btn.config(state="disabled")

        def run():
            try:
                idx = self._selected_device_index()
                import sounddevice as sd
                import numpy as np
                rec = sd.rec(
                    int(2 * 16000), samplerate=16000,
                    channels=1, dtype="int16", device=idx,
                )
                sd.wait()
                rms = int(np.sqrt(np.mean(rec.astype(float) ** 2)))
                if rms < 50:
                    self.root.after(0, lambda: self._set_status(
                        f"Mic test done — very quiet (RMS={rms}). Check your mic level.", AMBER))
                else:
                    self.root.after(0, lambda: self._set_status(
                        f"Mic working  (RMS={rms}) — signal detected.", GREEN))
            except Exception as e:
                self.root.after(0, lambda: self._set_status(f"Mic error: {e}", RED))
            finally:
                self.root.after(0, lambda: self._test_btn.config(state="normal"))

        threading.Thread(target=run, daemon=True).start()

    def _save_only(self):
        self._save_cfg()
        self._set_status("Settings saved.", GREEN)

    def _launch(self):
        self._save_cfg()
        self._set_status("Launching VTT...", ACCENT)
        self._launch_btn.config(state="disabled")

        def run():
            try:
                subprocess.Popen(
                    [sys.executable, str(ROOT_DIR / "vtt.py")],
                    cwd=str(ROOT_DIR),
                )
                self.root.after(800, self.root.destroy)
            except Exception as e:
                self.root.after(0, lambda: self._set_status(f"Launch failed: {e}", RED))
                self.root.after(0, lambda: self._launch_btn.config(state="normal"))

        threading.Thread(target=run, daemon=True).start()

    # ── Config plumbing ──────────────────────────────

    def _save_cfg(self):
        cfg = {
            "GEMINI_API_KEY": self._api_key_var.get().strip(),
            "HOTKEY": self._hotkey_var.get().strip().lower(),
            "MODEL": self._model_var.get(),
            "MIC_DEVICE": self._selected_device_name(),
            "MIC_DEVICE_INDEX": str(self._selected_device_index()),
        }
        save_env(cfg)
        self.cfg.update(cfg)

    def _selected_device_index(self) -> int | None:
        val = self._mic_var.get()
        try:
            idx_str = val.split("]")[0].lstrip("[").strip()
            return int(idx_str)
        except Exception:
            return None

    def _selected_device_name(self) -> str:
        val = self._mic_var.get()
        try:
            return val.split("]", 1)[1].strip()
        except Exception:
            return ""

    def _set_status(self, msg: str, color: str = TEXT_SEC):
        self._status_var.set(msg)
        self._status_lbl.config(fg=color)

    def _update_radio_colors(self):
        pass

    # ── Styling helpers ──────────────────────────────

    def _spacer(self, parent, h: int):
        tk.Frame(parent, bg=BG_BASE, height=h).pack(fill="x")

    def _style_entry_border(self, widget):
        widget.config(
            highlightthickness=1,
            highlightbackground=BORDER,
            highlightcolor=ACCENT,
        )

    def _style_dropdown(self, menu):
        menu.config(
            bg=BG_INPUT, fg=TEXT_PRI,
            activebackground=BG_HOVER, activeforeground=ACCENT,
            relief="flat", bd=0, font=FONT_MONO,
            highlightthickness=1, highlightbackground=BORDER,
            highlightcolor=ACCENT, cursor="hand2",
            indicatoron=False, direction="below",
        )
        menu["menu"].config(
            bg=BG_INPUT, fg=TEXT_PRI,
            activebackground=BG_HOVER, activeforeground=ACCENT,
            font=FONT_MONO, relief="flat", bd=0,
        )

    def _mk_btn(self, parent, text, cmd, bg=BG_INPUT, fg=TEXT_PRI, width=12) -> tk.Button:
        btn = tk.Button(
            parent, text=text, command=cmd, font=FONT_BOLD,
            bg=bg, fg=fg,
            activebackground=ACCENT, activeforeground=BG_BASE,
            relief="flat", bd=0, cursor="hand2",
            width=width, padx=10, pady=8,
        )

        def on_enter(e):
            if btn["state"] != "disabled":
                btn.config(
                    bg=ACCENT if bg == ACCENT else BG_HOVER,
                    fg=BG_BASE if bg == ACCENT else TEXT_PRI,
                )

        def on_leave(e):
            if btn["state"] != "disabled":
                btn.config(bg=bg, fg=fg)

        btn.bind("<Enter>", on_enter)
        btn.bind("<Leave>", on_leave)
        return btn

    def run(self):
        self.root.mainloop()


if __name__ == "__main__":
    LauncherApp().run()
