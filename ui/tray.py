"""
VTT — System tray icon
Shows a small icon in the Windows taskbar tray with status and quit option.
"""

import threading
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
import pystray

LOGO_PATH = Path(__file__).resolve().parent / "logo.png"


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


def _logo_icon(color: str) -> Image.Image:
    """The VT logo tinted with the theme colour (falls back to a plain letter badge)."""
    try:
        logo = Image.open(LOGO_PATH).convert("RGBA")
    except Exception:
        return _make_icon(color, "V")
    logo.thumbnail((60, 60))
    rgb = tuple(int(color.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4))
    tinted = Image.new("RGBA", logo.size, rgb + (255,))
    tinted.putalpha(logo.getchannel("A"))
    icon = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    icon.alpha_composite(tinted, ((64 - tinted.width) // 2, (64 - tinted.height) // 2))
    return icon


ICONS = {
    "idle": _logo_icon("#FFD928"),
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

    def set_theme(self, color: str):
        """Recolour the idle tray icon with the theme colour."""
        ICONS["idle"] = _logo_icon(color)
        if self._tray and self._status == "idle":
            self._tray.icon = ICONS["idle"]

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
