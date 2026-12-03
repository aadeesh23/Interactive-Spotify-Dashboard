"""Calendar-month playlists ranked by measured listening time, with resumable creation."""
from pathlib import Path
import fcntl
import json
import time
import pandas as pd
from .analysis import load_frame
from .api import create_spotify_client
from .cli import prompt_value
from .playlists import PlaylistBuilder

DESCRIPTION = "Top 50 songs ordered by most listened to time (not plays)."


def monthly_rankings(frame, start=None, end=None, zone="UTC"):
    """Clip inferred playback intervals to actual calendar months; merge matching releases."""
    known = frame[frame.ms.gt(0)].copy()
    start, end = start or frame.ts.min().strftime("%Y-%m"), end or frame.ts.max().strftime("%Y-%m")
    begins = known.ts - pd.to_timedelta(known.ms, unit="ms")
    months = []
    for month in pd.period_range(start, end, freq="M"):
        left = month.start_time.tz_localize(zone)
        right = (month + 1).start_time.tz_localize(zone)
        mask = known.ts.gt(left) & begins.lt(right)
        part = known.loc[mask].copy()
        duration = part.ts.clip(upper=right) - begins.loc[mask].clip(lower=left)
        part["listened_ms"] = (duration.dt.total_seconds() * 1000).round().astype("int64")
        variants = part.groupby(["recording", "uri"], as_index=False).listened_ms.sum()
        representative = variants.sort_values(["listened_ms", "uri"], ascending=[False, True]).drop_duplicates("recording").set_index("recording").uri
        totals = part.groupby("recording").agg(track=("track", "last"), artist=("artist", "last"), listened_ms=("listened_ms", "sum"))
        totals["uri"] = representative
        totals = totals.reset_index().sort_values(["listened_ms", "recording"], ascending=[False, True]).head(50)
        months.append({"month": str(month), "name": month.strftime("%B %Y"), "tracks": totals.to_dict("records"),
            "measured_ms": int(part.listened_ms.sum()), "description": DESCRIPTION})
    return months


def write_json(path, value):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False))
    temporary.replace(path)


def create_months(months, directory, zone):
    builder = PlaylistBuilder()
    builder.sp = create_spotify_client()
    owner = builder.sp.current_user()["id"]
    path = directory / "monthly-playlists.json"
    with path.with_suffix(".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        state = json.loads(path.read_text()) if path.exists() else {"owner": owner, "timezone": zone, "months": {}}
        if state["owner"] != owner or state["timezone"] != zone:
            raise ValueError("This monthly playlist index belongs to another account or timezone.")
        for month in months:
            tracks = [row["uri"] for row in month["tracks"]]
            if not tracks:
                continue
            key = month["month"]; saved = state["months"].get(key)
            if saved and saved.get("complete"):
                if saved["tracks"] != tracks:
                    raise ValueError(f"{month['name']}: saved ranking changed. Existing playlist retained; review the index before replacing it.")
                print(f"Already created: {month['name']}", flush=True)
                continue
            if saved and not saved.get("id"):
                raise ValueError(f"{month['name']}: prior creation had no confirmed ID. Inspect Spotify and add its ID to {path} before resuming; no duplicate created.")
            record = saved or {"name": month["name"], "tracks": tracks, "complete": False}
            state["months"][key] = record
            write_json(path, state)
            def created(playlist_id):
                record["id"] = playlist_id
                write_json(path, state)
            builder.save(tracks, month["name"], DESCRIPTION, playlist_id=record.get("id"), on_created=created, replace=True)
            page = builder.sp.playlist_items(record["id"], limit=50)
            actual = [item.get("item") or item.get("track") or {} for item in page["items"]]
            actual = [item.get("linked_from", {}).get("uri", item.get("uri")) for item in actual]
            if actual != tracks or page.get("next"):
                raise ValueError(f"{month['name']}: Spotify read-back differs from the ranking; stopped for review.")
            record["complete"] = True
            write_json(path, state)
            time.sleep(.5)
    print(f"Monthly playlist links and resume index: {path}")


def run_monthly(args):
    frame = load_frame(args.history.expanduser(), args.timezone)
    start = args.start or frame.ts.min().date().replace(day=1)
    end = args.end or (frame.ts.max() + pd.offsets.MonthEnd(0)).date()
    if start.day != 1 or end != (pd.Timestamp(end) + pd.offsets.MonthEnd(0)).date():
        raise ValueError("Monthly playlists require the first day of the first month and last day of the last month.")
    months = monthly_rankings(frame, str(start)[:7], str(end)[:7], args.timezone)
    directory = args.history.expanduser()
    directory = (directory if directory.is_dir() else directory.parent) / "analysis"
    directory.mkdir(parents=True, exist_ok=True)
    write_json(directory / "monthly-playlist-preview.json", {"timezone": args.timezone, "months": months,
        "method": "All positive measured listening time; intervals clipped to calendar months; matching releases merged; unknown durations excluded."})
    for month in months:
        print(f"{month['name']}: {len(month['tracks'])} songs; {month['measured_ms']/3600000:.2f} recorded hours" + (" — skipped" if not month["tracks"] else ""))
    print(f"{sum(bool(m['tracks']) for m in months)} playlists, with profile publishing disabled. Spotify folder placement is manual. Preview: {directory / 'monthly-playlist-preview.json'}")
    if args.dry_run:
        return
    if args.interactive and prompt_value("Create/resume these monthly playlists? y/n", "y", str.lower, lambda x: x in ("y", "n")) != "y":
        return
    create_months(months, directory, args.timezone)
