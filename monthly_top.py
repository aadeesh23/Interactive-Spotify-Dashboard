#!/usr/bin/env python3
import argparse
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
import sys
import os
import webbrowser

import spotipy
from dateutil.tz import gettz
from spotify_tools.history import HISTORY_PATH, import_history
from spotify_tools.api import API_WINDOWS, CACHE_PATH, SpotifyOauthError, sync_recent, install_updater
from spotify_tools.playlists import PlaylistBuilder

from spotify_tools.cli import prompt_value, interactive_settings

def parse_args(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    parser = argparse.ArgumentParser(description="Explore Spotify history, open a local dashboard, evaluate listening models, and build private playlists. Run without flags for the menu.")
    parser.add_argument("--interactive", action="store_true", help="Choose API or history mode, preview songs, and optionally create a playlist")
    parser.add_argument("--history", type=Path, help=f"Override the history file/folder (default: {HISTORY_PATH})")
    parser.add_argument("--date", type=date.fromisoformat,
                        help="Inclusive end date, YYYY-MM-DD")
    parser.add_argument("--start", type=date.fromisoformat, help="Inclusive start date; use with --end")
    parser.add_argument("--end", type=date.fromisoformat, help="Inclusive end date; use with --start")
    parser.add_argument("--days", type=int, help="Calendar days including the end date (default: 30 for playlists/reports; all for dashboard/evaluation)")
    parser.add_argument("--all-time", action="store_true", help="Use all supplied history through --date/today")
    parser.add_argument("--timezone", default=os.environ.get("SPOTIFY_TIMEZONE", "UTC"), help="Date timezone (default: SPOTIFY_TIMEZONE or UTC)")
    parser.add_argument("--min-seconds", type=int, default=30, help="Minimum playback per counted event (default: 30)")
    parser.add_argument("--limit", type=int, help="Maximum songs, 1-10000; API results depend on available rankings (default: 50)")
    parser.add_argument("--time-range", choices=("short_term", "medium_term", "long_term"),
                        help="Current Spotify ranking: ~4 weeks, ~6 months, or ~1 year; no play counts")
    parser.add_argument("--dry-run", action="store_true", help="Preview tracks without creating a playlist")
    parser.add_argument("--analyze", action="store_true", help="Build interactive charts and a PNG from saved history")
    parser.add_argument("--dashboard", action="store_true", help="Open the interactive localhost listening dashboard")
    parser.add_argument("--monthly-playlists", action="store_true", help="Create/resume calendar-month top 50 by listening time across your saved history; --dry-run previews")
    parser.add_argument("--sessions", action="store_true", help="Explore session relationships, consistency and playlist drafts in Terminal")
    parser.add_argument("--public-context", action="store_true", help="Fetch optional public artist metadata; use --interactive for pageviews and match review")
    parser.add_argument("--evaluate", action="store_true", help="Backtest all ML methods on the selected history")
    parser.add_argument("--port", type=int, default=8765, help="Dashboard port (default: 8765; 0 chooses an available port)")
    parser.add_argument("--no-browser", action="store_true", help="Print dashboard URL without opening the browser")
    parser.add_argument("--rediscover", type=int, nargs="?", const=180, metavar="DAYS", help="Old favorites absent from --start/--end or the last DAYS (default: 180)")
    parser.add_argument("--include-ambiguous", action="store_true", help="Show rediscovery candidates whose title was heard under different artist credits, with a review warning")
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument("--import-history", type=Path, help="Merge an export ZIP, JSON, or folder into the local database")
    actions.add_argument("--sync", action="store_true", help="Save newly available recent plays to the database")
    actions.add_argument("--install-updater", action="store_true", help="Install a macOS updater that syncs every 15 minutes")
    actions.add_argument("--request-history", action="store_true", help="Open Spotify's page to request the lifetime export")
    parser.add_argument("--background", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    return validate_args(args, parser, argv)


def validate_args(args, parser, argv):
    if args.background and not args.sync:
        parser.error("--background requires --sync")
    if args.import_history or args.sync or args.install_updater or args.request_history:
        if args.dry_run or args.interactive or args.history or args.time_range or args.date or args.start or args.end or args.days is not None or args.all_time or args.analyze or args.dashboard or args.evaluate or args.sessions or args.public_context or args.monthly_playlists or args.rediscover is not None or args.include_ambiguous:
            parser.error("Use a history-management action on its own")
        return args
    try:
        ZoneInfo(args.timezone)
    except (ZoneInfoNotFoundError, ValueError):
        parser.error("Unknown --timezone: " + args.timezone)
    args.interactive = args.interactive or not argv
    if args.interactive:
        args = interactive_settings(args)
        if args.import_history or args.sync or args.request_history:
            return args
    args.limit = 50 if args.limit is None else args.limit
    if bool(args.start) != bool(args.end):
        parser.error("Use --start and --end together")
    if args.start and (args.start > args.end or args.date or args.days is not None or args.all_time):
        parser.error("Start must be on/before end; do not mix date range with --date, --days or --all-time")
    if not 0 <= args.port <= 65535:
        parser.error("--port must be between 0 and 65535")
    if sum(bool(x) for x in (args.analyze, args.dashboard, args.evaluate, args.sessions, args.public_context, args.monthly_playlists, args.rediscover is not None)) > 1:
        parser.error("Choose one analysis action: --analyze, --dashboard, --evaluate, --sessions, --public-context or --rediscover")
    if not 1 <= args.limit <= 10000 or args.min_seconds < 0 or (args.days is not None and args.days <= 0):
        parser.error("--limit must be 1-10000, --days positive, and --min-seconds nonnegative")
    if args.history and args.time_range:
        parser.error("Use --history or --time-range, not both")
    if args.all_time and args.days is not None:
        parser.error("--all-time cannot be combined with --days")
    if args.time_range and (args.date or args.start or args.end or args.days is not None or args.all_time or args.min_seconds != 30):
        parser.error("Historical dates, lookbacks, and counts cannot be combined with --time-range")
    if args.time_range and (args.analyze or args.dashboard or args.evaluate or args.sessions or args.public_context or args.rediscover is not None):
        parser.error("Analysis and rediscovery use saved history, not --time-range")
    if args.rediscover is not None and (args.rediscover <= 0 or args.days is not None or args.analyze):
        parser.error("--rediscover needs positive days and cannot be combined with --days or --analyze")
    if args.include_ambiguous and args.rediscover is None:
        parser.error("--include-ambiguous requires --rediscover")
    if args.monthly_playlists and (args.time_range or args.date or args.days is not None or args.all_time or args.limit != 50 or args.min_seconds != 30):
        parser.error("Monthly playlists use calendar months and all measured listening time. Use --start/--end for whole months; Top K is fixed at 50.")
    if not args.time_range:
        args.history = args.history or HISTORY_PATH
    return args


def run(args):
    if args.import_history:
        import_history(args.import_history)
    elif args.sync:
        sync_recent(args.background)
    elif args.install_updater:
        install_updater()
    elif args.request_history:
        webbrowser.open("https://www.spotify.com/account/privacy/")
        print("Request Extended Streaming History, confirm Spotify's email if requested, then import the downloaded ZIP with --import-history.")
    elif args.analyze:
        from spotify_tools.reports import write_report
        report = write_report(args.history.expanduser(), args.date or datetime.now(gettz(args.timezone)).date(),
            None if args.all_time else args.days or 30, args.timezone, args.min_seconds, args.limit, HISTORY_PATH / "analysis", args.start, args.end)
        if args.interactive and prompt_value("Open the report in your browser? y/n", "y", str.lower, lambda x: x in ("y", "yes", "n", "no")) in ("y", "yes"):
            webbrowser.open(report.as_uri())
    elif args.dashboard:
        from spotify_tools.dashboard import serve
        from spotify_tools.windows import bounds
        if args.history == HISTORY_PATH:
            HISTORY_PATH.mkdir(parents=True, exist_ok=True)
        start, stop = bounds(args.date, None if args.all_time else args.days, args.timezone, args.start, args.end)
        from datetime import timedelta
        serve(args.history.expanduser(), args.timezone, args.min_seconds, args.port, not args.no_browser,
            start.date() if start is not None else None, stop.date() - timedelta(days=1), args.limit)
    elif args.monthly_playlists:
        from spotify_tools.monthly_playlists import run_monthly
        run_monthly(args)
    elif args.sessions or args.public_context:
        from spotify_tools.session_cli import run_sessions, run_public
        (run_sessions if args.sessions else run_public)(args)
    elif args.evaluate:
        from spotify_tools.evaluation import write_evaluation
        write_evaluation(args)
    else:
        PlaylistBuilder().create(args, confirm=lambda: prompt_value("Create this private playlist? y/n", "n", str.lower, lambda x: x in ("y", "yes", "n", "no")) in ("y", "yes"))


def main():
    argv = sys.argv[1:]
    interactive = not argv or "--interactive" in argv
    while True:
        try:
            args = parse_args(argv)
            try:
                run(args)
            except SpotifyOauthError as error:
                if error.error != "invalid_grant" or args.background:
                    raise
                CACHE_PATH.unlink(missing_ok=True)
                print("Cached Spotify authorization expired or was revoked; reauthorizing...")
                run(args)
        except (EOFError, KeyboardInterrupt):
            print("\nGoodbye.")
            return
        except (OSError, ValueError, OverflowError, spotipy.SpotifyException, SpotifyOauthError) as error:
            if not interactive or "--dry-run" in argv:
                raise SystemExit(str(error))
            print(f"Unable to finish: {error}")
        if not interactive or "--dry-run" in argv:
            return
        argv = []

if __name__ == "__main__":
    main()
