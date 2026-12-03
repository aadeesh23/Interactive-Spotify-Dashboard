"""Sparse, support-aware session overlap and inverse-distance song relationships."""
import numpy as np
import pandas as pd
from scipy import sparse
from .sessions import distinct_steps


def incidence(data, field="uri", minimum=3):
    q = data[data.qualified][["session", field]].drop_duplicates()
    frequency = q[field].value_counts()
    items = pd.Index(sorted(frequency[frequency >= minimum].index))
    sessions = pd.Index(sorted(q.session.unique()))
    q = q[q[field].isin(items)]
    matrix = sparse.csr_matrix((np.ones(len(q)), (sessions.get_indexer(q.session), items.get_indexer(q[field]))), shape=(len(sessions), len(items)))
    return matrix, items


def distance_matrix(data, items, reach=12, session_weights=None):
    q = distinct_steps(data)
    ids, sessions = items.get_indexer(q.uri), q.session.to_numpy()
    pairs = []
    for distance in range(1, reach + 1):
        if len(q) <= distance:
            break
        valid = (sessions[:-distance] == sessions[distance:]) & (ids[:-distance] >= 0) & (ids[distance:] >= 0) & (ids[:-distance] != ids[distance:])
        a, b = ids[:-distance][valid], ids[distance:][valid]
        pairs.append(pd.DataFrame({"session": sessions[:-distance][valid], "a": np.minimum(a, b), "b": np.maximum(a, b), "weight": 1 / distance}))
    if not pairs:
        return sparse.csr_matrix((len(items), len(items)))
    # A repeated loop can contribute at most its closest encounter once per session.
    grouped = pd.concat(pairs, ignore_index=True).groupby(["session", "a", "b"], sort=False).weight.max()
    if session_weights is not None:
        grouped *= session_weights.reindex(grouped.index.get_level_values("session")).to_numpy()
    grouped = grouped.groupby(["a", "b"]).sum()
    rows, cols = grouped.index.get_level_values(0), grouped.index.get_level_values(1)
    matrix = sparse.csr_matrix((grouped.to_numpy(), (rows, cols)), shape=(len(items), len(items)))
    return matrix + matrix.T


def fit_affinity(data, minimum=3, reach=12, details=True, half_life=0, as_of=None):
    if half_life not in (0, 90, 365, 730):
        raise ValueError("Relationship half-life must be 0, 90, 365 or 730 days.")
    x, items = incidence(data, minimum=minimum)
    frequency = np.asarray(x.sum(axis=0)).ravel()
    last = data[data.qualified].groupby("session").ts.max()
    age = ((as_of if as_of is not None else data.ts.max()) - last).dt.total_seconds() / 86400
    weights = np.exp2(-age / half_life) if half_life else pd.Series(1., index=last.index)
    weighted_x = x.multiply(weights.to_numpy()[:, None])
    weighted_frequency = np.asarray(weighted_x.sum(axis=0)).ravel()
    support = (x.T @ weighted_x).tocsr()
    co = (x.T @ x).tocsr() if details else None
    sizes = data[data.qualified].groupby("session").uri.nunique().reindex(sorted(data.loc[data.qualified, "session"].unique())).to_numpy()
    weighted = (x.T @ x.multiply((weights.to_numpy() / np.maximum(sizes - 1, 1))[:, None])).tocsr()
    norm = np.sqrt(weighted.diagonal())
    row, col = weighted.nonzero()
    weighted.data /= np.maximum(norm[row] * norm[col], 1e-12)
    support.data /= support.data + 3
    overlap = weighted.multiply(support).tocsr()
    distance = distance_matrix(data, items, reach, weights)
    row, col = distance.nonzero()
    distance.data /= np.sqrt(weighted_frequency[row] * weighted_frequency[col])
    distance = distance.multiply(support).tocsr()
    for matrix in (overlap, distance):
        matrix.setdiag(0); matrix.eliminate_zeros(); matrix.sort_indices()
    return {"items": items, "index": {key: i for i, key in enumerate(items)}, "frequency": frequency,
        "co": co if details else None, "overlap": overlap, "distance": distance, "sessions": len(x.indptr) - 1, "reach": reach, "half_life": half_life}


def rank_affinity(model, context, method="distance", limit=30, exclude=()):
    if method not in ("distance", "overlap", "hybrid"):
        raise ValueError("Unknown relationship method.")
    if not len(model["items"]):
        return []
    scores = np.zeros(len(model["items"]))
    known = [(model["index"][key], 1 / (len(context) - i)) for i, key in enumerate(context) if key in model["index"]]
    for index, weight in known:
        if method == "hybrid":
            values = .5 * (model["distance"].getrow(index) + model["overlap"].getrow(index))
        else:
            values = model[method].getrow(index)
        scores[values.indices] += weight * values.data
    for key in set(context) | set(exclude):
        if key in model["index"]:
            scores[model["index"][key]] = 0
    chosen = np.flatnonzero(scores > 0)
    chosen = sorted(chosen, key=lambda i: (-scores[i], str(model["items"][i])))[:limit]
    return [(str(model["items"][i]), float(scores[i])) for i in chosen]


def strongest_seed(model, context, target, method="distance"):
    target_index = model["index"].get(target)
    contributions = []
    if target_index is None:
        return None, 0
    for position, key in enumerate(context):
        index = model["index"].get(key)
        if index is None:
            continue
        value = .5 * (model["distance"][index, target_index] + model["overlap"][index, target_index]) if method == "hybrid" else model[method][index, target_index]
        if value > 0:
            contributions.append((float(value) / (len(context) - position), position, key))
    return (max(contributions)[2], len(contributions)) if contributions else (None, 0)


def pair_details(model, seed, target):
    a, b = model["index"].get(seed), model["index"].get(target)
    if a is None or b is None:
        return {}
    count = float(model["co"][a, b]); left, right = model["frequency"][[a, b]]
    return {"shared_sessions": int(count), "conditional_share": count / left,
        "cosine": count / np.sqrt(left * right), "jaccard": count / (left + right - count),
        "lift_ratio": count * model["sessions"] / (left * right)}


def selected_matrix(model, ids, method="distance"):
    chosen = list(dict.fromkeys(key for key in ids if key in model["index"]))
    values, support = [], []
    for left in chosen:
        row, counts = [], []
        for right in chosen:
            i, j = model["index"][left], model["index"][right]
            score = .5 * (model["overlap"][i, j] + model["distance"][i, j]) if method == "hybrid" else model[method][i, j]
            row.append(float(score) if left != right else None)
            counts.append(int(model["co"][i, j]) if left != right else None)
        values.append(row); support.append(counts)
    return {"ids": chosen, "affinity": values, "shared_sessions": support}
