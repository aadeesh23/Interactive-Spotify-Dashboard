"""One inclusive calendar-date contract for CLI, dashboard, and models."""
from datetime import date, timedelta
from zoneinfo import ZoneInfo
import pandas as pd


def bounds(anchor=None, days=None, zone="America/Los_Angeles", start=None, end=None):
    zone = ZoneInfo(zone)
    end = date.fromisoformat(str(end or anchor or pd.Timestamp.now(zone).date()))
    if days is not None and days <= 0:
        raise ValueError("Lookback must be positive.")
    stop = pd.Timestamp(end + timedelta(days=1), tz=zone)
    begin = pd.Timestamp(date.fromisoformat(str(start)), tz=zone) if start else (
        pd.Timestamp(end - timedelta(days=days - 1), tz=zone) if days else None)
    if begin is not None and begin >= stop:
        raise ValueError("Start date must be on or before end date.")
    return begin, stop


def window_frames(frame, anchor=None, days=None, zone="America/Los_Angeles", start=None, end=None):
    begin, stop = bounds(anchor, days, zone, start, end)
    past = frame.loc[frame.ts < stop]
    window = past if begin is None else past.loc[past.ts >= begin]
    if window.empty:
        raise ValueError("No saved listening events in this date range.")
    return past, window
