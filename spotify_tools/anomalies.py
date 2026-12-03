"""Daily behavior outliers and artist-share changes, with explicit coverage."""
import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from scipy.stats import spearmanr

DAILY_FEATURES = ["hours", "plays", "songs", "forward_rate", "concentration"]


def daily_features(window):
    q = window[window.qualified]
    daily = window.groupby("day").agg(hours=("hours", "sum"), plays=("qualified", "sum"), events=("uri", "size"),
        skip_rate=("skipped", "mean"), known_flags=("skipped", "count"), forward_rate=("forward", "mean"))
    counts = q.groupby(["day", "uri"]).size()
    daily["songs"] = counts.groupby("day").size()
    daily["concentration"] = counts.groupby("day").max() / daily.plays.replace(0, np.nan)
    return daily.fillna({"songs": 0, "concentration": 0})


def outliers(window):
    daily = daily_features(window)
    # One fitted model per calendar month, trained strictly on previous days.
    x = daily.loc[daily.plays >= 10, DAILY_FEATURES].copy()
    x[["hours", "plays", "songs"]] = np.log1p(x[["hours", "plays", "songs"]])
    daily["anomaly_score"] = np.nan
    daily["hour_ratio"] = daily.hours / daily.hours.rolling(60, min_periods=20).median().shift().replace(0, np.nan)
    checks = []
    for month in sorted(set(d[:7] for d in daily.index)):
        train = x.loc[x.index < month + "-01"].tail(365)
        target = x.loc[x.index.str.startswith(month)]
        if len(train) < 60 or target.empty:
            continue
        medians = train.median().fillna(.5)
        train, target = train.fillna(medians), target.fillna(medians)
        model = IsolationForest(n_estimators=80, random_state=0, n_jobs=1).fit(train)
        score = -model.score_samples(target)
        daily.loc[target.index, "anomaly_score"] = score
        if len(target) >= 10:
            alternate = IsolationForest(n_estimators=80, random_state=17, n_jobs=1).fit(train)
            rho = spearmanr(score, -alternate.score_samples(target)).statistic
            if np.isfinite(rho):
                checks.append(float(rho))
    ranked = daily.dropna(subset=["anomaly_score"]).nlargest(30, "anomaly_score").copy()
    ranked["reason"] = [f"{r.hours:.1f} hours · {int(r.plays)} plays · {int(r.songs)} songs · {r.concentration:.0%} in most-played song" for r in ranked.itertuples()]
    return daily, ranked, {"scored_days": int(daily.anomaly_score.notna().sum()), "observed_days": len(daily),
        "sparse_days": int((daily.plays < 10).sum()),
        "seed_rank_correlation": float(np.median(checks)) if checks else None,
        "note": "Isolation Forest scores active listening days (≥10 qualifying plays). Sparse days are excluded because partial records can mimic quiet listening. Each month trains on the previous 365 eligible days (minimum 60); missing forward-button rates use past-training medians. Missing days are not assumed silent. Scores describe unusual behavior, not a medical state or proven anomaly."}


def taste_contributors(tables):
    monthly = tables["artist_month"]
    shares = monthly.div(monthly.sum(axis=1).replace(0, np.nan), axis=0)
    rows = []
    for i in range(1, len(shares)):
        before, after = shares.iloc[i - 1], shares.iloc[i]
        if before.isna().all() or after.isna().all():
            continue
        delta = (after - before).dropna()
        for artist in delta.abs().nlargest(5).index:
            rows.append({"month": shares.index[i], "artist": artist, "share_before": before[artist],
                "share_after": after[artist], "change": delta[artist], "plays_before": int(monthly.iloc[i - 1].sum()),
                "plays_after": int(monthly.iloc[i].sum())})
    return rows
