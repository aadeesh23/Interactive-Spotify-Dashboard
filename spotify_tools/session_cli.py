"""Interactive session analysis and optional public-data collection."""
import json
from .cli import prompt_value
from .analysis import load_frame, select_window
from .identity import recording_frame
from .dashboard_data import options
from .session_views import VIEWS, context_path
from .public_data import enrich_artists, fetch_pageviews, read_context, write_context, artist_context, PublicClient


def selected_window(args):
    frame = recording_frame(load_frame(args.history.expanduser(), args.timezone, args.min_seconds))
    return select_window(frame, args.date, None if args.all_time else args.days, args.timezone, args.start, args.end)[1]


def choose_seeds(window, kind="song"):
    chosen = []
    while True:
        query = prompt_value(f"Search {kind}, or done", "done")
        if query == "done":
            return chosen
        matches = options(window, kind, query)[:20]
        for i, row in enumerate(matches, 1):
            print(f"{i}. {row['label']} ({row['plays']} plays)")
        if not matches:
            print("No matches."); continue
        number = prompt_value("Choose number, or 0 to search again", 1, int, lambda n: 0 <= n <= len(matches))
        if number:
            key = matches[number - 1]["id"]
            if key not in chosen:
                chosen.append(key)
        if len(chosen) == 12 or kind == "artist" and chosen:
            return chosen


def print_rows(rows):
    for i, row in enumerate(rows, 1):
        print(f"{i}. " + " | ".join(f"{key}: {value:.3f}" if isinstance(value, float) else f"{key}: {value}" for key, value in row.items() if key not in ("id", "x", "y")))
    if not rows:
        print("No supported results for these settings.")


def run_sessions(args):
    window = selected_window(args)
    print(f"Selected {len(window):,} events: {window.day.min()} through {window.day.max()}.")
    settings = {"gap": 5, "minimum": 3, "reach": 12}
    if args.interactive:
        settings["gap"] = prompt_value("Maximum estimated silence, minutes", 5, float, lambda n: 0 <= n <= 60)
        settings["minimum"] = prompt_value("Minimum supporting sessions per song", 3, int, lambda n: 1 <= n <= 100)
        settings["reach"] = prompt_value("Maximum distance in qualifying song changes", 12, int, lambda n: 1 <= n <= 30)
    while True:
        print("\n1. Browse sessions\n2. Steady favorites and consistency\n3. Related songs\n4. Build a session playlist\n5. Song / artist session groups\n6. Evaluate session models\n0. Return")
        mode = prompt_value("Choose analysis", "1", valid=lambda x: x in tuple("0123456")) if args.interactive else "1"
        if mode == "0":
            return
        endpoint = {"1": "sessions", "2": "consistency", "3": "relationships", "4": "session-playlist", "5": "artist-groups", "6": "session-evaluate"}[mode]
        ids, current = [], dict(settings)
        if mode == "5":
            current["kind"] = prompt_value("Map songs or artists: song/artist", "artist", valid=lambda x: x in ("song", "artist"))
        if mode in ("3", "4", "5"):
            ids = choose_seeds(window, current.get("kind", "song"))
        if mode in ("3", "4") and not ids:
            print("Choose at least one seed song to use that analysis."); continue
        if mode == "2":
            current["kind"] = prompt_value("song or artist", "song", valid=lambda x: x in ("song", "artist"))
            current["since_first"] = "true" if prompt_value("Count only weeks since first heard in range? y/n", "n", str.lower, lambda x: x in ("y", "n")) == "y" else "false"
        if mode in ("3", "4"):
            current["method"] = prompt_value("distance, overlap or hybrid", "distance", valid=lambda x: x in ("distance", "overlap", "hybrid"))
            current["half_life"] = prompt_value("Memory half-life in days: 0, 90, 365 or 730", 0, int, lambda n: n in (0, 90, 365, 730))
        if mode == "4":
            current["diversity"] = prompt_value("Artist diversity penalty, 0–1", .35, float, lambda n: 0 <= n <= 1)
            current["steadiness"] = prompt_value("Favor consistent favorites, 0–1", 0, float, lambda n: 0 <= n <= 1)
        if mode == "5":
            current["artist_groups"] = prompt_value("Number of groups", 5, int, lambda n: 2 <= n <= 8)
        if mode == "6":
            current["control"] = "true"
        result = VIEWS[endpoint](window=window, args=current, limit=args.limit, ids=ids, path=args.history)
        print(result.get("note", "")); print_rows(result.get("rows", [])[:args.limit])
        if len(result.get("rows", [])) > args.limit:
            print(f"Showing the first {args.limit} rows; the saved JSON contains all model members.")
        save_session_result(result, args, endpoint)
        if not args.interactive:
            return


def save_session_result(result, args, endpoint):
    destination = context_path(args.history).parent / (endpoint + ".json")
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(result, indent=2, default=str, allow_nan=False))
    print("Saved:", destination)
    if endpoint == "session-playlist" and result["rows"] and args.interactive and not args.dry_run:
        if prompt_value("Create this preview as a private Spotify playlist? y/n", "n", str.lower, lambda x: x in ("y", "n")) == "y":
            from .playlists import PlaylistBuilder
            PlaylistBuilder().save([r["uri"] for r in result["rows"]], "Listening room · Session connections", "A personal session-affinity playlist from saved history. Seed songs excluded; no duplicates.")


def run_public(args):
    window = selected_window(args); path = context_path(args.history)
    print("Public lookups send artist names/article titles only. Listening events remain local. Wikidata is CC0; pageviews measure article interest, not music listeners.")
    mode = prompt_value("1 = cache artist genres; 2 = fetch artist pageviews; 3 = set an artist's Wikidata match", "1", valid=lambda x: x in ("1", "2", "3")) if args.interactive else "1"
    if mode == "1":
        names = window[window.qualified].artist.value_counts().head(min(args.limit, 200)).index.to_list()
        refresh = args.interactive and prompt_value("Refresh already cached matches? y/n", "n", str.lower, lambda x: x in ("y", "n")) == "y"
        cache = enrich_artists(names, path, refresh)
        print(f"Cached {sum(r.get('status') == 'matched' for r in cache['artists'].values())} matched artists. Refresh the dashboard view to use them.")
    else:
        names = choose_seeds(window, "artist")
        if not names:
            return
        name = names[-1]
        if mode == "2":
            count = fetch_pageviews(name, str(args.start or window.day.min()), str(args.end or window.day.max()), path)
            print(f"Saved {count} monthly pageview counts for {name}.")
        else:
            print("Cached candidates:", read_context(path)["artists"].get(name, {}).get("candidates", []))
            qid = prompt_value("Exact Wikidata artist Q-ID (inspect wikidata.org first)", "")
            row = artist_context(name, PublicClient(), qid)
            if row["status"] != "matched":
                raise ValueError("That entity does not have a music artist identifier.")
            print_rows([row])
            if prompt_value("Use this match? y/n", "n", str.lower, lambda x: x in ("y", "n")) == "y":
                write_context(path, {"artists": {name: row}})
    print("Public cache:", path)
