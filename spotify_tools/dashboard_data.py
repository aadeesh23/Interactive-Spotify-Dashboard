"""JSON-ready local dashboard views over the existing analytics primitives."""
import json
import numpy as np
import pandas as pd
from .analysis import summarize, rediscover
from .patterns import listening_patterns, cluster_songs
from .sequences import sequence_tables, steps, fit_next, next_ranking
from .recommendations import recommend
from .anomalies import outliers, taste_contributors
from .identity import normalized


def records(frame, index=None):
    if index:
        frame = frame.rename_axis(index).reset_index()
    return json.loads(frame.to_json(orient="records", date_format="iso"))


def overview(past, window, limit=30):
    tables = summarize(past, window)
    patterns = listening_patterns(window, tables)
    tracks = patterns["tracks"]
    repeats = tracks[tracks.max_run >= 2].nlargest(limit, "max_run")
    bursts = tracks[tracks.peak_day_plays > 0].nlargest(limit, "peak_day_plays")
    skips = tracks[tracks.skip_known >= 10].nlargest(limit, "skip_rate")
    quality = window.assign(year=window.ts.dt.year).groupby("year").agg(events=("uri", "size"), skip_rate=("skipped", "mean"), forward_rate=("forward", "mean"))
    platforms = window.groupby("platform", dropna=False).agg(events=("uri", "size"), hours=("hours", "sum"), skip_rate=("skipped", "mean")).nlargest(12, "events")
    contexts = {}
    for field in ("shuffle", "offline"):
        labels = window[field].map({True: "On", False: "Off"}).fillna("Unknown")
        contexts[field] = records(window.assign(context=labels).groupby("context").agg(events=("uri", "size"),
            qualifying_share=("qualified", "mean"), hours=("hours", "sum"), forward_rate=("forward", "mean")), "context")
    reasons = window.reason_end.fillna("Unknown").replace("", "Unknown").value_counts().rename("events").to_frame()
    reasons["share"] = reasons.events / len(window)
    return {"summary": tables["summary"], "months": records(tables["months"], "month"),
        "tracks": records(tracks[tracks.plays > 0].nlargest(limit, "plays")[["label", "plays", "hours", "skip_rate"]], "id"),
        "artists": records(tables["artists"].nlargest(limit, "plays"), "artist"),
        "repeats": records(repeats[["label", "max_run", "repeat_start", "repeat_end", "plays"]]),
        "bursts": records(bursts[["label", "peak_day_plays", "peak_date", "peak_day_share", "plays"]]),
        "transitions": records(patterns["transitions"]), "sequences": sequence_tables(window, limit),
        "skips": records(skips[["label", "skip_rate", "skip_known", "forward_rate", "plays"]]), "flag_quality": records(quality, "year"),
        "platforms": records(platforms, "platform"), "habits": tables["habits"].to_numpy().tolist(),
        "discovery": records(tables["discovery"].to_frame(), "month"),
        "new_artists": records(tables["new_artists"].head(limit), "artist"),
        "taste": records(patterns["taste_support"], "month"),
        "contributors": taste_contributors(tables), "contexts": contexts, "end_reasons": records(reasons, "reason")}


def options(window, kind, query=""):
    if kind == "artist":
        data = window[window.qualified].groupby("artist").size().sort_values(ascending=False)
        items = [{"id": name, "label": name, "plays": int(n)} for name, n in data.items()]
    else:
        data = window.groupby("uri").agg(track=("track", "last"), artist=("artist", "last"), plays=("qualified", "sum")).sort_values("plays", ascending=False)
        items = [{"id": uri, "label": r.track + " — " + r.artist, "plays": int(r.plays)} for uri, r in data.iterrows()]
    return [x for x in items if normalized(query) in normalized(x["label"])][:100]


def timeline(window, ids, kind="song", bucket="month", metric="plays"):
    if kind not in ("song", "artist") or bucket not in ("day", "week", "month") or metric not in ("plays", "hours", "skip_rate", "share"):
        raise ValueError("Invalid timeline selection.")
    frequency = {"day": "D", "week": "W-MON", "month": "MS"}[bucket]
    frame = window.copy()
    field = "uri" if kind == "song" else "artist"
    seen = frame.set_index("ts").resample(frequency).size()
    totals = frame.set_index("ts").resample(frequency).qualified.sum()
    labels = frame.drop_duplicates("uri", keep="last").set_index("uri").track + " — " + frame.drop_duplicates("uri", keep="last").set_index("uri").artist
    traces = []
    for key in ids[:12]:
        part = frame[frame[field] == key].set_index("ts")
        if part.empty:
            continue
        series = part.resample(frequency).skipped.mean() if metric == "skip_rate" else part.resample(frequency)["qualified" if metric in ("plays", "share") else "hours"].sum()
        series = series.reindex(seen.index, fill_value=np.nan if metric == "skip_rate" else 0).where(seen > 0)
        if metric == "share":
            series = series / totals.replace(0, np.nan)
        traces.append({"name": labels.get(key, key) if kind == "song" else key,
            "x": [str(t.date()) for t in series.index], "y": json.loads(series.to_json(orient="values", date_format="iso"))})
    return traces


def ml_views(window, stop, quiet=90, limit=30, method="popularity", groups=2):
    patterns = listening_patterns(window, summarize(window, window))
    clusters, info = cluster_songs(patterns["tracks"], groups)
    ranked, rec_info = recommend(window, stop, quiet, limit, method)
    daily, unusual, anomaly_info = outliers(window)
    profiles = clusters.groupby("group")[["plays", "mean_seconds", "forward_rate", "peak_day_share", "max_run"]].median() if not clusters.empty else pd.DataFrame()
    if not profiles.empty:
        profiles["name"] = profiles.index.map({r["group"]: r["name"] for r in info["descriptions"]})
    return {"cluster_info": info, "clusters": records(clusters[["label", "group", "x", "y", "plays", "skip_rate"]], "id") if not clusters.empty else [],
        "profiles": records(profiles, "group") if not profiles.empty else [], "recommendation_info": rec_info,
        "recommendations": records(ranked[["label", "score", "reason"]]) if not ranked.empty else [],
        "daily": records(daily, "day"), "anomalies": records(unusual, "day"), "anomaly_info": anomaly_info}


def predict_next(window, context, limit=10):
    model = fit_next(steps(window))
    labels = window.drop_duplicates("uri", keep="last").set_index("uri").apply(lambda r: r.track + " — " + r.artist, axis=1)
    rank = next_ranking(model, context, limit)
    counts = model["first"].get(context[-1], {}) if context else {}
    return [{"song": labels.get(s, s), "score": round(score, 3), "observed_pair_count": counts.get(s, 0)} for s, score in rank]
