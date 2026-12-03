"""Local history dashboard; explicit public lookups update only the public-data cache."""
from functools import lru_cache
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import RLock, Timer, Lock
import json
import os
import webbrowser
from .analysis import load_frame, rediscover
from .identity import recording_frame
from .windows import window_frames, bounds
from . import dashboard_data as views
from .evaluation import evaluate
from .session_views import VIEWS, context_path
from .public_views import public_view
from .neighborhood_validation import artist_validation_view
from .public_data import PublicClient, enrich_artists, fetch_pageviews

VIEWS.update({"public-context": public_view, "artist-validation": artist_validation_view})

from .dashboard_http import handler_for


def selections(value):
    result = json.loads(value)
    if not isinstance(result, list) or len(result) > 12 or any(not isinstance(x, str) for x in result):
        raise ValueError("Select at most 12 song or artist names.")
    return result


class Dashboard:
    def __init__(self, path, zone, min_seconds):
        self.path, self.zone, self.min_seconds = path, zone, min_seconds
        self.lock = RLock()
        self.stamp, self.frame = None, None
        self.public_lock, self.public_client = Lock(), PublicClient()

    def load(self):
        source = self.path / "history.sqlite3" if self.path.is_dir() else self.path
        if not source.exists():
            self.stamp, self.frame = None, None
            return
        stamp = source.stat().st_mtime_ns
        if stamp != self.stamp:
            self.frame = recording_frame(load_frame(self.path, self.zone, self.min_seconds))
            self.stamp = stamp
            self.query.cache_clear()

    def refresh_public(self, arguments, payload):
        args = dict(arguments)
        if not isinstance(payload, dict) or not isinstance(payload.get("artist"), str):
            raise ValueError("Choose an artist from the explorer.")
        with self.lock:
            self.load()
            _, window = window_frames(self.frame, zone=self.zone, start=args.get("start"), end=args.get("end"))
        artist = payload["artist"]
        if artist not in set(window.artist):
            raise ValueError("The selected artist is not present in these dates.")
        if not self.public_lock.acquire(blocking=False):
            raise ValueError("A public lookup is already running. Wait for it to finish.")
        try:
            path, messages = context_path(self.path), []
            cache = enrich_artists([artist], path, progress=messages.append, client=self.public_client)
            if cache["artists"].get(artist, {}).get("status") != "matched":
                raise ValueError(" ".join(messages) or "Artist match is ambiguous; review it in Terminal → 6 → 5.")
            count = fetch_pageviews(artist, args.get("start") or window.day.min(), args.get("end") or window.day.max(), path, self.public_client)
            result = public_view(window, args, min(10000, max(1, int(args.get("limit", 30)))), [artist], self.path)
            result["refreshed_months"] = count
            return result
        finally:
            self.public_lock.release()

    @lru_cache(maxsize=24)
    def query(self, endpoint, arguments, revision=None):
        frame = self.frame
        args = dict(arguments)
        start, end = args.get("start"), args.get("end")
        if endpoint == "meta":
            if frame is None:
                return {"empty": True, "timezone": self.zone}
            return {"first": frame.day.min(), "last": frame.day.max(), "events": len(frame),
                "timezone": self.zone, "threshold": self.min_seconds, "recordings": frame.uri.nunique()}
        if frame is None:
            raise ValueError("Import your Extended streaming history ZIP to start.")
        past, window = window_frames(frame, zone=self.zone, start=start, end=end)
        limit = int(args.get("limit", 30))
        if not 1 <= limit <= 10000:
            raise ValueError("Top K must be between 1 and 10000.")
        _, stop = bounds(zone=self.zone, start=start, end=end)
        if endpoint in VIEWS:
            return VIEWS[endpoint](window=window, args=args, limit=limit, ids=selections(args.get("ids", "[]")), path=self.path)
        if endpoint == "overview":
            return views.overview(past, window, limit)
        if endpoint == "options":
            return views.options(window, args.get("kind", "song"), args.get("q", ""))
        if endpoint == "timeline":
            return views.timeline(window, selections(args.get("ids", "[]")), args.get("kind", "song"), args.get("bucket", "month"), args.get("metric", "plays"))
        if endpoint == "ml":
            method = args.get("method", "popularity")
            if method not in ("popularity", "linear", "boosted"):
                raise ValueError("Unknown recommendation model")
            quiet, groups = int(args.get("quiet", 90)), int(args.get("groups", 2))
            if not 1 <= quiet <= 3650 or not 2 <= groups <= 6:
                raise ValueError("Use 1–3650 quiet days and 2–6 groups.")
            return views.ml_views(window, stop, quiet, limit, method, groups)
        if endpoint == "evaluate":
            return evaluate(window, families=("next_song", "rediscovery", "clusters"))
        if endpoint == "next":
            return views.predict_next(window, selections(args.get("ids", "[]")), 10)
        if endpoint == "rediscovery":
            original = frame.copy()
            original["uri"] = original.spotify_uri
            return rediscover(original, None, 180, limit, self.zone, start, end, args.get("ambiguous") == "true")
        raise ValueError("Unknown dashboard view.")


def serve(path, zone="America/Los_Angeles", min_seconds=30, port=8765, open_browser=True, start=None, end=None, limit=30):
    from urllib.parse import urlencode
    app = Dashboard(path, zone, min_seconds)
    server = ThreadingHTTPServer((os.environ.get("SPOTIFY_BIND_ADDRESS", "127.0.0.1"), port), handler_for(app))
    query = urlencode({k: str(v) for k, v in {"start": start, "end": end, "limit": limit}.items() if v})
    url = f"http://127.0.0.1:{server.server_port}/" + ("?" + query if query else "")
    print(f"Listening dashboard: {url}\nKeep this Terminal open. Press Ctrl+C to stop and return to the menu.", flush=True)
    if open_browser:
        Timer(.5, webbrowser.open, args=(url,)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nDashboard stopped.")
    finally:
        server.server_close()
