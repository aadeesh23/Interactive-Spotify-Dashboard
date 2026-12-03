"""Session-bounded sequences, with consecutive repetitions collapsed."""
from collections import Counter, defaultdict
import numpy as np
import pandas as pd


def session_links(window):
    """A short/unknown-order event breaks the chain; duration-unknown API plays qualify."""
    gap = window.ts.diff().dt.total_seconds()
    return gap.gt(0) & gap.le(1800) & window.qualified & window.qualified.shift(fill_value=False)


def steps(window):
    linked = session_links(window)
    data = window.assign(session=(~linked).cumsum())
    repeated = linked & data.uri.eq(data.uri.shift())
    return data.loc[data.qualified & ~repeated].copy()


def sequence_tables(window, limit=30):
    data = steps(window)
    names = window.drop_duplicates("uri", keep="last").set_index("uri")
    labels = names.track + " — " + names.artist
    ids, sessions, times = data.uri.to_numpy(), data.session.to_numpy(), data.ts.to_list()
    result = {}
    for length in (3, 4):
        count, last = Counter(), {}
        valid = np.flatnonzero(sessions[length - 1:] == sessions[:len(sessions) - length + 1]) + length - 1 if len(sessions) >= length else []
        for i in valid:
            sequence, ts = tuple(ids[i - length + 1:i + 1]), times[i]
            count[sequence] += 1
            last[sequence] = ts
        result[str(length)] = [{"sequence": " → ".join(labels.get(s, s) for s in seq), "count": n,
            "last_seen": str(last[seq]), "cycle": seq[0] == seq[-1]} for seq, n in count.most_common(limit)]
    return result


def fit_next(data):
    """Observed first/second-order Markov counts with popularity fallback."""
    first, second, popular = defaultdict(Counter), defaultdict(Counter), Counter()
    songs, sessions = data.uri.to_numpy(), data.session.to_numpy()
    popular.update(songs)
    for i in np.flatnonzero(sessions[1:] == sessions[:-1]) + 1:
        first[songs[i - 1]][songs[i]] += 1
        if i > 1 and sessions[i] == sessions[i - 2]:
            second[tuple(songs[i - 2:i])][songs[i]] += 1
    return {"first": first, "second": second, "popular": popular,
            "total": sum(popular.values()) or 1, "top": popular.most_common(101)}


def next_ranking(model, context, k=10, order=2):
    popular = model["popular"]
    counts = model["first"].get(context[-1], {}) if context else {}
    if order == 2 and len(context) >= 2:
        higher = model["second"].get(tuple(context[-2:]), {})
        if sum(higher.values()) >= 3:
            counts = higher
    # Three pseudo-observations from the global prior reduce one-off certainty.
    total = model["total"]
    candidates = set(counts) | {s for s, _ in model["top"][:k + 1]}
    scored = [(s, counts.get(s, 0) + 3 * popular[s] / total) for s in candidates if not context or s != context[-1]]
    return sorted(scored, key=lambda x: (-x[1], x[0]))[:k]


def score_next(model, samples, method, recent, k):
    rows, cache = [], {}
    for context, target, shuffle, day in samples:
        key = tuple(context)
        if key not in cache:
            cache[key] = ([s for s in recent if s != context[-1]][:k] if method == "Recent popularity" else
                [s for s, _ in model["top"] if s != context[-1]][:k] if method == "Popularity" else
                [s for s, _ in next_ranking(model, context, k, int(method[-1]))])
        pred = cache[key]
        rank = pred.index(target) + 1 if target in pred else 0
        rows.append({"hit": int(bool(rank)), "rr": 1 / rank if rank else 0,
            "known": context[-1] in model["first"], "shuffle": shuffle, "day": day})
    return pd.DataFrame(rows)


def day_bootstrap_lift(scored, baseline):
    daily = scored.assign(delta=scored.hit.to_numpy() - baseline.hit.to_numpy()).groupby("day").agg(delta=("delta", "sum"), n=("hit", "size"))
    if len(daily) < 10:
        return {"lift": float(scored.hit.mean() - baseline.hit.mean()), "lift_low": None, "lift_high": None}
    sampled = np.random.default_rng(0).integers(0, len(daily), size=(500, len(daily)))
    estimates = daily.delta.to_numpy()[sampled].sum(axis=1) / daily.n.to_numpy()[sampled].sum(axis=1)
    return {"lift": float(scored.hit.mean() - baseline.hit.mean()),
        "lift_low": float(np.quantile(estimates, .025)), "lift_high": float(np.quantile(estimates, .975))}


def sequence_samples(data):
    ids, sessions = data.uri.to_numpy(), data.session.to_numpy()
    flags = data.shuffle.map({True: "Shuffle on", False: "Shuffle off"}).fillna("Unknown").to_numpy()
    days = data.day.to_numpy()
    return [(ids[i - 2:i].tolist() if i > 1 and sessions[i] == sessions[i - 2] else [ids[i - 1]], ids[i], flags[i], days[i])
        for i in np.flatnonzero(sessions[1:] == sessions[:-1]) + 1]


def evaluate_next(window, folds=4, k=10):
    data = steps(window)
    if len(data) < 500 or (data.ts.max() - data.ts.min()).days < 8:
        return {"note": "Need at least 500 sequence steps spanning eight days in this range for chronological evaluation.", "folds": []}
    dates = data.ts.sort_values().drop_duplicates()
    rows, breakdown = [], []
    cutoffs = sorted({dates.iloc[int((len(dates) - 1) * fraction)].normalize() for fraction in np.linspace(.45, .85, folds)})
    for i, cut in enumerate(cutoffs):
        stop = min(cut + pd.DateOffset(days=90), cutoffs[i + 1] if i + 1 < len(cutoffs) else data.ts.max() + pd.Timedelta(microseconds=1))
        train, test = data[data.ts < cut], data[(data.ts >= cut) & (data.ts < stop)]
        model = fit_next(train)
        recent = train[train.ts >= cut - pd.DateOffset(days=30)].uri.value_counts().index.to_list()
        # Context is only the already observed prefix of each held-out session.
        samples = sequence_samples(test)
        if not samples:
            continue
        for method in ("Popularity", "Recent popularity", "Markov 1", "Markov 2"):
            scored = score_next(model, samples, method, recent, k)
            if method == "Recent popularity":
                baseline = scored
            extra = day_bootstrap_lift(scored, baseline) if method.startswith("Markov") else {}
            rows.append({"cutoff": str(cut.date()), "through": str(stop.date()), "model": method, "samples": len(samples),
                "hit_at_10": float(scored.hit.mean()), "mrr_at_10": float(scored.rr.mean()), "known_context": float(scored.known.mean()), **extra})
            for flag, group in scored.groupby("shuffle"):
                breakdown.append({"cutoff": str(cut.date()), "model": method, "shuffle": flag, "samples": len(group), "hit_at_10": float(group.hit.mean())})
    return {"folds": rows, "shuffle_breakdown": breakdown,
        "note": "Expanding chronological training; disjoint tests of up to 90 days. Lifetime and prior-30-day popularity count distinct sequence steps, with repetitions collapsed. No self-repeat targets. Earlier test context is observed; weights stay frozen. Lift versus recent popularity has a 95% day-block bootstrap interval (500 resamples, ≥10 days). One listener's repeated observations remain dependent."}
