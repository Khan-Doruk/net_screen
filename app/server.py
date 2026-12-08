"""Local web server for the NetScreen window: the page plus a small JSON API.

Runs on 127.0.0.1 only, so nothing is reachable from the network.
"""

import json
import os
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote

from pcap import PcapError, find_hotspot_interface, list_interfaces
from sources import LiveSource, ReplaySource

UI_DIR = Path(__file__).resolve().parent / "ui"
STATIC_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".ico": "image/x-icon",
    ".woff2": "font/woff2",
    ".woff": "font/woff",
    ".json": "application/json",
}


def settings_path():
    base = os.environ.get("APPDATA") or os.path.join(Path.home(), ".config")
    return Path(base) / "NetScreen" / "settings.json"


class App:
    """Glue between the engine, the packet source and the page."""

    def __init__(self, engine, replay_dirs):
        self.engine = engine
        self.replay_dirs = [Path(d) for d in replay_dirs]
        self.source = None
        self.lock = threading.Lock()
        self._load_settings()

    def _load_settings(self):
        try:
            s = json.loads(settings_path().read_text())
        except Exception:
            s = {}
        self.engine.set_limits(s.get("limits", {}))
        for ip, name in s.get("names", {}).items():
            self.engine.rename(ip, name)

    def save_settings(self):
        p = settings_path()
        try:
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(json.dumps({"limits": self.engine.limits, "names": self.engine.names}, indent=2))
        except OSError:
            pass

    def replays(self):
        files = []
        for d in self.replay_dirs:
            if d.is_dir():
                files += [p for p in d.iterdir() if p.suffix in (".pcap", ".pcapng")]
        return [{"path": str(p), "name": p.name, "mb": round(p.stat().st_size / 1e6, 1)} for p in sorted(files)]

    def interfaces(self):
        try:
            devs = list_interfaces()
            hotspot = find_hotspot_interface(self.engine.gateway)
            return {"interfaces": devs, "hotspot": hotspot["name"] if hotspot else None, "error": None}
        except PcapError as e:
            return {"interfaces": [], "hotspot": None, "error": str(e)}

    def start_live(self, iface=None):
        if not iface:
            hotspot = find_hotspot_interface(self.engine.gateway)
            if hotspot is None:
                raise PcapError("No hotspot found. Turn on Mobile hotspot (Settings > Network & internet) and try again.")
            iface, label = hotspot["name"], hotspot["description"] or hotspot["name"]
        else:
            label = self._describe(iface)
        self._start(LiveSource(self.engine, iface, label=label))

    @staticmethod
    def _describe(iface):
        """'Microsoft Wi-Fi Direct Virtual Adapter #2' instead of \\Device\\NPF_{...}."""
        try:
            for dev in list_interfaces():
                if dev["name"] == iface:
                    return dev["description"] or iface
        except PcapError:
            pass
        return iface

    def start_replay(self, path, speed=1.0):
        allowed = {r["path"] for r in self.replays()}
        if str(path) not in allowed and not Path(path).is_file():
            raise FileNotFoundError(path)
        self._start(ReplaySource(self.engine, path, speed=speed))

    def _start(self, source):
        with self.lock:
            self.stop()
            self.engine.reset()
            self.source = source
            source.start()

    def stop(self):
        if self.source is not None:
            self.source.stop()
            self.source.join(timeout=3)
            # stopping a demo leaves it: its phones go away and a reload does not bring it back
            if isinstance(self.source, ReplaySource):
                self.engine.reset()
                self.source = None

    def state(self):
        s = self.engine.state()
        s["source"] = self.source.info() if self.source else None
        return s


def make_handler(app):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _json(self, obj, code=200):
            body = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _body(self):
            n = int(self.headers.get("Content-Length") or 0)
            return json.loads(self.rfile.read(n) or b"{}")

        def _static(self, rel):
            """A file of the built page (app/ui, written by `npm run build` in app/web)."""
            root = UI_DIR.resolve()
            path = (root / rel).resolve()
            if root not in path.parents or not path.is_file():  # nothing outside app/ui is served
                return self._json({"error": "not found"}, 404)
            body = path.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", STATIC_TYPES.get(path.suffix.lower(), "application/octet-stream"))
            # file names under assets/ carry a content hash, so they can be cached; the page itself cannot
            self.send_header("Cache-Control", "max-age=31536000, immutable" if rel.startswith("assets/") else "no-cache")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            route = self.path.split("?", 1)[0]
            if route in ("/", "/index.html"):
                self._static("index.html")
            elif not route.startswith("/api/"):
                self._static(unquote(route.lstrip("/")))
            elif route == "/api/state":
                self._json(app.state())
            elif self.path == "/api/interfaces":
                self._json(app.interfaces())
            elif self.path == "/api/replays":
                self._json(app.replays())
            else:
                self._json({"error": "not found"}, 404)

        def do_POST(self):
            try:
                body = self._body()
                if self.path == "/api/live":
                    app.start_live(body.get("iface"))
                elif self.path == "/api/replay":
                    app.start_replay(body["path"], float(body.get("speed", 1)))
                elif self.path == "/api/stop":
                    app.stop()
                elif self.path == "/api/limits":
                    app.engine.set_limits(body.get("limits", {}))
                    app.save_settings()
                elif self.path == "/api/rename":
                    app.engine.rename(body["ip"], body["name"].strip() or body["ip"])
                    app.save_settings()
                elif self.path == "/api/reset-clocks":
                    app.engine.reset_clocks()
                else:
                    return self._json({"error": "not found"}, 404)
                self._json({"ok": True})
            except Exception as e:
                self._json({"ok": False, "error": str(e)}, 400)

    return Handler


class Server(ThreadingHTTPServer):
    daemon_threads = True
    # On Windows SO_REUSEADDR lets a second NetScreen bind the same port without an error.
    # Claim the port exclusively instead, so a second start fails and can open the first one.
    allow_reuse_address = os.name != "nt"

    def server_bind(self):
        if os.name == "nt":
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def serve(app, port):
    """Raises OSError when the port is taken, for example by NetScreen that is already running."""
    return Server(("127.0.0.1", port), make_handler(app))
