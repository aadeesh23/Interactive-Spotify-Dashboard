"""Cached public artist context, kept distinct from private listening statistics."""
import numpy as np
import pandas as pd
from scipy.stats import spearmanr
from .public_data import read_context
from .session_views import context_path


def public_view(window, args, limit, ids, path, **_):
    cache = read_context(context_path(path))
    counts = window[window.qualified].artist.value_counts()
    rows = []
    names = list(dict.fromkeys([name for name in reversed(ids) if name in counts] + counts.index.to_list()))[:limit]
    for name in names:
        count = counts[name]
        meta = cache["artists"].get(name, {})
        rows.append({"artist": name, "plays": int(count), "status": meta.get("status", "Not cached"),
            "genres": ", ".join(meta.get("genres", [])), "source": meta.get("source", ""),
            "fetched_at": meta.get("fetched_at"), "wikipedia_title": meta.get("wikipedia_title", "")})
    artist = ids[-1] if ids else (counts.index[0] if len(counts) else None)
    views = cache["pageviews"].get(artist, {})
    coverage = cache.get("pageview_coverage", {}).get(artist, {})
    private = window[window.qualified & window.artist.eq(artist)].groupby("month").size()
    observed = set(window.month)
    first = pd.Timestamp(args.get("start") or window.day.min())
    last = pd.Timestamp(args.get("end") or window.day.max()) + pd.Timedelta(days=1)
    months = pd.period_range(first, last - pd.Timedelta(days=1), freq="M")
    series = [{"month": str(month), "plays": int(private.get(str(month), 0)) if str(month) in observed else None,
        "pageviews": views.get(str(month)), "complete_month": month.start_time >= first and (month + 1).start_time <= last and coverage.get(str(month), {}).get("complete", False)}
        for month in months]
    paired = [r for r in series if r["complete_month"] and r["plays"] is not None and r["pageviews"] is not None]
    correlation = None
    if len(paired) >= 12 and len({r["plays"] for r in paired}) > 1 and len({r["pageviews"] for r in paired}) > 1:
        correlation = float(spearmanr([r["plays"] for r in paired], [r["pageviews"] for r in paired]).statistic)
    return {"rows": rows, "artist": artist, "series": series, "paired_months": len(paired), "correlation": correlation,
        "matched": sum(r.get("status") == "matched" for r in cache["artists"].values()),
        "note": "Wikidata genres are current CC0 metadata, not historical labels. Matches use exact names/aliases plus an artist identifier and can still contain homonyms: inspect the source. Wikipedia human pageviews measure article interest, not music listeners, streams or artist quality; redirects and language coverage matter. Public months use UTC; your months use the dashboard timezone. Partial fetched months are excluded from correlations. The correlation is exploratory, uses only complete selected calendar months with both sources, needs 12 months, and implies no causality. No external metadata is used in prediction backtests. Use the public-data fetch button for the selected artist, or Terminal → 6 → 5 for batch updates and match review."}
