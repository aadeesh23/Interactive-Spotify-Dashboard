from datetime import datetime, time, timedelta, timezone
from dateutil.tz import gettz
from .history import HISTORY_PATH, read_history
from .api import API_WINDOWS, create_spotify_client
from .rankings import rank_history

def history_selection(args):
    if args.history == HISTORY_PATH:
        HISTORY_PATH.mkdir(parents=True, exist_ok=True)
    print(f"Reading streaming history from: {args.history.expanduser()}")
    zone = gettz(args.timezone)
    end_date = args.end or args.date or datetime.now(zone).date()
    stop = datetime.combine(end_date + timedelta(days=1), time.min, zone)
    start = datetime.combine(args.start, time.min, zone) if args.start else None if args.all_time else stop - timedelta(days=args.days or 30)
    period = f"All supplied history through {end_date}" if start is None else f"{start.date()} through {end_date}"
    rows, earliest, latest = rank_history(
        read_history(args.history.expanduser()),
        start.astimezone(timezone.utc) if start else None, stop.astimezone(timezone.utc),
        args.min_seconds * 1000, args.limit,
    )
    print(f"{period}, inclusive, {args.timezone}; exports >= {args.min_seconds}s plus reported recent plays.")
    if earliest is not None:
        print(f"Supplied music events: {earliest.astimezone(zone).date()} through {latest.astimezone(zone).date()}.")
        if start is not None and earliest.astimezone(zone).date() > start.date():
            print("The saved records do not reach the requested start date; import the lifetime export for older listening.")
        if latest.astimezone(zone).date() < end_date:
            print("Saved history ends before the anchor date. Sync recent plays or import a newer export to fill missing history.")
    print("Counts cover supplied history only; identical time/track/duration events count once.")
    if any(row["unverified_plays"] for row in rows):
        print("Recent API plays have unknown listening duration and use Spotify's played_at time. Collection may have gaps.")
    lookback = "All-time" if args.all_time else f"{args.days or 30}-day lookback"
    name = "All time" if args.all_time else f"{end_date.strftime('%B %d, %Y')} - {args.days or 30} day lookback"
    name += f" - Top {args.limit} songs"
    if args.start:
        name = f"{args.start} to {end_date} - Top {args.limit} songs"
        lookback = "Explicit date range"
    description = (f"Top {args.limit}; {lookback} ending {end_date}. {period}, inclusive ({args.timezone}). "
                   f"Exports >= {args.min_seconds}s by end date; recent API reports by played_at, duration unknown. Saved records only.")
    return rows, name, description

class PlaylistBuilder:
    """Create dated playlists, reusing a Spotify connection when needed."""

    def __init__(self):
        self.sp = None

    def create(self, args, confirm=None):
        if args.rediscover:
            from spotify_tools.analysis import load_frame, rediscover
            anchor = args.end or args.date or datetime.now(gettz(args.timezone)).date()
            rows = rediscover(load_frame(args.history.expanduser(), args.timezone, args.min_seconds), anchor, args.rediscover, args.limit, args.timezone, args.start, args.end, args.include_ambiguous)
            name = f"{anchor} - Rediscovered favorites - Top {args.limit} songs"
            period = f"{args.start} through {anchor}" if args.start else f"the last {args.rediscover} days through {anchor}"
            description = f"At least 5 qualifying plays before exclusion; no saved plays during {period}, inclusive. Matching releases grouped. Supplied history only."
            print("Same-title matches under different artist credits are " + ("shown with a review warning." if args.include_ambiguous else "omitted; use --include-ambiguous to review them."))
        elif args.history:
            rows, name, description = history_selection(args)
        else:
            self.sp = self.sp or create_spotify_client()
            time_range = args.time_range or "short_term"
            results = self.sp.current_user_top_tracks(time_range=time_range, limit=min(args.limit, 50))
            items = list(results["items"])
            while len(items) < args.limit and results.get("next") and results["items"]:
                results = self.sp.next(results)
                items.extend(results["items"])
            rows = [{"uri": item["uri"], "track": item["name"],
                     "artist": ", ".join(artist["name"] for artist in item["artists"])} for item in items[:args.limit]]
            today = datetime.now(gettz(args.timezone)).strftime("%B %d, %Y")
            name = f"{today} - Spotify {API_WINDOWS[time_range]} - Top {args.limit} songs"
            description = f"Spotify rankings as of {today}; {API_WINDOWS[time_range]}; top {args.limit}. Personal play counts and exact date ranges unavailable."
        print(f"Playlist: {name}\nDescription: {description}")
        tracks = [row["uri"] for row in rows]
        if not tracks:
            print("No matching tracks; no playlist was created.")
            return
        if len(tracks) < args.limit:
            print(f"Found {len(tracks)} matching songs; requested up to {args.limit}.")
        for rank, row in enumerate(rows, 1):
            count = f"{row['plays']} plays" if "plays" in row else "count unavailable"
            if row.get("unverified_plays"):
                count += f" ({row['unverified_plays']} recent reports with unknown duration)"
            print(f"{rank:2}. {row['track']} — {row['artist']} | {count}")
            if row.get("review_note"):
                print("    Review: " + row["review_note"])
        if args.dry_run:
            return
        if args.interactive and (confirm is None or not confirm()):
            print("Preview only. No playlist was created.")
            return
        self.save(tracks, name, description)

    def save(self, tracks, name, description, playlist_id=None, on_created=None, replace=False):
        """Persist an already previewed and approved ordered list of Spotify URIs."""
        if not tracks:
            return
        self.sp = self.sp or create_spotify_client()
        playlist = {"id": playlist_id} if playlist_id else self.sp.current_user_playlist_create(name=name, public=False, description=description)
        if not playlist_id and on_created:
            on_created(playlist["id"])
        if replace:
            self.sp.playlist_replace_items(playlist["id"], tracks[:100])
        for offset in range(100 if replace else 0, len(tracks), 100):
            self.sp.playlist_add_items(playlist["id"], tracks[offset:offset + 100])
        print(f"Added {len(tracks)} tracks to playlist: {name}")
        print(playlist.get("external_urls", {}).get("spotify", "https://open.spotify.com/playlist/" + playlist["id"]))
        return playlist
