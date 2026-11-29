# VTT — Voice to Text

Press a hotkey, talk, and your words are typed into whatever text field has the cursor — in any Windows app, word for word while you speak.

<p align="center"><img src="docs/window.png" alt="The VTT window: live transcript, hotkey, accent color picker and floating-logo controls" width="420"></p>

## Features

- **Types as you talk.** Words appear in the active field live, not after you stop. If the recognizer revises a word, VTT backspaces and retypes just that part.
- **Works in any app.** Browsers, editors, chat apps, terminals. If the VTT window is in front, VTT hands focus back to the app you were using first.
- **No API key needed.** The default engine is the speech recognition built into Microsoft Edge / Google Chrome.
- **Floating logo.** A small VT logo sits above the taskbar: see-through when idle, glowing while you dictate. Click it or press the hotkey to start and stop. Drag it anywhere.
- **Themes.** Preset colors, a rainbow slider for any color, or a Rainbow mode that cycles through every color. It recolors the window, the logo and its glow, and the tray icon.
- **Rebindable hotkey.** Change it from the VTT window; no config editing.

## Requirements

- Windows 10 or 11
- Microsoft Edge or Google Chrome (for the default engine). Firefox and Brave don't support the speech API VTT uses.
- A microphone
- Python 3.10+ only if you run from source

## Quick start

### Run from source

```powershell
python -m venv venv
venv\Scripts\pip install python-dotenv pynput pyperclip pystray pillow
copy .env.example .env
venv\Scripts\python vtt.py
```

1. A small **VTT — Speech** window opens in Edge/Chrome. Keep it open (minimizing is fine). Allow the microphone the first time it asks.
2. Click into any text field in any app.
3. Press **Ctrl+Shift+Space** (or click the floating logo), talk, and press it again to stop.

### Run the exe

Build it once (see [Build the exe](#build-the-exe)), then double-click `dist\VTT.exe`. It needs no Python. It reads an optional `.env` placed next to it.

## Using VTT

| You do | What happens |
|---|---|
| Press the hotkey / click the logo | Starts listening; the logo glows and your words are typed as you speak |
| Press it again | Stops, types the last held-back word, and the logo fades back |
| Drag the logo | Moves it (it stays on screen and remembers where you left it) |
| Close the VTT window | Quits VTT, including the floating logo |
| Tray icon → Quit | Quits VTT |

**In the VTT window** you can watch the live transcript, change the hotkey (**Change**, then press the new combo), pick the accent color, and **Reset position** for the floating logo.

**How the typing behaves**

- The last, still-forming word is held back until the next one arrives, so you'll see text about one word behind your voice. That keeps corrections rare.
- Text is typed as raw Unicode, so Caps Lock and your keyboard layout don't change what comes out.
- VTT won't type while a menu is open, or while you're still holding the hotkey.
- If you switch to another window mid-sentence, typing continues there and never backspaces into the old one.

## Settings

Settings live in `.env` (copy `.env.example`). Most are also changeable from the VTT window, which saves them for you.

| Key | Default | Meaning |
|---|---|---|
| `STT_ENGINE` | `browser` | `browser` or `gemini` — see [Speech engines](#speech-engines) |
| `HOTKEY` | `ctrl+shift+space` | Global toggle. Modifiers: `ctrl`, `alt`, `shift`; keys: letters, digits, `space`, `f1`–`f12` |
| `THEME_COLOR` | `#FFD928` | Accent color as `#RRGGBB`, or `rainbow` |
| `LOGO_POS` | *(bottom center)* | Where you dragged the logo, as `x,y`. Clear it, or use **Reset position**, to go back |
| `STT_LANG` | `en-US` | Recognition language for the browser engine (e.g. `en-GB`, `es-ES`) |
| `STT_PORT` | `8765` | Local port for the speech window (127.0.0.1 only) |
| `GEMINI_API_KEY`, `MODEL`, `MIC_DEVICE`, `MIC_DEVICE_INDEX` | | Gemini engine only |

> `.env` is gitignored. It can hold your API key, so never commit it.

## Speech engines

| Engine | Needs | Notes |
|---|---|---|
| `browser` (default) | Edge or Chrome | Web Speech API, live typing, no key. The speech window must stay open. |
| `gemini` | `GEMINI_API_KEY`, a mic, and `pip install numpy sounddevice soundfile google-generativeai` | Records locally, then transcribes in one go and pastes at the end (no live typing). Its default model may be retired; I haven't re-tested it recently. `launcher.py` is a settings window for this engine. |

## How it works

```
 hotkey / logo click ──▶ vtt.py ──▶ speech window (Edge/Chrome, Web Speech API)
                                          │  interim + final text
                                          ▼
                         local server on 127.0.0.1  ──▶  LiveTyper ──▶ the app you're typing in
```

`vtt.py` starts a tiny local HTTP server and opens the speech page in an Edge/Chrome app window. The hotkey tells the page to start or stop over Server-Sent Events. The page streams the recognizer's transcript back, and `LiveTyper` diffs it against what's already typed, backspacing only what changed.

## Troubleshooting

| Problem | Fix |
|---|---|
| Hotkey does something else, or typing lands in the wrong app | Another app owns that combo. `Ctrl+Alt+Space` is the Claude desktop app's shortcut. Pick a different one with **Change**. |
| Nothing is typed | The target window may be running as Administrator (Windows blocks typing into it unless VTT is also run as Administrator), or a menu is open there. |
| "Mic blocked" | Allow microphone access for the VTT window (Edge/Chrome → site settings for `127.0.0.1`). |
| "Unsupported browser" | Use Microsoft Edge or Google Chrome. |
| VTT quit when I closed the window | By design. Minimize the window instead. |
| Logo is missing or in the way | Drag it, or **Reset position** in the VTT window. |
| Port already in use | Another VTT is running, or change `STT_PORT`. |

## Privacy

With the browser engine, your audio is processed by the browser vendor's speech service (Google for Chrome, Microsoft for Edge). VTT itself keeps nothing and sends nothing elsewhere. The speech window is served only on `127.0.0.1`. With the Gemini engine, audio is sent to Google's Gemini API.

## Project layout

```
vtt.py              entry point: wires hotkey → engine → typing, theme, logo position
launcher.py         settings window for the Gemini engine
core/
  browser_stt.py    local server + Edge/Chrome speech engine
  live_typer.py     types the transcript live, correcting revisions
  focus.py          remembers your last app, restores focus, waits for hotkey release
  hotkey.py         global hotkey listener
  injector.py       one-shot clipboard paste (used by the Gemini engine)
  recorder.py       microphone recording (Gemini engine)
  transcriber.py    Gemini transcription (Gemini engine)
ui/
  overlay.py        the floating, draggable, glowing logo
  tray.py           system tray icon
  stt.html          the VTT window (macOS-style, GSAP-animated)
  gsap.min.js       GSAP, bundled so the window works offline
  logo.png / .ico   the VT logo
```

## Build the exe

```powershell
venv\Scripts\pip install pyinstaller
venv\Scripts\python -m PyInstaller --noconfirm --clean --onefile --noconsole --name VTT --icon ui/logo.ico --add-data "ui/stt.html;ui" --add-data "ui/logo.png;ui" --add-data "ui/gsap.min.js;ui" --exclude-module google --exclude-module grpc --exclude-module numpy --exclude-module sounddevice --exclude-module soundfile --exclude-module core.recorder --exclude-module core.transcriber vtt.py
```

The result is `dist\VTT.exe` (about 15 MB). It's browser-engine only; the Gemini packages are left out to keep it small. `dist/` and `build/` are gitignored.
