"""
VTT — Voice to Text
Press the hotkey to start recording, press it again to stop.
The speech is transcribed and pasted at the cursor.

Engines (set STT_ENGINE in .env):
  browser  (default) Browser Web Speech API via Edge/Chrome. No API key.
  gemini             Records the mic and transcribes with Gemini (needs GEMINI_API_KEY).

Run directly, or via launcher.py (which lets you configure .env first).
"""

import os
import re
import sys
import threading
from pathlib import Path

from dotenv import load_dotenv

# When packaged as an exe, look for .env next to the exe, not in the temp unpack dir.
ROOT_DIR = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).parent
load_dotenv(ROOT_DIR / ".env", override=True)

from core import focus
from core.hotkey import HotkeyListener
from core.injector import inject_text
from core.live_typer import LiveTyper
from ui.overlay import GlaidoOverlay
from ui.tray import TrayIcon

HOTKEY = os.environ.get("HOTKEY", "ctrl+shift+space")
ENGINE = os.environ.get("STT_ENGINE", "browser").strip().lower()
MODEL = os.environ.get("MODEL", "gemini-2.0-flash")
STT_LANG = os.environ.get("STT_LANG", "en-US")
STT_PORT = int(os.environ.get("STT_PORT", "8765"))
def _parse_pos(raw: str):
    """'123,456' -> (123, 456); anything else -> None (use the default spot)."""
    m = re.fullmatch(r"\s*(-?\d+)\s*,\s*(-?\d+)\s*", raw or "")
    return (int(m[1]), int(m[2])) if m else None


LOGO_POS = _parse_pos(os.environ.get("LOGO_POS", ""))   # where you last dragged the floating logo

_THEME_RE = r"#[0-9a-fA-F]{6}|rainbow"
THEME = os.environ.get("THEME_COLOR", "#FFD928")   # '#RRGGBB' or 'rainbow' (accent for logo, glow, window)
if not re.fullmatch(_THEME_RE, THEME):
    THEME = "#FFD928"


class GeminiEngine:
    """Record from the mic, then transcribe the WAV with Gemini."""

    def __init__(self):
        from core.recorder import Recorder
        from core.transcriber import transcribe

        self._recorder = Recorder()
        self._transcribe = transcribe

    @property
    def is_recording(self) -> bool:
        return self._recorder.is_recording

    def start(self):
        self._recorder.start()

    def stop(self) -> str:
        wav_bytes = self._recorder.stop()
        if not wav_bytes:
            return ""
        return self._transcribe(wav_bytes, model_id=MODEL)


def _make_engine():
    if ENGINE == "gemini":
        return GeminiEngine()

    from core.browser_stt import BrowserSTT

    engine = BrowserSTT(port=STT_PORT, lang=STT_LANG)
    engine.hotkey = HOTKEY
    engine.theme = THEME
    engine.serve()
    engine.open_browser()
    return engine


engine = _make_engine()
overlay = GlaidoOverlay(
    on_click=lambda: _on_hotkey(),
    accent=THEME,
    pos=LOGO_POS,
    on_move=lambda x, y: _save_logo_pos(x, y),
)
tray = TrayIcon(on_quit=lambda: _quit())
tray.set_theme(THEME if THEME.startswith("#") else "#FFD928")
# Types the transcript into the active field word for word while you talk.
typer = LiveTyper()

# Serialises hotkey presses so a stop and a start cannot interleave.
_toggle_lock = threading.Lock()
_busy = False


def _quit():
    hotkey.stop()
    overlay.destroy()


def _set_status(state: str, tray_state: str):
    overlay.set_state(state)
    tray.set_status(tray_state)


def _on_hotkey():
    """Toggle: idle → listening → transcribing → idle."""
    global _busy
    with _toggle_lock:
        if _busy:
            return

        if not engine.is_recording:
            try:
                if ENGINE != "gemini" and not engine.connected:
                    # Page was closed: reopen it and wait for it to connect.
                    engine.open_browser()
                    engine.wait_connected()
                typer.reset()
                engine.start()
            except Exception as exc:
                print(f"[VTT] Could not start listening: {exc}", file=sys.stderr)
                _set_status("error", "error")
                return
            _set_status("listening", "recording")
            return

        _busy = True

    try:
        _set_status("processing", "processing")
        text = engine.stop()
        typer.flush()

        if typer.active:
            # Already typed live while you were talking.
            _set_status("done" if text else "idle", "success" if text else "idle")
            return

        if not text or text == "[inaudible]":
            _set_status("idle", "idle")
            return

        # Engines that only produce text at the end (Gemini) paste it in one go.
        inject_text(text)
        _set_status("done", "success")
    except Exception as exc:
        print(f"[VTT] Transcription failed: {exc}", file=sys.stderr)
        _set_status("error", "error")
    finally:
        _busy = False


hotkey = HotkeyListener(HOTKEY, _on_hotkey)


def _save_setting(key: str, value: str):
    """Persist a setting to .env so it survives a restart."""
    from dotenv import set_key

    env_file = ROOT_DIR / ".env"
    env_file.touch(exist_ok=True)
    set_key(str(env_file), key, value)


def _save_hotkey(value: str):
    _save_setting("HOTKEY", value)


def _save_logo_pos(x, y):
    """Remember where the floating logo was dropped ((None, None) = back to the default spot)."""
    try:
        _save_setting("LOGO_POS", "" if x is None else f"{x},{y}")
    except OSError:
        pass   # position just won't survive a restart


def _change_theme(value: str) -> dict:
    """Recolour the logo, glow and tray icon live, and remember the choice."""
    global THEME

    value = value.strip()
    if not re.fullmatch(_THEME_RE, value):
        return {"ok": False, "error": "Colour must look like #RRGGBB, or 'rainbow'."}

    THEME = value.upper() if value.startswith("#") else value
    overlay.set_theme(THEME)
    tray.set_theme(THEME if THEME.startswith("#") else "#FFD928")
    engine.theme = THEME
    try:
        _save_setting("THEME_COLOR", THEME)
    except OSError as exc:
        return {"ok": True, "theme": THEME, "error": f"Changed, but could not save to .env: {exc}"}
    return {"ok": True, "theme": THEME}


def _change_hotkey(value: str) -> dict:
    """Swap the global hotkey live. Returns the reply sent back to the page."""
    global hotkey, HOTKEY

    parts = [p.strip() for p in value.lower().split("+") if p.strip()]
    if not parts:
        return {"ok": False, "error": "No keys received."}

    combo = "+".join(parts)
    candidate = HotkeyListener(combo, _on_hotkey)
    if len(candidate._target) != len(parts):
        return {"ok": False, "error": "One of those keys isn't supported."}

    hotkey.stop()
    candidate.start()
    hotkey = candidate
    HOTKEY = combo
    engine.hotkey = combo
    try:
        _save_hotkey(combo)
    except OSError as exc:
        return {"ok": True, "hotkey": combo, "error": f"Changed, but could not save to .env: {exc}"}
    return {"ok": True, "hotkey": combo}


def _on_stt_command(cmd: dict) -> dict:
    """Commands from the VTT window."""
    kind = cmd.get("type")
    if kind == "capture":
        # While the window is capturing a new hotkey, don't let keypresses trigger recording.
        hotkey.paused = bool(cmd.get("on"))
        return {"ok": True}
    if kind == "hotkey":
        return _change_hotkey(str(cmd.get("value", "")))
    if kind == "theme":
        return _change_theme(str(cmd.get("value", "")))
    if kind == "logo_reset":
        overlay.reset_position()
        return {"ok": True}
    return {"ok": False, "error": "Unknown command."}


if ENGINE != "gemini":
    engine.on_command = _on_stt_command
    engine.on_live = typer.update
    # Closing the VTT window quits the app (the floating logo goes with it).
    engine.on_closed = _quit


def main():
    print(f"[VTT] Ready. Engine: {ENGINE}  Hotkey: {HOTKEY}")
    hotkey.start()
    focus.start_tracking()
    threading.Thread(target=tray.start, daemon=True).start()
    # Tk must own the main thread.
    overlay.run()


if __name__ == "__main__":
    main()
