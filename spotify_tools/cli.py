"""Interactive prompts shared by the terminal's history workflows."""
from datetime import date, datetime
from pathlib import Path
import os
from dateutil.tz import gettz
from .history import HISTORY_PATH
from .api import API_WINDOWS


def prompt_value(label, default, convert=str, valid=lambda value: True):
    while True:
        raw = input(f"{label} [{default}]: ").strip() or str(default)
        if raw.lower() in ("q", "quit"):
            raise EOFError
        try:
            value = convert(raw)
            if valid(value):
                return value
        except ValueError:
            pass
        print("Invalid value. Try again, or enter q to quit.")


def date_settings(args):
    today = datetime.now(gettz(args.timezone)).date()
    if args.start:
        return
    configured = args.date or args.days is not None or args.all_time
    if not configured and (args.analyze or args.dashboard or args.evaluate or args.sessions or args.public_context or args.rediscover):
        print("Date mode: 1 = anchor and lookback; 2 = explicit start/end" + ("" if args.rediscover else "; 3 = all saved history"))
        mode = prompt_value("Date mode", "2" if args.rediscover else "3", valid=lambda x: x in ("1", "2") if args.rediscover else x in ("1", "2", "3"))
        if mode == "2":
            args.start = prompt_value("Start date, inclusive (YYYY-MM-DD)", today.replace(day=1), date.fromisoformat)
            args.end = prompt_value("End date, inclusive (YYYY-MM-DD)", max(today, args.start), date.fromisoformat, lambda d: d >= args.start)
            return
        if mode == "3":
            args.all_time = True
    if args.date is None:
        args.date = prompt_value("Anchor date (YYYY-MM-DD)", today, date.fromisoformat)
    if args.rediscover:
        args.rediscover = prompt_value("Exclude all songs played in how many days through that date?", args.rediscover, int, lambda x: x > 0)
    elif args.days is None and not args.all_time:
        days = prompt_value("Lookback in days, or all for all-time", "all" if args.analyze or args.dashboard or args.evaluate else "30", str.lower, lambda x: x == "all" or x.isdecimal() and int(x) > 0)
        args.all_time, args.days = days == "all", None if days == "all" else int(days)


def interactive_settings(args):
    print("\nSpotify listening — press Enter for defaults; enter q to quit.")
    preset = args.time_range or args.history or args.date or args.start or args.days is not None or args.all_time or args.dashboard or args.analyze or args.evaluate or args.sessions or args.public_context or args.monthly_playlists or args.rediscover
    if not preset:
        print("1. Spotify API — today's rankings, no history download\n2. Saved history — exact dates and play counts")
        if not args.dry_run:
            print("3. Import a history ZIP or folder\n4. Sync recent plays now\n5. Request a history download\n6. Explore listening — dashboard, report, or model evaluation\n7. Rediscover old favorites")
        if not args.dry_run:
            print("8. Monthly Playlists — calendar-month top 50 by listening time")
        print("0. Quit")
        mode = prompt_value("Choose an option", "1" if args.dry_run else "6", valid=lambda x: x in ("0", "1", "2") if args.dry_run else x in tuple("012345678"))
        if mode == "0":
            raise EOFError
        if mode == "3":
            if os.environ.get("SPOTIFY_CONTAINER") == "1":
                print("Open the printed browser address. Select your history ZIP there.")
                args.dashboard, args.all_time = True, True
                return args
            args.import_history = prompt_value("History ZIP, JSON file, or folder", "", lambda x: Path(x.strip("\"'")).expanduser(), lambda p: p.exists() and str(p) != ".")
            return args
        if mode in ("4", "5"):
            if mode == "5":
                print("Open https://www.spotify.com/account/privacy/ and request Extended streaming history.")
            args.sync, args.request_history = mode == "4", mode == "5"
            return args
        if mode == "1":
            print("API windows: 1 = about 4 weeks; 2 = about 6 months; 3 = about 1 year.")
            args.time_range = list(API_WINDOWS)[prompt_value("Choose a window", "1", int, lambda x: 1 <= x <= 3) - 1]
        if mode == "6":
            print("1. Interactive localhost dashboard\n2. Save an offline report and PNG\n3. Evaluate all ML methods on saved data\n4. Session tools, consistency and playlist drafts\n5. Public artist metadata and article trends")
            output = prompt_value("Choose output", "1", valid=lambda x: x in ("1", "2", "3", "4", "5"))
            args.sessions, args.public_context = output == "4", output == "5"
            args.dashboard, args.analyze, args.evaluate = output == "1", output == "2", output == "3"
            if args.dashboard:
                print("Choose dates and import history in the browser. Press Control+C here to return to this menu.")
                args.all_time = True
                return args
        if mode == "7":
            args.rediscover = 180
        if mode == "8":
            args.monthly_playlists = True
    if args.monthly_playlists:
        return args
    if args.time_range:
        print(f"Spotify API as of {datetime.now(gettz(args.timezone)).date()}: {API_WINDOWS[args.time_range]}. No export needed.")
        print("Spotify supplies rankings, not play counts or an exact custom number of days.")
    else:
        print(f"Using saved history in {args.history or HISTORY_PATH}; only collected or imported dates are available.")
        date_settings(args)
    if args.limit is None:
        args.limit = prompt_value("Number of songs", 50, int, lambda x: 1 <= x <= 10000)
    if args.rediscover:
        args.include_ambiguous = prompt_value("Include uncertain matches under different artist credits? y/n", "y" if args.include_ambiguous else "n", str.lower, lambda x: x in ("y", "n")) == "y"
    return args
