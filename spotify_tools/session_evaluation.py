"""Chronological session-continuation tests with matched baselines and order controls."""
import numpy as np
import pandas as pd
from .sessions import sessionize, distinct_steps
from .affinity import fit_affinity, rank_affinity
from .sequences import fit_next, next_ranking, day_bootstrap_lift


def continuation_samples(data):
    result = []
    for _, group in distinct_steps(data).groupby("session", sort=False):
        songs = group.uri.to_list()
        if len(songs) < 3:
            continue
        context = songs[:2]
        future = group.iloc[2:]
        future = future[~future.uri.isin(context)]
        if len(future):
            remainder = list(dict.fromkeys(future.uri))
            result.append((context, remainder, future.day.iloc[0], future.shuffle.iloc[0]))
    return result


def score_continuations(samples, model, markov, popular, recent, method, k=10):
    rows = []
    for context, remaining, day, shuffle in samples:
        if method in ("Popularity", "Recent popularity"):
            pred = [s for s in (recent if method.startswith("Recent") else popular) if s not in context][:k]
        elif method == "Markov 2":
            pred = [s for s, _ in next_ranking(markov, context, k + len(context)) if s not in context][:k]
        else:
            pred = [s for s, _ in rank_affinity(model, context, method, k)]
        target = remaining[0]
        rank = pred.index(target) + 1 if target in pred else 0
        rows.append({"hit": int(bool(rank)), "rr": 1 / rank if rank else 0,
            "recall": len(set(pred) & set(remaining)) / len(remaining), "day": day,
            "precision": len(set(pred) & set(remaining)) / k, "prediction_count": len(pred),
            "covered": target in model["index"], "shuffle": "On" if shuffle is True else "Off" if shuffle is False else "Unknown"})
    return pd.DataFrame(rows)


def shuffle_training(train, field, seed=7):
    """Preserve group membership and event slots; permute only qualifying song identities."""
    shuffled = train.copy(); rng = np.random.default_rng(seed)
    qualified = shuffled.loc[shuffled.qualified]
    values = qualified.uri.to_numpy(copy=True)
    for indices in qualified.groupby(field, sort=False).indices.values():
        values[indices] = rng.permutation(values[indices])
    shuffled.loc[shuffled.qualified, "uri"] = values
    return shuffled


def evaluate_sessions(window, gap_minutes=5, folds=3, control=False, minimum=3, reach=12, half_life=0):
    data = sessionize(window, gap_minutes)
    ranges = data.groupby("session").ts.agg(["min", "max"])
    if len(data) < 500 or (data.ts.max() - data.ts.min()).days < 14:
        return {"rows": [], "breakdown": [], "note": "Need 500 events spanning at least 14 days for session continuation tests."}
    dates = data.ts.drop_duplicates().sort_values()
    cuts = sorted({dates.iloc[int((len(dates) - 1) * fraction)].normalize() for fraction in np.linspace(.5, .85, folds)})
    rows, breakdown = [], []
    for i, cut in enumerate(cuts):
        stop = min(cut + pd.DateOffset(days=90), cuts[i + 1] if i + 1 < len(cuts) else data.ts.max() + pd.Timedelta(microseconds=1))
        train = data[data.session.isin(ranges.index[ranges["max"] < cut])]
        test = data[data.session.isin(ranges.index[(ranges["min"] >= cut) & (ranges["max"] < stop)])]
        samples = continuation_samples(test)
        if not samples or train.qualified.sum() < 100:
            continue
        model = fit_affinity(train, minimum, reach, details=False, half_life=half_life, as_of=cut)
        markov = fit_next(distinct_steps(train))
        popular = train[train.qualified].uri.value_counts().index.to_list()
        recent = train[train.qualified & (train.ts >= cut - pd.DateOffset(days=30))].uri.value_counts().index.to_list()
        methods = ["Popularity", "Recent popularity", "Markov 2", "overlap", "distance", "hybrid"]
        controls = {}
        if control:
            for field, label in (("month", "Within-month shuffle"), ("session", "Within-session shuffle")):
                controls[label] = fit_affinity(shuffle_training(train, field), minimum, reach, details=False, half_life=half_life, as_of=cut)
            methods.extend(controls)
        for method in methods:
            selected = controls.get(method, model)
            scored = score_continuations(samples, selected, markov, popular, recent, "distance" if method in controls else method)
            if method == "Recent popularity":
                baseline = scored
            extra = day_bootstrap_lift(scored, baseline) if method not in ("Popularity", "Recent popularity") else {}
            rows.append({"cutoff": str(cut.date()), "through_exclusive": str(stop), "method": method,
                "samples": len(samples), "train_sessions": train.session.nunique(), "hit_at_10": float(scored.hit.mean()),
                "mrr_at_10": float(scored.rr.mean()), "remainder_recall": float(scored.recall.mean()),
                "precision_at_10": float(scored.precision.mean()), "mean_predictions": float(scored.prediction_count.mean()),
                "vocabulary_coverage": float(scored.covered.mean()), **extra})
            for flag, part in scored.groupby("shuffle"):
                breakdown.append({"cutoff": str(cut.date()), "method": method, "shuffle": flag, "samples": len(part), "hit_at_10": float(part.hit.mean())})
    return {"rows": rows, "breakdown": breakdown, "settings": {"gap_minutes": gap_minutes, "minimum_sessions": minimum, "distance_horizon": reach, "half_life_days": half_life}, "note": f"Gap {gap_minutes:g} min; song support ≥{minimum} sessions; distance horizon {reach} steps; affinity half-life {half_life or 'none'} days. Train only on sessions ending before each cutoff; test only complete later sessions, up to 90 days. Observe the first two distinct steps, predict the next song not already in that prefix and recall of the remaining unique songs. All methods exclude prefix songs; unknown targets count as misses. No fallback is added to affinity scores. The item vocabulary uses the selected minimum training-session count. Lift uses a 95% day-block bootstrap. Controls preserve each month’s song counts or each session’s song membership while randomizing song positions. Current external metadata is excluded. Model choices have been informed by this history; these are exploratory backtests."}
