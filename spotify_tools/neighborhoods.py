"""Latent song/artist neighborhoods from shared listening sessions."""
import numpy as np
import pandas as pd
from scipy import sparse
from sklearn.cluster import KMeans
from sklearn.decomposition import TruncatedSVD, PCA
from sklearn.metrics import silhouette_score, adjusted_rand_score
from sklearn.preprocessing import normalize, MultiLabelBinarizer
from sklearn.feature_extraction.text import TfidfTransformer
from .affinity import incidence


def item_names(data, field):
    names = data.drop_duplicates(field, keep="last").set_index(field, drop=False)
    labels = names.track + " — " + names.artist if field == "uri" else names.artist
    return labels, names.artist


def embed_sessions(x, dimensions=8):
    features = TfidfTransformer().fit_transform(x.T)
    svd = TruncatedSVD(n_components=min(dimensions, min(features.shape) - 1), random_state=0)
    return normalize(svd.fit_transform(features)), float(svd.explained_variance_ratio_.sum())


def session_vectors(data, field="artist", metadata=None, genre_weight=0, dimensions=8, minimum=5):
    x, items = incidence(data, field=field, minimum=minimum)
    if min(x.shape) < 8:
        return None, items, x, 0
    # Items are documents; sessions are features. Very broad sessions have lower IDF.
    latent, _ = embed_sessions(x, dimensions)
    coverage = 0
    if genre_weight and metadata:
        _, artists = item_names(data, field)
        genres = [metadata.get(artists[key], {}).get("genres", []) for key in items]
        coverage = sum(bool(g) for g in genres)
        encoded = MultiLabelBinarizer(sparse_output=True).fit_transform(genres)
        if encoded.shape[1]:
            latent = normalize(sparse.hstack([sparse.csr_matrix(latent * np.sqrt(1 - genre_weight)), normalize(encoded) * np.sqrt(genre_weight)])).toarray()
    return latent, items, x, coverage


def cluster_separation(vectors, labels):
    groups = np.unique(labels)
    if not 1 < len(groups) < len(labels):
        return None
    chosen = np.arange(len(labels))
    if len(chosen) > 1000:
        required = np.array([np.flatnonzero(labels == group)[0] for group in groups])
        remaining = np.setdiff1d(chosen, required)
        chosen = np.r_[required, np.random.default_rng(0).choice(remaining, 1000 - len(required), replace=False)]
    return float(silhouette_score(vectors[chosen], labels[chosen]))


def cluster_items(data, groups=5, metadata=None, genre_weight=0, dimensions=8, field="artist", minimum=5):
    if not 2 <= groups <= 8 or not 0 <= genre_weight <= .5 or dimensions not in (8, 16, 24, 40) or field not in ("artist", "uri") or not 3 <= minimum <= 100:
        raise ValueError("Use artist/song maps, 2–8 groups, 0–0.5 genre weight, 3–100 sessions and 8/16/24/40 dimensions.")
    vectors, items, x, coverage = session_vectors(data, field, metadata, genre_weight, dimensions, minimum)
    if vectors is None or len(items) < groups * 2:
        return {"rows": [], "profiles": [], "note": f"Need eight items with {minimum} qualifying sessions each, and twice as many items as groups."}
    if len(np.unique(np.round(vectors, 8), axis=0)) < groups:
        return {"rows": [], "profiles": [], "note": "Too few distinct session patterns for that many groups. Reduce the group count or expand the dates."}
    fitted = KMeans(n_clusters=groups, n_init=10, random_state=0).fit(vectors)
    alternate = KMeans(n_clusters=groups, n_init=10, random_state=17).fit_predict(vectors)
    xy = PCA(n_components=2, random_state=0).fit_transform(vectors)
    frequency = np.asarray(x.sum(axis=0)).ravel()
    plays = data[data.qualified][field].value_counts(); labels, artists = item_names(data, field)
    rows = [{"id": str(key), "label": labels[key], "artist": artists[key], "group": int(fitted.labels_[i]) + 1,
        "x": float(xy[i, 0]), "y": float(xy[i, 1]), "sessions": int(frequency[i]), "plays": int(plays.get(key, 0)),
        "genres": ", ".join((metadata or {}).get(artists[key], {}).get("genres", []))} for i, key in enumerate(items)]
    table = pd.DataFrame(rows)
    profiles = [{"group": int(group), "items": len(part), "examples": "; ".join(part.nlargest(4, "sessions").label),
        "sessions_median": float(part.sessions.median())} for group, part in table.groupby("group")]
    separation = cluster_separation(vectors, fitted.labels_)
    return {"rows": rows, "profiles": profiles, "silhouette": separation,
        "seed_ari": float(adjusted_rand_score(fitted.labels_, alternate)), "metadata_items": coverage, "dimensions": dimensions,
        "note": f"Items need {minimum} qualifying sessions. TF–IDF + {dimensions}-dimensional-or-smaller SVD + k-means; chart is a 2D projection. Similarity reflects shared sessions, including albums and playlists. Seed agreement is repeatability, not proof of musical quality. Current artist genres are optional descriptive features; song genre tags are inherited from the primary artist and do not describe each recording. No external metadata enters historical prediction tests."}


def item_neighbors(data, key, limit=20, field="artist", minimum=3):
    x, items = incidence(data, field=field, minimum=minimum)
    if key not in items:
        return []
    index = items.get_loc(key); labels, artists = item_names(data, field)
    shared = (x[:, index].T @ x).toarray().ravel()
    frequency = np.asarray(x.sum(axis=0)).ravel()
    score = shared / np.sqrt(frequency[index] * frequency) * shared / (shared + 3)
    score[index] = 0
    ids = sorted(np.flatnonzero(shared >= 3), key=lambda i: (-score[i], str(items[i])))
    return [{"id": str(items[i]), "label": labels[items[i]], "shared_sessions": int(shared[i]), "score": float(score[i]),
        "conditional_share": float(shared[i] / frequency[index])} for i in ids if i != index][:limit]
