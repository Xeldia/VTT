"""
VTT — System tray icon
Shows a small icon in the Windows taskbar tray with status and quit option.
"""

import threading
from PIL import Image, ImageDraw, ImageFont
import pystray


def _make_icon(color: str = "#8b5cf6", label: str = "V") -> Image.Image:
    size = 64
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Filled circle
    draw.ellipse([2, 2, size - 2, size - 2], fill=color)

    # Centered label
    try:
        font = ImageFont.truetype("arial.ttf", 30)
    except Exception:
        font = ImageFont.load_default()

    bbox = draw.textbbox((0, 0), label, font=font)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    draw.text(((size - tw) / 2, (size - th) / 2 - 2), label, fill="white", font=font)
    return img


ICONS = {
    "idle": _make_icon("#8b5cf6", "V"),
    "recording": _make_icon("#ef4444", "●"),
    "processing": _make_icon("#f59e0b", "…"),
    "success": _make_icon("#22c55e", "✓"),
    "error": _make_icon("#ef4444", "!"),
}

STATUS_LABELS = {
    "idle": "VTT — Ready (hotkey to record)",
    "recording": "VTT — Recording... (press hotkey to stop)",
    "processing": "VTT — Transcribing...",
    "success": "VTT — Done!",
    "error": "VTT — Error (see console)",
}


class TrayIcon:
    def __init__(self, on_quit):
        self._on_quit = on_quit
        self._tray = None
        self._status = "idle"

    def start(self):
        menu = pystray.Menu(
            pystray.MenuItem("VTT — Voice to Text", None, enabled=False),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Status: Ready", self._noop, enabled=False),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Quit", self._quit),
        )
        self._tray = pystray.Icon(
            name="VTT",
            icon=ICONS["idle"],
            title=STATUS_LABELS["idle"],
            menu=menu,
        )
        self._tray.run()

    def set_status(self, status: str):
        self._status = status
        if self._tray:
            try:
                self._tray.icon = ICONS.get(status, ICONS["idle"])
                self._tray.title = STATUS_LABELS.get(status, "VTT")
            except Exception:
                pass

    def _quit(self, icon, item):
        icon.stop()
        self._on_quit()

    def _noop(self):
        pass
