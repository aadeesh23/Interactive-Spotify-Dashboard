"""Local HTTP transport, static assets and the explicit public-cache refresh action."""
from functools import partial
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import parse_qs, urlparse
import json
from ijson import JSONError
from tempfile import TemporaryDirectory
from zipfile import BadZipFile
import numpy as np
import pandas as pd
from plotly.offline import get_plotlyjs
from .session_views import context_path
from .history import import_history

ASSETS = Path(__file__).parent / "web"

def json_default(value):
    if isinstance(value, (pd.Timestamp, Path)):
        return str(value)
    if isinstance(value, np.generic):
        return value.item()
    raise TypeError(type(value).__name__)


class DashboardHandler(BaseHTTPRequestHandler):
    def __init__(self, *args, app, **kwargs):
        self.app = app
        super().__init__(*args, **kwargs)

    def do_GET(self):
        app = self.app
        if self.headers.get("Host", "").split(":")[0] not in ("localhost", "127.0.0.1"):
            self.send_error(403, "Local access only")
            return
        target = urlparse(self.path)
        status = 200
        try:
            if target.path == "/health":
                body, mime = b'{"status":"ok"}', "application/json"
            elif target.path.startswith("/api/"):
                arguments = tuple(sorted((k, v[-1]) for k, v in parse_qs(target.query).items()))
                with app.lock:
                    app.load()
                    cache = context_path(app.path)
                    revision = (app.stamp, cache.stat().st_mtime_ns if cache.exists() else None)
                value = app.query(target.path[5:], arguments, revision)
                body = json.dumps(value, default=json_default, allow_nan=False).encode()
                mime = "application/json"
            elif target.path == "/plotly.js":
                body, mime = get_plotlyjs().encode(), "text/javascript"
            else:
                files = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"), "/ui.js": ("ui.js", "text/javascript"), "/sessions.js": ("sessions.js", "text/javascript"), "/style.css": ("style.css", "text/css")}
                if target.path not in files:
                    self.send_error(404)
                    return
                name, mime = files[target.path]
                body = (ASSETS / name).read_bytes()
        except (ValueError, KeyError, TypeError, OSError, OverflowError) as error:
            body, mime = json.dumps({"error": str(error)}).encode(), "application/json"
            status = 400
        self.respond(body, mime, status)

    def respond(self, body, mime="application/json", status=200):
        self.send_response(status)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        try:
            self.wfile.write(body)
        except ConnectionError:
            pass  # A cancelled date selection closed the browser request.

    def do_POST(self):
        app = self.app
        host = self.headers.get("Host", "")
        if host.split(":")[0] not in ("localhost", "127.0.0.1") or self.headers.get("Origin") != "http://" + host:
            self.respond(b'{"error":"Local same-origin requests only"}', status=403); return
        target = urlparse(self.path)
        if target.path == "/api/import":
            self.import_zip()
            return
        if target.path != "/api/public-refresh":
            self.respond(b'{"error":"Unknown action"}', status=404); return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 4096 or self.headers.get("Content-Type", "").split(";")[0] != "application/json":
                raise ValueError("Use a small JSON request.")
            arguments = tuple(sorted((k, v[-1]) for k, v in parse_qs(target.query).items()))
            result = app.refresh_public(arguments, json.loads(self.rfile.read(length)))
            self.respond(json.dumps(result).encode())
        except (ValueError, KeyError, TypeError, OSError, OverflowError) as error:
            self.respond(json.dumps({"error": str(error)}).encode(), status=400)

    def import_zip(self):
        try:
            remaining = int(self.headers.get("Content-Length", "0"))
            if not 0 < remaining <= 512 * 1024 * 1024 or self.headers.get("Content-Type") != "application/zip":
                raise ValueError("Choose an Extended streaming history ZIP up to 512 MB.")
            if not self.app.path.is_dir():
                raise ValueError("Browser import requires a history folder. Start without --history to use the default folder.")
            self.connection.settimeout(120)
            with TemporaryDirectory(dir=self.app.path) as temporary:
                source = Path(temporary) / "upload.zip"
                with source.open("wb") as stream:
                    while remaining:
                        chunk = self.rfile.read(min(1024 * 1024, remaining))
                        if not chunk:
                            raise ValueError("The upload ended early. Select the ZIP again.")
                        stream.write(chunk)
                        remaining -= len(chunk)
                with self.app.lock:
                    added = import_history(source, database=self.app.path / "history.sqlite3", trash_directory=Path(temporary) / "trash")
                    self.app.stamp = None
                    self.app.query.cache_clear()
            self.respond(json.dumps({"added": added}).encode())
        except (ValueError, OSError, BadZipFile, JSONError) as error:
            self.respond(json.dumps({"error": str(error)}).encode(), status=400)

    def log_message(self, *_):
        pass


def handler_for(app):
    return partial(DashboardHandler, app=app)
