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
import sys
import threading
from pathlib import Path

from dotenv import load_dotenv

ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / ".env", override=True)

from core.hotkey import HotkeyListener
from core.injector import inject_text
from ui.overlay import GlaidoOverlay
from ui.tray import TrayIcon

HOTKEY = os.environ.get("HOTKEY", "ctrl+alt+space")
ENGINE = os.environ.get("STT_ENGINE", "browser").strip().lower()
MODEL = os.environ.get("MODEL", "gemini-2.0-flash")
STT_LANG = os.environ.get("STT_LANG", "en-US")
STT_PORT = int(os.environ.get("STT_PORT", "8765"))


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
    engine.serve()
    engine.open_browser()
    return engine


engine = _make_engine()
overlay = GlaidoOverlay(on_click=lambda: _on_hotkey())
tray = TrayIcon(on_quit=lambda: _quit())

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

        if not text or text == "[inaudible]":
            _set_status("idle", "idle")
            return

        inject_text(text)
        _set_status("done", "success")
    except Exception as exc:
        print(f"[VTT] Transcription failed: {exc}", file=sys.stderr)
        _set_status("error", "error")
    finally:
        _busy = False


hotkey = HotkeyListener(HOTKEY, _on_hotkey)


def main():
    print(f"[VTT] Ready. Engine: {ENGINE}  Hotkey: {HOTKEY}")
    hotkey.start()
    threading.Thread(target=tray.start, daemon=True).start()
    # Tk must own the main thread.
    overlay.run()


if __name__ == "__main__":
    main()
