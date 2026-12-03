"""Observed sequences and song groups; these are not audio similarity or predictions."""
import numpy as np
import pandas as pd
from scipy.spatial.distance import jensenshannon
from sklearn.cluster import KMeans
from sklearn.decomposition import PCA
from sklearn.metrics import silhouette_score
from .cluster_validation import feature_matrix
from .sequences import session_links


def listening_patterns(window, tables):
    q = window[window.qualified]
    linked = session_links(window)
    repeated = linked & window.uri.eq(window.uri.shift())
    runs = window.assign(run=(~repeated).cumsum()).loc[window.qualified].groupby("run").agg(
        uri=("uri", "first"), max_run=("uri", "size"), repeat_start=("ts", "min"), repeat_end=("ts", "max"))
    longest = runs.sort_values(["max_run", "repeat_start"], ascending=[False, True]).drop_duplicates("uri").set_index("uri")
    daily = q.groupby(["uri", "day"]).size()
    peak = daily.groupby("uri").max().rename("peak_day_plays")
    active = daily.groupby("uri").size().rename("active_days")
    peak_dates = daily.rename("n").reset_index().sort_values(["n", "day"], ascending=[False, True]).drop_duplicates("uri").set_index("uri").day.rename("peak_date")
    tracks = tables["tracks"].join([longest, peak, active, peak_dates]).fillna({"max_run": 0, "peak_day_plays": 0, "active_days": 0})
    tracks["peak_day_share"] = tracks.peak_day_plays / tracks.plays.replace(0, np.nan)
    pairs = pd.DataFrame({"from": window.uri.shift(), "to": window.uri})[linked & ~repeated]
    counts = pairs.value_counts().rename("count").reset_index()
    counts["share"] = counts["count"] / counts.groupby("from")["count"].transform("sum")
    labels = tracks.label.to_dict()
    for column in ("from", "to"):
        counts[column] = counts[column].map(labels)
    monthly = tables["artist_month"]
    calendar = pd.period_range(monthly.index.min(), monthly.index.max(), freq="M").astype(str)
    monthly = monthly.reindex(calendar, fill_value=0)
    shifts = [np.nan] + [jensenshannon(a, b, base=2) if np.isfinite(a).all() and np.isfinite(b).all() and a.sum() and b.sum() else np.nan
        for a, b in zip(monthly.to_numpy()[:-1], monthly.to_numpy()[1:])]
    support = window.groupby("month").agg(plays=("qualified", "sum"), observed_days=("day", "nunique")).reindex(monthly.index)
    support["previous_plays"] = support.plays.shift()
    support["previous_days"] = support.observed_days.shift()
    support["low_support"] = (support.plays < 100) | (support.previous_plays < 100) | (support.observed_days < 7) | (support.previous_days < 7)
    support["distance"] = shifts
    return {"tracks": tracks, "transitions": counts.head(30), "taste_change": pd.Series(shifts, index=monthly.index),
            "taste_support": support,
            "repeat_links": int(repeated.sum())}


def cluster_songs(tracks, groups=2):
    eligible, x, names = feature_matrix(tracks)
    if len(eligible) < 12:
        return eligible.iloc[:0], {"note": "Need at least 12 songs with five plays and five known playback-end reasons each."}
    groups = min(groups, len(np.unique(x, axis=0)))
    if groups < 2:
        return eligible.iloc[:0], {"note": "Not enough variation in listening features to form groups."}
    labels = KMeans(n_clusters=groups, n_init=10, random_state=0).fit_predict(x)
    pca = PCA(n_components=2, random_state=0)
    coords = pca.fit_transform(x)
    eligible["group"] = labels + 1
    eligible["x"], eligible["y"] = coords[:, 0], coords[:, 1]
    descriptions = []
    meanings = [("Often revisited", "Less frequent"), ("Longer listening", "Shorter listening"),
        ("Spread across days", "Fewer active days"), ("Repeat-heavy", "Few consecutive repeats"),
        ("More forward-button endings", "Fewer forward-button endings"), ("Concentrated bursts", "Steady returns")]
    for group in range(groups):
        center = x[labels == group].mean(axis=0)
        feature = int(np.abs(center).argmax())
        descriptions.append({"group": group + 1, "name": meanings[feature][0 if center[feature] > 0 else 1],
            "songs": int((labels == group).sum()), "strongest_feature": names[feature]})
    info = {"songs": len(eligible), "groups": groups, "features": names,
        "descriptions": descriptions,
        "silhouette": round(float(silhouette_score(x, labels, sample_size=min(2000, len(x)), random_state=0)), 3),
        "projection_variance": round(float(pca.explained_variance_ratio_.sum()), 3),
        "note": "Exploratory groups of listening behavior. Two groups give a simple, stable starting point; compare 2–6 with the evaluation. Names describe the strongest relative feature difference. No audio, genre, causality, or predictive claims."}
    if len(eligible) < 100:
        info["note"] += f" Only {len(eligible)} songs qualify here; small-range groups can be highly unstable."
    return eligible, info
