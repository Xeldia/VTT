# VTT — Voice to Text

Press a global hotkey, speak, press it again. The transcript is pasted at your cursor in any Windows app.

## Setup

```powershell
python -m venv venv
venv\Scripts\pip install python-dotenv numpy sounddevice soundfile pynput pyperclip pystray pillow google-generativeai
copy .env.example .env
venv\Scripts\python vtt.py
```

`launcher.py` opens a small settings window (hotkey, mic, Gemini key) and then starts `vtt.py`.

## Engines

Set `STT_ENGINE` in `.env`.

| Engine | Needs | Notes |
|---|---|---|
| `browser` (default) | Microsoft Edge or Google Chrome | Uses the Web Speech API. No API key. `vtt.py` opens a small app window that must stay open; allow the microphone once. Audio goes to the browser vendor's speech service. Firefox and Brave are not supported. |
| `gemini` | `GEMINI_API_KEY`, a microphone | Records locally, sends the WAV to Gemini. |

## Layout

- `vtt.py` — entry point, wires hotkey → engine → paste
- `launcher.py` — settings window
- `core/` — `hotkey`, `injector` (clipboard paste), `browser_stt`, `recorder`, `transcriber` (Gemini)
- `ui/` — `overlay` (floating pill), `tray`, `stt.html` (browser speech page)
