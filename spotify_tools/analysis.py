"""Descriptive listening statistics. First seen means first in the supplied records."""
import pandas as pd
from .history import read_history
from .windows import window_frames, bounds
from .identity import identify, normalized


def load_frame(path, zone="America/Los_Angeles", min_seconds=30):
    rows = ({"ts": e["ended_at"], "uri": e["uri"], "track": e["track"], "artist": e["artist"],
             "ms": e["ms_played"], **e.get("details", {})} for e in read_history(path))
    frame = pd.DataFrame(rows)
    if frame.empty:
        raise ValueError("No listening records. Import a history export or sync recent plays first.")
    frame["ts"] = pd.to_datetime(frame.ts, utc=True).dt.tz_convert(zone)
    frame = frame.drop_duplicates(["ts", "uri", "ms"]).sort_values("ts", kind="stable").reset_index(drop=True)
    for field in ("skipped", "shuffle", "platform", "reason_end", "offline"):
        if field not in frame:
            frame[field] = None
    frame["skipped"] = pd.to_numeric(frame.skipped, errors="raise").astype(float)
    frame["forward"] = frame.reason_end.eq("fwdbtn").astype(float).where(frame.reason_end.notna() & ~frame.reason_end.isin(["", "unknown"]))
    frame["qualified"] = frame.ms.isna() | frame.ms.ge(min_seconds * 1000)
    frame["hours"] = frame.ms.fillna(0) / 3600000
    frame["day"] = frame.ts.dt.strftime("%Y-%m-%d")
    frame["month"] = frame.ts.dt.strftime("%Y-%m")
    return identify(frame)


def select_window(frame, anchor, days, zone, start=None, end=None):
    return window_frames(frame, anchor, days, zone, start, end)


def summarize(past, window):
    q = window[window.qualified]
    tracks = window.groupby("uri").agg(track=("track", "last"), artist=("artist", "last"),
        plays=("qualified", "sum"), events=("uri", "size"), hours=("hours", "sum"),
        known_durations=("ms", "count"), skip_known=("skipped", "count"), skips=("skipped", "sum"),
        forward_known=("forward", "count"), forward_rate=("forward", "mean"))
    tracks["skip_rate"] = tracks.skips / tracks.skip_known.replace(0, float("nan"))
    tracks["mean_seconds"] = tracks.hours * 3600 / tracks.known_durations.replace(0, float("nan"))
    tracks["label"] = tracks.track + " — " + tracks.artist
    months = window.groupby("month").agg(hours=("hours", "sum"), plays=("qualified", "sum"))
    calendar = pd.period_range(months.index.min(), months.index.max(), freq="M").astype(str)
    months = months.reindex(calendar)
    artists = q.groupby("artist").agg(plays=("uri", "size"), hours=("hours", "sum"), songs=("uri", "nunique"))
    first = past[past.qualified].groupby("artist").ts.min()
    discovery = first[first >= window.ts.min()].dt.strftime("%Y-%m").value_counts().sort_index().rename("artists_first_seen")
    discovery = discovery.reindex(calendar, fill_value=0).where(months.hours.notna())
    new_artists = artists.join(first.rename("first_seen")).loc[lambda x: x.first_seen >= window.ts.min()].sort_values("plays", ascending=False)
    artist_month = q.groupby(["month", "artist"]).size().unstack(fill_value=0).reindex(calendar, fill_value=0).astype(float)
    song_month = q.groupby(["month", "uri"]).size().unstack(fill_value=0).reindex(calendar, fill_value=0).astype(float)
    artist_month.loc[months.hours.isna()] = float("nan")
    song_month.loc[months.hours.isna()] = float("nan")
    habits = window.assign(weekday=window.ts.dt.day_of_week, hour=window.ts.dt.hour).pivot_table(
        index="weekday", columns="hour", values="hours", aggfunc="sum", fill_value=0).reindex(index=range(7), columns=range(24), fill_value=0)
    known = window.skipped.notna()
    summary = {"events": len(window), "qualifying_plays": len(q), "measured_hours": round(window.hours.sum(), 2),
        "songs": q.uri.nunique(), "artist_labels": q.artist.nunique(), "from": str(window.ts.min()), "through": str(window.ts.max()),
        "unknown_duration_events": int(window.ms.isna().sum()), "skip_flag_coverage": round(known.mean(), 4),
        "skip_rate": round(window.loc[known, "skipped"].astype(float).mean(), 4) if known.any() else None}
    return {"summary": summary, "tracks": tracks, "months": months, "artists": artists,
            "discovery": discovery, "new_artists": new_artists, "artist_month": artist_month, "song_month": song_month, "habits": habits}


def rediscover(frame, anchor, quiet_days, limit, zone="America/Los_Angeles", start=None, end=None, include_ambiguous=False):
    cutoff, stop = bounds(anchor, quiet_days, zone, start, end)
    if cutoff is None:
        raise ValueError("Rediscovery needs an exclusion start date or lookback.")
    past = frame.loc[frame.ts < stop]
    if "recording" not in past:
        past = identify(past)
    q = past[past.qualified]
    heard_recently = set(past.loc[past.ts >= cutoff, "recording"])
    old = q[q.ts < cutoff].groupby("recording").agg(uri=("uri", "last"), track=("track", "last"), artist=("artist", "last"),
        plays=("uri", "size"), last_heard=("ts", "max"), ms_played=("ms", "sum"), unverified_plays=("ms", lambda x: int(x.isna().sum())))
    old = old[(old.plays >= 5) & ~old.index.isin(heard_recently)].sort_values(["plays", "ms_played"], ascending=False)
    recent_titles = past.loc[past.ts >= cutoff].groupby("track").artist.unique()
    ambiguous = {normalized(title): ", ".join(artists) for title, artists in recent_titles.items()}
    old["review_note"] = old.track.map(lambda title: "Same title played under another artist: " + ambiguous[normalized(title)] if normalized(title) in ambiguous else "")
    if not include_ambiguous:
        old = old[old.review_note.eq("")]
    old = old.head(limit)
    return [dict(row, recording=key) for key, row in old.to_dict("index").items()]
