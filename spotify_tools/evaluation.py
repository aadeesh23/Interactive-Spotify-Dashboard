"""Repeatable real-history evaluations, shared by CLI and dashboard."""
from .analysis import summarize
from .patterns import listening_patterns
from .sequences import evaluate_next
from .recommendations import evaluate_recommendations
from .cluster_validation import validate_clusters


from .sessions import sessionize
from .session_evaluation import evaluate_sessions
from .neighborhood_validation import validate_neighborhoods

EVALUATORS = {
    "next_song": evaluate_next,
    "rediscovery": evaluate_recommendations,
    "clusters": lambda window: validate_clusters(listening_patterns(window, summarize(window, window))["tracks"]),
    "sessions": evaluate_sessions,
    "artist_groups": lambda window: validate_neighborhoods(sessionize(window)),
    "song_groups": lambda window: validate_neighborhoods(sessionize(window), field="uri"),
}


def evaluate(window, families=None):
    chosen = list(EVALUATORS if families is None else families)
    if any(name not in EVALUATORS for name in chosen):
        raise ValueError("Unknown evaluation family.")
    return {"range": {"from": str(window.ts.min()), "through": str(window.ts.max()), "events": len(window)},
        "definitions": {"identity": "Earliest observed URI metadata; normalized artist and title; version words retained",
            "behavior_feature": "Forward-button end rate; raw skip flags are inconsistent across eras",
            "sessions": "Strict sequence chains use positive adjacent gaps ≤30 min; continuous sessions use estimated silence ≤5 min, include skips, and split ambiguous timestamp order",
            "limits": "Exploratory comparisons on one listener; model choices have been informed by these historical tests"},
        **{name: EVALUATORS[name](window) for name in chosen}}


def write_evaluation(args):
    import json
    from .analysis import load_frame, select_window
    from .identity import recording_frame
    from .history import HISTORY_PATH
    from .anomalies import outliers
    frame = recording_frame(load_frame(args.history.expanduser(), args.timezone, args.min_seconds))
    _, window = select_window(frame, args.date, None if args.all_time else args.days, args.timezone, args.start, args.end)
    print(f"Testing {len(window):,} real events from {window.ts.min()} through {window.ts.max()}…", flush=True)
    result = evaluate(window)
    result["anomalies"] = outliers(window)[2]
    destination = HISTORY_PATH / "analysis" / "model_evaluation.json"
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(result, indent=2, allow_nan=False))
    for family in EVALUATORS:
        print(f"\n{family}: {result[family]['note']}")
        rows = result[family].get("folds", result[family].get("rows", []))
        for row in rows:
            print(" | ".join(f"{k}={v:.3f}" if isinstance(v, float) else f"{k}={v}" for k, v in row.items()))
    print("\nSaved evaluation:", destination)
    return destination
