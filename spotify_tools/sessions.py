"""Continuous listening inferred from observed playback intervals, including skips."""
import numpy as np
import pandas as pd


def sessionize(window, gap_minutes=5):
    if not 0 <= gap_minutes <= 60:
        raise ValueError("Session silence threshold must be between 0 and 60 minutes.")
    data = window.copy()
    gap = data.ts.diff().dt.total_seconds()
    seconds = data.ms.fillna(0) / 1000
    idle = gap - seconds
    # Export timestamps are ends. API timestamps are starts with unknown duration.
    # Unknown intervals use the stricter start/end timestamp gap, without inventing duration.
    known_pair = data.ms.notna() & data.ms.shift().notna()
    idle = idle.where(known_pair, gap)
    tied = data.ts.duplicated(keep=False)
    ambiguous_pair = tied | tied.shift(fill_value=False)
    linked = gap.gt(0) & idle.between(-30, gap_minutes * 60) & ~ambiguous_pair
    data["session"] = (~linked).cumsum().to_numpy()
    data["position"] = data.groupby("session", sort=False).cumcount()
    data["estimated_start"] = data.ts - pd.to_timedelta(seconds, unit="s")
    data["boundary"] = np.select([gap.isna(), ambiguous_pair, idle.lt(-30), idle.gt(gap_minutes * 60)],
        ["Range edge", "Ambiguous timestamp order", "Overlapping intervals", "Silence"], default="Linked")
    return data


def distinct_steps(data):
    q = data[data.qualified].copy()
    repeat = q.session.eq(q.session.shift()) & q.uri.eq(q.uri.shift())
    return q.loc[~repeat].copy()


def session_summary(data):
    data = data.assign(unknown=data.ms.isna())
    result = data.groupby("session", sort=False).agg(start=("estimated_start", "min"), end=("ts", "max"),
        events=("uri", "size"), plays=("qualified", "sum"), hours=("hours", "sum"),
        unknown_duration=("unknown", "sum"), boundary=("boundary", "first"))
    q = data[data.qualified]
    result["songs"] = q.groupby("session").uri.nunique().reindex(result.index, fill_value=0)
    result["artists"] = q.groupby("session").artist.nunique().reindex(result.index, fill_value=0)
    result["span_minutes"] = (result.end - result.start).dt.total_seconds() / 60
    result["listening_minutes"] = result.hours * 60
    dominant = q.groupby(["session", "artist"]).size().sort_values(ascending=False).reset_index(name="n").drop_duplicates("session").set_index("session")
    result["leading_artist"] = dominant.artist.reindex(result.index).fillna("No qualifying plays")
    result["artist_share"] = dominant.n.reindex(result.index) / result.plays.replace(0, np.nan)
    return result
