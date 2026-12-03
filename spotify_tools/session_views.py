"""Dashboard adapters for sessions, recurrence, relationships and artist groups."""
from pathlib import Path
import numpy as np
import pandas as pd
from .sessions import sessionize, session_summary
from .consistency import consistency
from .affinity import fit_affinity, rank_affinity, pair_details, strongest_seed, selected_matrix
from .neighborhoods import cluster_items, item_neighbors
from .dashboard_data import records
from .public_data import read_context
from .session_evaluation import evaluate_sessions


def context_path(path):
    path = Path(path).expanduser()
    return (path if path.is_dir() else path.parent) / "analysis" / "public_context.json"


def settings(args):
    gap, minimum = float(args.get("gap", 5)), int(args.get("minimum", 3))
    reach = int(args.get("reach", 12))
    if not 0 <= gap <= 60 or not 1 <= minimum <= 100 or not 1 <= reach <= 30:
        raise ValueError("Use 0–60 minutes, 1–100 supporting sessions and 1–30 sequence steps.")
    return gap, minimum, reach


def session_view(window, args, limit, **_):
    gap, _, _ = settings(args); data = sessionize(window, gap)
    summary = session_summary(data)
    # Histograms retain the full population while the table respects Top K.
    return {"gap": gap, "rows": records(summary.nlargest(limit, "plays"), "id"),
        "histogram": summary.loc[summary.plays >= 2, "listening_minutes"].round(2).to_list(),
        "summary": {"sessions": len(summary), "multi_song_sessions": int((summary.songs >= 2).sum()),
            "median_minutes": float(summary.listening_minutes.median()), "unknown_duration": int(window.ms.isna().sum())},
        "boundaries": data.loc[data.boundary.ne("Linked"), "boundary"].value_counts().to_dict(),
        "note": f"A session permits at most {gap:g} minutes of estimated silence. Short plays remain inside sessions. Ties, overlaps over 30 seconds and longer gaps split them. Export timestamps are playback ends; unknown API durations use timestamp gaps. Range edges can truncate sessions. Inclusion follows recorded timestamps; full song durations can straddle a date boundary. A long session can be unattended playback."}


def session_detail(window, args, **_):
    data = sessionize(window, settings(args)[0]); chosen = data[data.session.eq(int(args.get("session", 0)))]
    if chosen.empty:
        raise ValueError("Select a session in the current range.")
    actual = session_summary(chosen).iloc[0]
    for key in ("start", "end"):
        if args.get("session_" + key) and pd.Timestamp(args["session_" + key]) != actual[key]:
            raise ValueError("Session boundaries changed. Refresh the session table and select again.")
    chosen = chosen.assign(seconds=chosen.ms / 1000)
    return {"rows": records(chosen[["ts", "estimated_start", "track", "artist", "seconds", "qualified", "reason_end", "shuffle", "uri"]]),
        "summary": records(session_summary(chosen), "id")[0]}


def pair_sessions_view(window, args, ids, limit, **_):
    ids = set(ids)
    if len(ids) < 2:
        raise ValueError("Select at least two different songs to inspect shared sessions.")
    gap = settings(args)[0]; data = sessionize(window, gap)
    count = data[data.qualified & data.uri.isin(ids)].groupby("session").uri.nunique()
    shared = data[data.session.isin(count.index[count.eq(len(ids))])]
    summary = session_summary(shared) if len(shared) else pd.DataFrame()
    return {"rows": records(summary.sort_values("end", ascending=False).head(limit), "id") if len(summary) else [],
        "gap": gap, "total": len(summary), "note": "Sessions containing qualifying plays of every selected song, ordered by most recent end. Click one to inspect the saved events."}


def consistency_view(window, args, limit, **_):
    kind = args.get("kind", "song")
    result = consistency(window, kind, args.get("since_first") == "true")
    if result.empty:
        return {"rows": [], "points": [], "note": "No qualifying plays in this range."}
    minimum = int(args.get("min_plays", 5))
    if not 1 <= minimum <= 10000:
        raise ValueError("Minimum plays must be 1–10000.")
    eligible = result[result.plays >= minimum]
    return {"rows": records(eligible.head(limit), "id"), "points": records(eligible.nlargest(1000, "plays"), "id"), "insight": consistency_insight(eligible),
        "note": "Consistency = effective weeks ÷ observed eligible weeks. Effective weeks = total plays² ÷ sum of weekly plays². It reaches 1 only with equal listening every eligible week. Active-week coverage measures recurrence; evenness measures how balanced the active weeks are. Weeks without any saved events are unknown and excluded; an observed week is not necessarily complete. First/last weeks may be partial. Low support means fewer than 10 plays or eight eligible weeks."}


def consistency_insight(table):
    supported = table[(table.plays >= 20) & ~table.limited_support]
    if len(supported) < 2:
        return "Use a longer range to distinguish sustained favorites from short bursts with more evidence."
    steady = supported.iloc[0]
    peers = supported[supported.plays.between(steady.plays * .5, steady.plays * 2)]
    burst = peers.sort_values("peak_week_share", ascending=False).iloc[0]
    return (f"{steady.label} appears in {steady.active_weeks} weeks, with {steady.effective_weeks:.1f} effective weeks. "
        f"Among songs/artists with broadly similar play counts, {burst.label} concentrates {burst.peak_week_share:.0%} of plays in its busiest week. "
        "This comparison describes the selected recorded history; it does not measure preference strength.")


def related_view(window, args, limit, ids, **_):
    if not ids:
        raise ValueError("Select one or more songs in the explorer first.")
    gap, minimum, reach = settings(args); model = fit_affinity(sessionize(window, gap), minimum, reach, half_life=int(args.get("half_life", 0)))
    method = args.get("method", "distance")
    rank = rank_affinity(model, ids, method, limit)
    names = window.drop_duplicates("uri", keep="last").set_index("uri")
    rows = []
    for key, score in rank:
        seed, support = strongest_seed(model, ids, key, method)
        rows.append({"id": key, "label": names.loc[key, "track"] + " — " + names.loc[key, "artist"], "score": score,
            "strongest_seed": names.loc[seed, "track"] + " — " + names.loc[seed, "artist"], "supporting_seeds": support, **pair_details(model, seed, key)})
    matrix = selected_matrix(model, ids, method)
    matrix["labels"] = [names.loc[key, "track"] + " — " + names.loc[key, "artist"] for key in matrix["ids"]]
    return {"rows": rows, "matrix": matrix, "known_seeds": sum(key in model["index"] for key in ids), "eligible_songs": len(model["items"]),
        "note": f"Relationship memory half-life: {model['half_life'] or 'no decay'} days. Pair counts remain undiscounted. Overlap discounts broad sessions and normalizes song frequency. Distance uses the closest 1/d encounter per pair per session, within the selected step horizon; repeated loops cannot pile up credit. Both shrink low-support pairs by shared sessions/(shared sessions+3). Multiple seeds weight later selections more strongly. Pair statistics refer to the strongest contributing seed, which is shown beside each recommendation. Lift is a ratio against independence, not a probability or causal effect."}


def playlist_view(window, args, limit, ids, **_):
    if not ids:
        raise ValueError("Select seed songs in the explorer first.")
    gap, minimum, reach = settings(args); model = fit_affinity(sessionize(window, gap), minimum, reach, half_life=int(args.get("half_life", 0)))
    method = args.get("method", "distance"); diversity = float(args.get("diversity", .35))
    steady = float(args.get("steadiness", 0))
    if not 0 <= diversity <= 1 or not 0 <= steady <= 1:
        raise ValueError("Diversity and steadiness must be between 0 and 1.")
    names = window.drop_duplicates("uri", keep="last").set_index("uri")
    if any(key not in names.index for key in ids):
        raise ValueError("Seed songs must exist in the selected dates.")
    chosen, rows = list(dict.fromkeys(ids)), []
    artists = names.loc[chosen].artist.value_counts().to_dict()
    recurrence = consistency(window).consistency if window.qualified.any() else pd.Series(dtype=float)
    for step in range(min(limit, 100)):
        rank = rank_affinity(model, chosen[-3:], method, 100, exclude=chosen)
        if not rank:
            break
        scored = [(key, score * (1 - steady + steady * np.sqrt(recurrence.get(key, 0))) / (1 + diversity * artists.get(names.loc[key, "artist"], 0))) for key, score in rank]
        key, score = max(scored, key=lambda pair: (pair[1], pair[0]))
        row = names.loc[key]; artist = row.artist
        seed, support = strongest_seed(model, chosen[-3:], key, method)
        rows.append({"position": step + 1, "id": key, "uri": row.spotify_uri,
            "track": row.track, "artist": artist, "score": score, "consistency": float(recurrence.get(key, 0)), "from_song": names.loc[chosen[-1], "track"],
            "connected_by": names.loc[seed, "track"], "supporting_seeds": support, **pair_details(model, seed, key)})
        chosen.append(key); artists[artist] = artists.get(artist, 0) + 1
    return {"rows": rows, "summary": {"songs": len(rows), "artists": len({r["artist"] for r in rows}),
        "mean_consistency": float(np.mean([r["consistency"] for r in rows])) if rows else None}, "note": "A local playlist draft, with at most 100 new songs. Each choice uses the last three songs, excludes songs already chosen and penalizes repeated artists by the diversity setting. Optional steadiness multiplies affinity by (1−weight)+weight×√consistency; it favors songs spread across observed weeks. Scores are affinities, not probabilities. Download the draft; Terminal session tools can create it as a private Spotify playlist after preview."}


def artist_view(window, args, limit, path, ids, **_):
    data = sessionize(window, settings(args)[0]); metadata = read_context(context_path(path))["artists"]
    field = "uri" if args.get("kind") == "song" else "artist"
    minimum = int(args.get("map_minimum", 5))
    result = cluster_items(data, int(args.get("artist_groups", 5)), metadata, float(args.get("genre_weight", 0)), int(args.get("dimensions", 8)), field, minimum)
    result["neighbors"] = item_neighbors(data, ids[-1], limit, field, minimum) if ids else []
    return result


VIEWS = {"sessions": session_view, "session-detail": session_detail, "pair-sessions": pair_sessions_view, "consistency": consistency_view,
    "relationships": related_view, "session-playlist": playlist_view, "artist-groups": artist_view,
    "session-evaluate": lambda window, args, **_: evaluate_sessions(window, settings(args)[0], control=args.get("control") == "true", minimum=settings(args)[1], reach=settings(args)[2], half_life=int(args.get("half_life", 0)))}
