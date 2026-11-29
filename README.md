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

- The VT logo floats bottom-center above the taskbar: see-through when idle, glowing while listening. Drag it anywhere (it stays on screen and remembers its spot as `LOGO_POS` in `.env`); a plain click still starts/stops dictation. "Reset position" in the VTT window puts it back.
- Click the logo or press the hotkey (default `Ctrl+Shift+Space`) to start, again to stop.
- Your words are **typed into whatever field has the cursor, word for word while you talk**. If the recognizer revises a word, VTT backspaces and retypes just that part; the last, still-forming word is held back until the next one arrives. If the VTT window is in front, VTT first returns to the app you were using.
- Typing is sent as raw Unicode, so Caps Lock and the keyboard layout don't affect it. VTT won't type while a menu is open or while you're still holding the hotkey.
- It can't type into windows running as Administrator unless VTT is also run as Administrator (Windows blocks it).
- Pick a hotkey no other app owns. `Ctrl+Alt+Space` is the Claude desktop app's shortcut, so VTT's default avoids it.
- Theme: pick a preset, drag the rainbow slider for any color, or choose Rainbow to cycle through every color. It recolors the window, the floating logo and its glow, and the tray icon, live, and is saved as `THEME_COLOR` in `.env` (`#RRGGBB` or `rainbow`).
- The VTT window is styled like a macOS settings pane and animated with GSAP (bundled in `ui/gsap.min.js`; skipped if your OS asks for reduced motion).
- The VTT window shows your words live as you speak and lets you change the hotkey (Change, then press the new combo). The choice is saved to `.env`.
- Closing the VTT window quits the app. Minimize it to keep VTT running.

## Build the exe

```powershell
venv\Scripts\pip install pyinstaller
venv\Scripts\python -m PyInstaller --noconfirm --clean --onefile --noconsole --name VTT --icon ui/logo.ico --add-data "ui/stt.html;ui" --add-data "ui/logo.png;ui" --add-data "ui/gsap.min.js;ui" --exclude-module google --exclude-module grpc --exclude-module numpy --exclude-module sounddevice --exclude-module soundfile --exclude-module core.recorder --exclude-module core.transcriber vtt.py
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
