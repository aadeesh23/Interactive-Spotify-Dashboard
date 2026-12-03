"""Reproducibility and session-resampling checks for artist neighborhoods."""
import numpy as np
from sklearn.cluster import KMeans
from sklearn.metrics import adjusted_rand_score
from .affinity import incidence
from .neighborhoods import embed_sessions, cluster_separation
from .sessions import sessionize


def validate_neighborhoods(data, dimensions=8, field="artist", minimum=5):
    if dimensions not in (8, 16, 24, 40) or field not in ("artist", "uri") or not 3 <= minimum <= 100:
        raise ValueError("Use 8, 16, 24 or 40 map dimensions.")
    x, artists = incidence(data, field=field, minimum=minimum)
    if min(x.shape) < 16:
        return {"rows": [], "note": "Need at least 16 items meeting the session-support threshold for the group-count comparison."}
    vectors, explained = embed_sessions(x, dimensions)
    distinct = len(np.unique(np.round(vectors, 8), axis=0))
    if distinct < 2:
        return {"rows": [], "note": "Not enough distinct shared-session patterns to compare groups."}
    rng = np.random.default_rng(21); bootstraps = []
    for _ in range(3):
        resampled = x[rng.integers(0, x.shape[0], size=x.shape[0])]
        retained = np.asarray(resampled.sum(axis=0)).ravel() >= 3
        if retained.sum() < 4:
            continue
        embedded, _ = embed_sessions(resampled[:, retained], dimensions)
        bootstraps.append((retained, embedded))
    rows = []
    for groups in range(2, min(8, distinct) + 1):
        base = KMeans(n_clusters=groups, n_init=10, random_state=0).fit_predict(vectors)
        seeds = [adjusted_rand_score(base, KMeans(n_clusters=groups, n_init=10, random_state=seed).fit_predict(vectors)) for seed in (17, 41)]
        resampling = [adjusted_rand_score(base[mask], KMeans(n_clusters=groups, n_init=10, random_state=0).fit_predict(v)) for mask, v in bootstraps if len(v) >= groups * 2 and len(np.unique(np.round(v, 8), axis=0)) >= groups]
        rows.append({"groups": groups, "items": len(artists), "silhouette": cluster_separation(vectors, base),
            "seed_ari": float(np.mean(seeds)), "bootstrap_ari": float(np.mean(resampling)) if resampling else None,
            "bootstrap_fits": len(resampling), "smallest_group": int(np.bincount(base).min()), "retained_share": float(np.mean([mask.mean() for mask, _ in bootstraps])) if bootstraps else None})
    return {"rows": rows, "explained_variance": explained,
        "note": f"Listening-only {dimensions}-dimensional-or-smaller map, without public genres. Seeds compare three initializations; resampling rebuilds TF–IDF and SVD on three bootstrapped session samples, then compares items with at least three resampled sessions. ARI=1 means identical grouping; near 0 means chance-level agreement. Separation and repeatability do not establish genre truth. Broad maps trade detail for stability."}


def artist_validation_view(window, args, **_):
    from .session_views import settings
    return validate_neighborhoods(sessionize(window, settings(args)[0]), int(args.get("dimensions", 8)),
        "uri" if args.get("kind") == "song" else "artist", int(args.get("map_minimum", 5)))
