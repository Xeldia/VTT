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
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PAGE_PATH = Path(__file__).resolve().parent.parent / "ui" / "stt.html"

_BROWSER_CANDIDATES = [
    r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe",
    r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe",
    r"%ProgramFiles%\Google\Chrome\Application\chrome.exe",
    r"%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe",
    r"%LocalAppData%\Google\Chrome\Application\chrome.exe",
]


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

    # ── Public API ───────────────────────────────────

    @property
    def connected(self) -> bool:
        with self._clients_lock:
            return bool(self._clients)

    def serve(self):
        """Start the local server in a background thread."""
        self._server = ThreadingHTTPServer(("127.0.0.1", self.port), self._make_handler())
        self._server.daemon_threads = True
        threading.Thread(target=self._server.serve_forever, daemon=True).start()

    def open_browser(self):
        """Open the listener page in an app-style window (Edge/Chrome), else the default browser."""
        url = f"http://127.0.0.1:{self.port}/"
        exe = _find_browser()
        if exe:
            self._browser_proc = subprocess.Popen(
                [exe, f"--app={url}", "--window-size=380,200", "--window-position=40,40"],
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
                    html = PAGE_PATH.read_text(encoding="utf-8").replace("__LANG__", engine.lang)
                    self._send(200, html.encode("utf-8"), "text/html; charset=utf-8")
                elif self.path == "/events":
                    self._stream_events()
                else:
                    self._send(404, b"not found")

            def do_POST(self):
                if self.path != "/result":
                    self._send(404, b"not found")
                    return
                length = int(self.headers.get("Content-Length") or 0)
                try:
                    data = json.loads(self.rfile.read(length) or b"{}")
                except json.JSONDecodeError:
                    self._send(400, b"bad json")
                    return
                engine._result_q.put({"text": data.get("text", ""), "error": data.get("error", "")})
                self._send(204, b"")

            def _stream_events(self):
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Connection", "keep-alive")
                self.end_headers()

                q: queue.Queue = queue.Queue()
                with engine._clients_lock:
                    engine._clients.append(q)
                try:
                    self.wfile.write(b": hello\n\n")
                    self.wfile.flush()
                    while True:
                        try:
                            msg = q.get(timeout=10)
                            self.wfile.write(f"data: {msg}\n\n".encode("utf-8"))
                        except queue.Empty:
                            self.wfile.write(b": ping\n\n")  # keep-alive
                        self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError, OSError):
                    pass
                finally:
                    with engine._clients_lock:
                        if q in engine._clients:
                            engine._clients.remove(q)

        return Handler
