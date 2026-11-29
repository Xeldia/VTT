"""
VTT — Browser speech-to-text engine
Uses the browser's built-in Web Speech API (Chrome / Edge) for transcription.

How it works:
  1. A tiny local HTTP server serves ui/stt.html on 127.0.0.1.
  2. A browser app window opens that page. The page keeps a Server-Sent
     Events stream open to receive "start" / "stop" commands.
  3. On "stop" the page POSTs the transcript back to /result.

No API key is needed. Note: Chrome sends the audio to Google's speech
service, Edge to Microsoft's. Firefox and Brave do not support the API.
"""

import json
import os
import queue
import shutil
import subprocess
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PAGE_PATH = Path(__file__).resolve().parent.parent / "ui" / "stt.html"
LOGO_PATH = PAGE_PATH.parent / "logo.png"

# Static files the page loads: URL path -> (file, content type)
ASSETS = {
    "/logo.png": (LOGO_PATH, "image/png"),
    "/gsap.min.js": (PAGE_PATH.parent / "gsap.min.js", "application/javascript; charset=utf-8"),
}

_BROWSER_CANDIDATES = [
    r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe",
    r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe",
    r"%ProgramFiles%\Google\Chrome\Application\chrome.exe",
    r"%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe",
    r"%LocalAppData%\Google\Chrome\Application\chrome.exe",
]


class _QuietServer(ThreadingHTTPServer):
    """A page that closes mid-request is normal here; don't print a traceback for it."""

    def handle_error(self, request, client_address):
        if not isinstance(sys.exc_info()[1], ConnectionError):
            super().handle_error(request, client_address)


def _find_browser() -> str | None:
    for raw in _BROWSER_CANDIDATES:
        path = os.path.expandvars(raw)
        if os.path.isfile(path):
            return path
    return shutil.which("msedge") or shutil.which("chrome")


class BrowserSTT:
    """
    Same shape as any VTT engine:
        engine.start()        # begin listening
        text = engine.stop()  # stop listening, return the transcript
    """

    def __init__(self, port: int = 8765, lang: str = "en-US"):
        self.port = port
        self.lang = lang
        self.is_recording = False
        self._clients: list[queue.Queue] = []
        self._clients_lock = threading.Lock()
        self._result_q: queue.Queue = queue.Queue()
        self._server: ThreadingHTTPServer | None = None
        self._browser_proc = None

        # Shown in the page; kept in sync by vtt.py when it changes
        self.hotkey = "ctrl+shift+space"
        self.theme = "#FFD928"
        # on_command(dict) -> dict, called when the page sends a command (e.g. change hotkey)
        self.on_command = None
        # on_live(final, interim, done), called as the page's transcript changes
        self.on_live = None
        # on_closed(), called when the page has been closed (and did not come back)
        self.on_closed = None
        self._ever_connected = False
        self._close_timer: threading.Timer | None = None

    # ── Public API ───────────────────────────────────

    @property
    def connected(self) -> bool:
        with self._clients_lock:
            return bool(self._clients)

    def serve(self):
        """Start the local server in a background thread."""
        self._server = _QuietServer(("127.0.0.1", self.port), self._make_handler())
        self._server.daemon_threads = True
        threading.Thread(target=self._server.serve_forever, daemon=True).start()

    def open_browser(self):
        """Open the listener page in an app-style window (Edge/Chrome), else the default browser."""
        url = f"http://127.0.0.1:{self.port}/"
        exe = _find_browser()
        if exe:
            self._browser_proc = subprocess.Popen(
                [exe, f"--app={url}", "--window-size=540,625", "--window-position=40,40"],
            )
        else:
            webbrowser.open(url)

    def wait_connected(self, timeout: float = 8.0) -> bool:
        deadline = timeout
        step = 0.1
        while deadline > 0:
            if self.connected:
                return True
            threading.Event().wait(step)
            deadline -= step
        return self.connected

    def start(self):
        if self.is_recording:
            return
        if not self.connected:
            raise RuntimeError("Speech page is not open (no browser connected).")
        # Drop any stale result from a previous session
        while not self._result_q.empty():
            self._result_q.get_nowait()
        self.is_recording = True
        self._broadcast({"cmd": "start", "lang": self.lang})

    def stop(self, timeout: float = 8.0) -> str:
        if not self.is_recording:
            return ""
        self.is_recording = False
        self._broadcast({"cmd": "stop"})
        try:
            result = self._result_q.get(timeout=timeout)
        except queue.Empty:
            raise RuntimeError("Browser did not return a transcript in time.")
        if result.get("error") and not result.get("text"):
            raise RuntimeError(f"Speech recognition error: {result['error']}")
        return (result.get("text") or "").strip()

    def shutdown(self):
        if self._server:
            self._server.shutdown()

    def _client_added(self, q: queue.Queue):
        with self._clients_lock:
            self._clients.append(q)
            self._ever_connected = True
            if self._close_timer:
                self._close_timer.cancel()
                self._close_timer = None

    def _client_removed(self, q: queue.Queue):
        with self._clients_lock:
            if q in self._clients:
                self._clients.remove(q)
            # A page reload reconnects within a second or two (EventSource retries after ~3s); only a page that
            # stays gone counts as closed.
            if not self._clients and self._ever_connected and self.on_closed:
                self._close_timer = threading.Timer(5.0, self._fire_closed)
                self._close_timer.daemon = True
                self._close_timer.start()

    def _fire_closed(self):
        if not self.connected and self.on_closed:
            self.on_closed()

    # ── Internals ────────────────────────────────────

    def _broadcast(self, message: dict):
        payload = json.dumps(message)
        with self._clients_lock:
            for q in self._clients:
                q.put(payload)

    def _make_handler(self):
        engine = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):  # keep the console quiet
                pass

            def _send(self, code: int, body: bytes, ctype: str = "text/plain; charset=utf-8"):
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                if self.path in ("/", "/index.html"):
                    html = (
                        PAGE_PATH.read_text(encoding="utf-8")
                        .replace("__LANG__", engine.lang)
                        .replace("__HOTKEY__", engine.hotkey)
                        .replace("__THEME_RAW__", engine.theme)  # '#RRGGBB' or 'rainbow'
                        .replace("__THEME__", engine.theme if engine.theme.startswith("#") else "#FFD928")
                    )
                    self._send(200, html.encode("utf-8"), "text/html; charset=utf-8")
                elif self.path in ASSETS and ASSETS[self.path][0].is_file():
                    asset, ctype = ASSETS[self.path]
                    self._send(200, asset.read_bytes(), ctype)
                elif self.path == "/events":
                    self._stream_events()
                else:
                    self._send(404, b"not found")

            def do_POST(self):
                if self.path not in ("/result", "/cmd", "/live"):
                    self._send(404, b"not found")
                    return
                length = int(self.headers.get("Content-Length") or 0)
                try:
                    data = json.loads(self.rfile.read(length) or b"{}")
                except json.JSONDecodeError:
                    self._send(400, b"bad json")
                    return

                if self.path == "/live":
                    if engine.on_live:
                        engine.on_live(data.get("final", ""), data.get("interim", ""), bool(data.get("done")))
                    self._send(204, b"")
                    return

                if self.path == "/result":
                    engine._result_q.put({"text": data.get("text", ""), "error": data.get("error", "")})
                    self._send(204, b"")
                    return

                # /cmd: page asks VTT to do something (e.g. change the hotkey)
                try:
                    reply = engine.on_command(data) if engine.on_command else {"ok": False, "error": "not supported"}
                except Exception as exc:
                    reply = {"ok": False, "error": str(exc)}
                self._send(200, json.dumps(reply).encode("utf-8"), "application/json")

            def _stream_events(self):
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Connection", "keep-alive")
                self.end_headers()

                q: queue.Queue = queue.Queue()
                engine._client_added(q)
                try:
                    self.wfile.write(b": hello\n\n")
                    self.wfile.flush()
                    while True:
                        try:
                            msg = q.get(timeout=2)
                            self.wfile.write(f"data: {msg}\n\n".encode("utf-8"))
                        except queue.Empty:
                            self.wfile.write(b": ping\n\n")  # keep-alive
                        self.wfile.flush()
                except OSError:  # page closed (BrokenPipe / ConnectionReset are OSErrors)
                    pass
                finally:
                    engine._client_removed(q)

        return Handler
