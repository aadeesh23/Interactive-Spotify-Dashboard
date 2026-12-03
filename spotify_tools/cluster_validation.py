"""Behavior-cluster stability checks; no predictive quality claim."""
import numpy as np
from sklearn.cluster import KMeans
from sklearn.metrics import silhouette_score, adjusted_rand_score
from sklearn.preprocessing import StandardScaler


def feature_matrix(tracks):
    eligible = tracks[(tracks.plays >= 5) & (tracks.forward_known >= 5)].copy()
    names = ["plays", "mean_seconds", "active_days", "max_run", "forward_rate", "peak_day_share"]
    features = eligible[names].astype(float)
    if len(features) < 12:
        return eligible.iloc[:0], np.empty((0, len(names))), names
    features[names[:4]] = np.log1p(features[names[:4]])
    return eligible, StandardScaler().fit_transform(features), names


def validate_clusters(tracks):
    eligible, x, names = feature_matrix(tracks)
    if len(x) < 12 or len(np.unique(x, axis=0)) < 6:
        return {"rows": [], "note": "Not enough eligible songs or distinct behaviors to compare cluster settings."}
    rows = []
    rng = np.random.default_rng(0)
    for k in range(2, 7):
        base = KMeans(n_clusters=k, n_init=10, random_state=0).fit(x)
        seeds = [adjusted_rand_score(base.labels_, KMeans(n_clusters=k, n_init=10, random_state=s).fit_predict(x)) for s in (7, 17, 31)]
        boot = []
        for _ in range(3):
            sampled = x[rng.integers(0, len(x), len(x))]
            alternative = KMeans(n_clusters=k, n_init=10, random_state=0).fit(sampled)
            boot.append(adjusted_rand_score(base.labels_, alternative.predict(x)))
        rows.append({"groups": k, "songs": len(x), "silhouette": float(silhouette_score(x, base.labels_, sample_size=min(1500, len(x)), random_state=0)),
            "seed_ari": float(np.mean(seeds)), "bootstrap_ari": float(np.mean(boot)),
            "smallest_group": int(np.bincount(base.labels_).min())})
    return {"rows": rows, "features": names, "note": "K=2–6; three alternate seeds and three bootstrap fits each. ARI=1 means identical partitions after label matching. Separation and stability do not prove musical meaning. Groups are fitted separately for each date range."}
