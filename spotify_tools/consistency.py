"""Frequency separated from recurrence and concentration across observed weeks."""
import numpy as np
import pandas as pd


def consistency(window, kind="song", since_first=False):
    if kind not in ("song", "artist"):
        raise ValueError("Choose song or artist consistency.")
    field = "uri" if kind == "song" else "artist"
    weeks = window.ts.dt.tz_localize(None).dt.to_period("W-SUN")
    observed = pd.Index(sorted(weeks.unique()))
    q = window.assign(week=weeks)[window.qualified]
    if q.empty:
        return pd.DataFrame()
    counts = q.groupby([field, "week"], sort=True).size().rename("n").reset_index()
    result = counts.groupby(field).agg(plays=("n", "sum"), active_weeks=("n", "size"), peak_week_plays=("n", "max"), first_week=("week", "min"))
    squared = counts.assign(square=counts.n.astype(float) ** 2).groupby(field).square.sum()
    result["effective_weeks"] = result.plays.astype(float) ** 2 / squared
    result["observed_weeks"] = len(observed) - observed.searchsorted(result.first_week) if since_first else len(observed)
    result["active_week_share"] = result.active_weeks / result.observed_weeks
    result["evenness"] = result.effective_weeks / result.active_weeks
    result["consistency"] = result.effective_weeks / result.observed_weeks
    result["peak_week_share"] = result.peak_week_plays / result.plays
    result["active_days"] = q.groupby(field).day.nunique()
    result["first_heard"] = q.groupby(field).ts.min()
    result["last_heard"] = q.groupby(field).ts.max()
    result["limited_support"] = (result.plays < 10) | (result.observed_weeks < 8)
    if kind == "song":
        names = q.drop_duplicates("uri", keep="last").set_index("uri")
        result["label"] = names.track + " — " + names.artist
    else:
        result["label"] = result.index
    result["first_week"] = result.first_week.astype(str)
    return result.sort_values(["consistency", "plays"], ascending=False)
