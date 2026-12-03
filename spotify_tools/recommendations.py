"""Learn resurfacing of known favorites, using only data available at each cutoff."""
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import average_precision_score
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from .identity import normalized

FEATURES = ["log_plays", "log_age", "log_active", "forward_rate", "artist_recent", "recent_year_share"]


def candidates(frame, cutoff, quiet=90):
    past = frame[frame.ts < cutoff]
    q = past[past.qualified]
    recent = past[past.ts >= cutoff - pd.DateOffset(days=quiet)]
    old = q.groupby("uri").agg(plays=("uri", "size"), last_heard=("ts", "max"), active=("day", "nunique"),
        artist=("artist_key", "last"), label=("track", "last"), artist_name=("artist", "last"))
    old["forward_rate"] = past.groupby("uri").forward.mean()
    old = old[(old.plays >= 5) & ~old.index.isin(recent.uri)].copy()
    recent_titles = set(recent.track.map(normalized))
    old = old[~old.label.map(normalized).isin(recent_titles)]
    old["log_plays"] = np.log1p(old.plays)
    old["log_age"] = np.log1p((cutoff - old.last_heard).dt.total_seconds() / 86400)
    old["log_active"] = np.log1p(old.active)
    recent_artists = q[q.ts >= cutoff - pd.DateOffset(days=30)].artist_key.value_counts()
    old["artist_recent"] = np.log1p(old.artist.map(recent_artists).fillna(0))
    year = q[q.ts >= cutoff - pd.DateOffset(days=365)].uri.value_counts()
    old["recent_year_share"] = old.index.map(year).fillna(0) / old.plays
    old["forward_rate"] = old.forward_rate.fillna(.5)
    old["label"] = old.label + " — " + old.artist_name
    return old


def training_samples(frame, through, quiet=90, horizon=30, maximum=10):
    start = frame.ts.min().normalize() + pd.DateOffset(days=quiet + 180)
    last = through.normalize() - pd.DateOffset(days=horizon)
    if start >= last:
        return pd.DataFrame()
    cutoffs = pd.date_range(start, last, periods=maximum).normalize().unique()
    rows = []
    for cut in cutoffs:
        c = candidates(frame, cut, quiet)
        future = set(frame.loc[frame.qualified & (frame.ts >= cut) & (frame.ts < cut + pd.DateOffset(days=horizon)), "uri"])
        c["target"] = c.index.isin(future).astype(int)
        c["cutoff"] = cut
        rows.append(c)
    return pd.concat(rows) if rows else pd.DataFrame()


def fit_resurfacing(samples, method="boosted"):
    if samples.empty or len(samples) < 200 or samples.target.sum() < 20 or samples.target.nunique() < 2:
        return None
    model = (make_pipeline(StandardScaler(), LogisticRegression(C=.1, max_iter=500)) if method == "linear" else
        HistGradientBoostingClassifier(max_iter=80, max_leaf_nodes=7, l2_regularization=5,
            learning_rate=.06, random_state=0, early_stopping=False))
    return model.fit(samples[FEATURES], samples.target)


def ranked_candidates(current, model, limit=20):
    result = current.copy()
    if result.empty:
        return result
    result["score"] = model.predict_proba(result[FEATURES])[:, 1] if model is not None else result.log_plays
    result["reason"] = result.apply(lambda r: f"{int(r.plays)} earlier plays · last heard {r.last_heard.date()} · {round(np.expm1(r.artist_recent))} recent artist plays", axis=1)
    return result.sort_values(["score", "plays"], ascending=False).head(limit)


def recommend(frame, end, quiet=90, limit=20, method="popularity"):
    samples = training_samples(frame, end, quiet) if method != "popularity" else pd.DataFrame()
    model = fit_resurfacing(samples, "linear" if method == "linear" else "boosted") if method in ("boosted", "linear") else None
    current = candidates(frame, end, quiet)
    ranked = ranked_candidates(current, model, limit)
    return ranked, {"model": ("Regularized resurfacing" if method == "linear" else "Gradient boosted resurfacing") if model is not None else "Earlier popularity",
        "fallback_reason": "Need at least 200 training examples and 20 positive returns; using earlier popularity." if method != "popularity" and model is None else "",
        "training_rows": len(samples), "positive_examples": int(samples.target.sum()) if not samples.empty else 0,
        "candidates": len(current), "quiet_days": quiet, "horizon_days": 30,
        "note": f"Ranks previously heard favorites; {quiet} quiet days and a 30-day prediction horizon. Popularity is the default because learned models did not consistently win across eras. Select a learned model to inspect its ranking. Scores are relative, not calibrated probabilities. Only selected-range history is used; no unheard music."}


def evaluate_recommendations(frame, quiet=90, k=20):
    first, last = frame.ts.min(), frame.ts.max()
    if (last - first).days < 730:
        return {"folds": [], "note": "Need two years of history inside this range for resurfacing backtests; descriptive rediscovery still works."}
    cutoffs = pd.date_range(first + (last - first) * .55, last - pd.DateOffset(days=31), periods=4).normalize().unique()
    rows = []
    for cut in cutoffs:
        current = candidates(frame, cut, quiet)
        if len(current) < k:
            continue
        samples = training_samples(frame, cut, quiet)
        model = fit_resurfacing(samples)
        linear = fit_resurfacing(samples, "linear")
        future = set(frame.loc[frame.qualified & (frame.ts >= cut) & (frame.ts < cut + pd.DateOffset(days=30)), "uri"])
        target = current.index.isin(future).astype(int)
        scores = {"Earlier popularity": current.log_plays, "Recent artist affinity": current.artist_recent + .1 * current.log_plays}
        if model is not None:
            scores["Gradient boosted resurfacing"] = model.predict_proba(current[FEATURES])[:, 1]
        if linear is not None:
            scores["Regularized resurfacing"] = linear.predict_proba(current[FEATURES])[:, 1]
        for name, values in scores.items():
            indices = np.argsort(-np.asarray(values), kind="stable")[:k]
            hits = int(target[indices].sum())
            rows.append({"cutoff": str(cut.date()), "model": name, "candidates": len(current), "returned": int(target.sum()),
                "hits": hits, "k": len(indices), "precision_at_20": hits / len(indices),
                "recall_at_20": hits / target.sum() if target.sum() else None,
                "average_precision": float(average_precision_score(target, values)) if target.sum() else None,
                "training_rows": len(samples), "training_positive": int(samples.target.sum()) if not samples.empty else 0})
    return {"folds": rows, "note": "Four chronological 30-day tests; labels for training end before each cutoff. Candidates have ≥5 plays and no events in the prior 90 days. Baselines see the same candidates. Absence in the export is not proof of not listening."}
