from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path
from zipfile import ZipFile
import json
import os
import shutil
import sqlite3
import tempfile
from uuid import uuid4

import ijson

HISTORY_PATH = Path(os.environ.get("SPOTIFY_HISTORY_DIR", Path.home() / "Downloads" / "Spotify History")).expanduser().resolve()
DATABASE_PATH = HISTORY_PATH / "history.sqlite3"

def read_history(path):
    """Yield normalized events from the canonical database or an export."""
    files = sorted(p for p in path.rglob("*") if p.suffix.lower() == ".zip" or
                   p.suffix.lower() == ".json" and p.name.startswith(("Streaming_History_Audio_", "endsong"))) if path.is_dir() else [path]
    if path.is_dir() and (path / "history.sqlite3").exists():
        files = [path / "history.sqlite3"]
    if not files:
        raise ValueError(
            f"No streaming history reports found in {path}.\n"
            "Download Extended Streaming History from https://www.spotify.com/account/privacy/ "
            "then import the ZIP with: python monthly_top.py --import-history '/path/to/history.zip'"
        )
    for source in files:
        if source.suffix.lower() not in HISTORY_READERS:
            raise ValueError(f"Unsupported history file: {source}; use an export ZIP or JSON")
        yield from HISTORY_READERS[source.suffix.lower()](source)

def read_json_history(source):
    with source.open("rb") as stream:
        yield from parse_export(stream, str(source))

def read_zip_history(source):
    with ZipFile(source) as archive:
        names = [name for name in archive.namelist() if Path(name).name.startswith(
            ("Streaming_History_Audio_", "endsong")) and name.endswith(".json")]
        if not names:
            raise ValueError("ZIP has no Extended Streaming History audio files")
        for name in sorted(names):
            with archive.open(name) as stream:
                yield from parse_export(stream, name)

def parse_export(stream, source):
    events = ijson.parse(stream)
    if next(events, None) != ("", "start_array", None):
        raise ValueError(f"Expected a JSON array in {source}")
    for index, row in enumerate(ijson.items(events, "item"), 1):
        required = {"ts", "ms_played", "spotify_track_uri"}
        if not isinstance(row, dict) or not required <= row.keys():
            raise ValueError(f"{source}, row {index}: use Extended Streaming History, not basic history or rankings")
        uri = row["spotify_track_uri"]
        if not isinstance(uri, str) or not uri.startswith("spotify:track:"):
            continue  # Podcasts and local files cannot populate this music playlist.
        if type(row["ms_played"]) is not int or row["ms_played"] < 0:
            raise ValueError(f"{source}, row {index}: invalid ms_played")
        ended = datetime.fromisoformat(row["ts"].replace("Z", "+00:00"))
        if ended.tzinfo is None:
            raise ValueError(f"{source}, row {index}: timestamp must include a timezone")
        yield {"ended_at": ended, "uri": uri, "ms_played": row["ms_played"],
               "details": {key: row.get(key) for key in ("skipped", "shuffle", "platform", "reason_end", "offline")},
               "track": row.get("master_metadata_track_name") or uri,
               "artist": row.get("master_metadata_album_artist_name") or "Unknown artist"}

@contextmanager
def history_database(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.touch(mode=0o600)
    with closing(sqlite3.connect(str(path), timeout=30)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS plays (ts TEXT, uri TEXT, ms INTEGER, track TEXT, artist TEXT, source TEXT, PRIMARY KEY(source, ts, uri, ms))")
        db.execute("CREATE TABLE IF NOT EXISTS metadata (key TEXT PRIMARY KEY, value TEXT)")
        if "details" not in {row[1] for row in db.execute("PRAGMA table_info(plays)")}:
            db.execute("ALTER TABLE plays ADD COLUMN details TEXT NOT NULL DEFAULT '{}'")
        yield db

def merge_events(db, events, source):
    before = db.total_changes
    db.executemany("INSERT OR IGNORE INTO plays (ts,uri,ms,track,artist,source,details) VALUES (?, ?, ?, ?, ?, ?, ?)", (
        (event["ended_at"].astimezone(timezone.utc).isoformat(timespec="microseconds"), event["uri"],
         event["ms_played"] if event["ms_played"] is not None else -1,
         event["track"], event["artist"], source, json.dumps(event.get("details", {}))) for event in events))
    return db.total_changes - before

def read_database(source):
    with closing(sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True, timeout=30)) as db:
        db.execute("BEGIN")  # Export boundary and records must share one read snapshot.
        details_field = "details" if "details" in {r[1] for r in db.execute("PRAGMA table_info(plays)")} else "'{}'"
        cutoff = db.execute("SELECT MAX(ts) FROM plays WHERE source='export'").fetchone()[0] or ""
        if cutoff:
            ended = datetime.fromisoformat(cutoff)
            if ended.microsecond == 0:
                cutoff = ended.replace(microsecond=999999).isoformat(timespec="microseconds")
        for ts, uri, ms, track, artist, details in db.execute(
                f"SELECT ts, uri, ms, track, artist, {details_field} FROM plays WHERE source='export' OR ts>? ORDER BY ts", (cutoff,)):
            yield {"ended_at": datetime.fromisoformat(ts), "uri": uri, "ms_played": None if ms < 0 else ms,
                   "track": track, "artist": artist, "details": json.loads(details)}

HISTORY_READERS = {".json": read_json_history, ".zip": read_zip_history, ".sqlite3": read_database}


def move_to_trash(path, trash_directory=None):
    trash = trash_directory or Path.home() / ".Trash"
    trash.mkdir(exist_ok=True)
    destination = trash / (path.stem + "-" + uuid4().hex[:8] + path.suffix)
    shutil.move(str(path), str(destination))


def import_history(source, database=DATABASE_PATH, trash_directory=None):
    """Merge first; retain one current ZIP and trash only explicitly imported ZIPs."""
    source = source.expanduser().resolve()
    if source.suffix.lower() == ".sqlite3" or source.is_dir() and (source / "history.sqlite3").exists():
        raise ValueError("Import a Spotify export ZIP or JSON, not the database folder")
    archive = database.parent / "latest-export.zip"
    staged = None
    try:
        candidate = source
        if source.suffix.lower() == ".zip" and source != archive:
            database.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=database.parent, suffix=".zip", delete=False) as stream:
                staged = Path(stream.name)
            shutil.copyfile(source, staged)
            candidate = staged
        latest = max((e["ended_at"] for e in read_history(candidate)), default=None)
        if latest is None:
            raise ValueError("No music records found; nothing was imported or removed")
        with history_database(database) as db:
            added = merge_events(db, read_history(candidate), "export")
            prior = db.execute("SELECT value FROM metadata WHERE key='archive_through'").fetchone()
        if staged is not None:
            if prior is None or latest >= datetime.fromisoformat(prior[0]) or not archive.exists():
                if archive.exists():
                    move_to_trash(archive, trash_directory)
                staged.replace(archive)
                with history_database(database) as db:
                    db.execute("INSERT OR REPLACE INTO metadata VALUES ('archive_through', ?)", (latest.isoformat(),))
            if source != archive:
                move_to_trash(source, trash_directory)
            print(f"Current export: {archive}. Imported download moved to Trash; saved history is retained.")
        print(f"Imported {added} new export events into {database}.")
        return added
    finally:
        if staged is not None:
            staged.unlink(missing_ok=True)
