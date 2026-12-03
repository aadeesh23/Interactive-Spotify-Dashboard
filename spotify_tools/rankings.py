def rank_history(events, start, stop, min_ms=30000, limit=50):
    """Count distinct qualifying events in [start, stop), grouped by track URI."""
    totals, seen = {}, set()
    earliest = latest = None
    for event in events:
        ended, uri, duration = event["ended_at"], event["uri"], event["ms_played"]
        earliest = min(earliest, ended) if earliest else ended
        latest = max(latest, ended) if latest else ended
        if (start is not None and ended < start) or ended >= stop or (duration is not None and duration < min_ms):
            continue
        identity = (ended, uri, duration)
        if identity in seen:
            continue
        seen.add(identity)
        if uri not in totals:
            totals[uri] = {"uri": uri, "track": event["track"], "artist": event["artist"],
                           "plays": 0, "ms_played": 0, "unverified_plays": 0}
        totals[uri]["plays"] += 1
        totals[uri]["ms_played"] += duration or 0
        totals[uri]["unverified_plays"] += duration is None
    ranked = sorted(totals.values(), key=lambda row: (-row["plays"], -row["ms_played"], row["uri"]))
    return ranked[:limit], earliest, latest

