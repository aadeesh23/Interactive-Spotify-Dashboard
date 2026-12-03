from datetime import datetime, timezone
from pathlib import Path
import json
import os
import plistlib
import subprocess
import sys

import spotipy
from spotipy.cache_handler import CacheFileHandler
from spotipy.oauth2 import SpotifyOAuth, SpotifyOauthError
from .history import HISTORY_PATH, DATABASE_PATH, history_database, merge_events

SCRIPT_PATH = Path(__file__).resolve().parent.parent / "monthly_top.py"
CONFIG_DIR = Path(os.environ.get("SPOTIFY_CONFIG_DIR", SCRIPT_PATH.parent)).expanduser()
CACHE_PATH = CONFIG_DIR / ".spotify-token-cache"
CONFIG_PATH = CONFIG_DIR / ".spotify-config.json"
SCOPE = "user-top-read playlist-modify-private"
API_WINDOWS = {"short_term": "about 4 weeks", "medium_term": "about 6 months", "long_term": "about 1 year"}

def create_spotify_client(scope=SCOPE, interactive=True):
    # Environment settings override the configuration beside this script.
    config = json.loads(CONFIG_PATH.read_text()) if CONFIG_PATH.exists() else {}
    credentials = {
        key: os.environ.get("SPOTIPY_" + key.upper()) or config.get(key)
        for key in ("client_id", "client_secret", "redirect_uri")
    }
    missing = ["SPOTIPY_" + key.upper() for key, value in credentials.items() if not value]
    if missing:
        raise SystemExit(
            "Missing Spotify settings: " + ", ".join(missing)
            + f". Set these environment variables or add the corresponding "
            f"client_id, client_secret, and redirect_uri values to {CONFIG_PATH}."
        )
    cache = CacheFileHandler(cache_path=str(CACHE_PATH))
    saved = cache.get_cached_token()
    # Spotipy writes the manager's scope on refresh; retain already granted scopes.
    granted = set((saved or {}).get("scope", "").split())
    requested = " ".join(sorted(set(scope.split()) | granted))
    auth = SpotifyOAuth(**credentials, scope=requested, open_browser=interactive and os.environ.get("SPOTIFY_OPEN_BROWSER", "1") != "0", requests_timeout=30,
                        cache_handler=cache)
    if auth.validate_token(saved) is None:
        if not interactive:
            raise SystemExit("Spotify authorization needed. Run: python monthly_top.py --sync")
        print("Approve access in the browser. Then copy the full redirected address into Terminal when asked.")
    return spotipy.Spotify(
        auth_manager=auth,
        requests_timeout=30,
        retries=5,
        status_retries=5,
        backoff_factor=1,
    )

def recent_events(sp, last_saved=None):
    page, previous_oldest = sp.current_user_recently_played(limit=50), None
    while page and page["items"]:
        oldest = min(datetime.fromisoformat(item["played_at"].replace("Z", "+00:00")) for item in page["items"])
        if previous_oldest is not None and oldest >= previous_oldest:
            raise ValueError("Spotify recent-history pagination did not advance")
        for item in page["items"]:
            track = item["track"]
            if track and track.get("uri", "").startswith("spotify:track:"):
                yield {"ended_at": datetime.fromisoformat(item["played_at"].replace("Z", "+00:00")),
                       "uri": track["uri"], "ms_played": None, "track": track["name"],
                       "artist": track["artists"][0]["name"] if track["artists"] else "Unknown artist"}
        if last_saved and oldest <= last_saved:
            break
        previous_oldest = oldest
        page = sp.next(page) if page.get("next") else None

def sync_recent(background=False):
    sp = create_spotify_client(scope=SCOPE + " user-read-recently-played", interactive=not background)
    with history_database(DATABASE_PATH) as db:
        last = db.execute("SELECT MAX(ts) FROM plays WHERE source='recent'").fetchone()[0]
        added = merge_events(db, recent_events(sp, datetime.fromisoformat(last) if last else None), "recent")
        db.execute("INSERT OR REPLACE INTO metadata VALUES ('last_sync', ?)", (datetime.now(timezone.utc).isoformat(),))
    print(f"Saved {added} new recent plays to {DATABASE_PATH}. Recent history is best effort, not a lifetime download.")

def install_updater():
    if sys.platform != "darwin":
        raise ValueError("Automatic sync installation requires native macOS. Use --sync inside the container.")
    label = "local.spotify-history-sync"
    plist = Path.home() / "Library/LaunchAgents" / (label + ".plist")
    HISTORY_PATH.mkdir(parents=True, exist_ok=True)
    plist.parent.mkdir(parents=True, exist_ok=True)
    data = {"Label": label, "ProgramArguments": [sys.executable, str(SCRIPT_PATH), "--sync", "--background"],
            "EnvironmentVariables": {"SPOTIFY_HISTORY_DIR": str(HISTORY_PATH)},
            "StartInterval": 900, "RunAtLoad": True, "ProcessType": "Background",
            "StandardOutPath": str(HISTORY_PATH / "sync.log"), "StandardErrorPath": str(HISTORY_PATH / "sync.log")}
    target = f"gui/{os.getuid()}"
    if plist.exists():
        raise SystemExit(f"Updater already installed at {plist}; see the usage guide to manage it.")
    sync_recent()  # Obtain consent and verify access before scheduling background work.
    plist.write_bytes(plistlib.dumps(data))
    subprocess.run(["launchctl", "bootstrap", target, str(plist)], check=True)
    print(f"Updater installed: {plist}. Sync runs every 15 minutes while this Mac is awake and you are logged in.")

