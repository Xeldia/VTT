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

## Using it

- The VT logo floats bottom-center above the taskbar: see-through when idle, glowing while listening.
- Click the logo or press the hotkey to start, again to stop. The text is pasted at your cursor.
- The VTT window shows your words live as you speak and lets you change the hotkey (Change, then press the new combo). The choice is saved to `.env`.
- Closing the VTT window quits the app. Minimize it to keep VTT running.

## Build the exe

```powershell
venv\Scripts\pip install pyinstaller
venv\Scripts\python -m PyInstaller --noconfirm --clean --onefile --noconsole --name VTT --icon ui/logo.ico --add-data "ui/stt.html;ui" --add-data "ui/logo.png;ui" --exclude-module google --exclude-module grpc --exclude-module numpy --exclude-module sounddevice --exclude-module soundfile --exclude-module core.recorder --exclude-module core.transcriber vtt.py
```

The exe (`dist\VTT.exe`) is browser-engine only and reads an optional `.env` placed next to it.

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
