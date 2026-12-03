"""Offline interactive charts and a portable PNG. Existing report files are replaced."""
import html
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import plotly.express as px
import plotly.graph_objects as go
from .analysis import load_frame, select_window, summarize
from .patterns import listening_patterns, cluster_songs
from .identity import recording_frame
from .sequences import sequence_tables


def report_figures(tables, patterns, clusters, top_k):
    months, tracks = tables["months"], patterns["tracks"]
    artist_names = tables["artists"].nlargest(min(top_k, 10), "plays").index
    song_ids = tracks[tracks.plays > 0].nlargest(min(top_k, 10), "plays").index
    artists = tables["artist_month"].reindex(columns=artist_names, fill_value=0)
    songs = tables["song_month"].reindex(columns=song_ids, fill_value=0).rename(columns=tracks.label)
    figures = [px.line(months, x=months.index, y="hours", title="Recorded listening hours by month"),
        px.line(artists, title="Top artists over time · qualifying plays"),
        px.line(songs, title="Top songs over time · qualifying plays"),
        px.imshow(tables["habits"], labels={"x": "Local hour", "y": "Weekday", "color": "Hours"},
                  y=["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"], aspect="auto", title="When you listen · recorded hours"),
        px.bar(tables["discovery"], title="Artists first seen in your saved history"),
        px.line(patterns["taste_change"], title="Month-to-month artist mix change · 0 = same, 1 = most different")]
    eligible = tracks[tracks.skip_known >= 10].nlargest(min(top_k, 15), "skip_rate")
    figures.append(px.bar(eligible, x="skip_rate", y="label", orientation="h", title="Skip flags by song · at least 10 known flags"))
    if not clusters.empty:
        figures.append(px.scatter(clusters, x="x", y="y", color=clusters.group.astype(str),
            hover_name="label", hover_data=["plays", "skip_rate", "peak_day_share", "max_run"],
            title="Song groups from listening behavior · PCA projection"))
    for fig in figures:
        fig.update_layout(template="plotly_white", font=dict(family="Arial", size=13), margin=dict(l=70, r=35, t=75, b=70), height=510, legend_title_text="")
    for fig in figures[:3]:
        fig.update_layout(xaxis=dict(rangeslider=dict(visible=True)))
    return figures


def write_overview(tables, patterns, clusters, destination):
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 9, "axes.spines.top": False, "axes.spines.right": False})
    fig, axes = plt.subplots(3, 2, figsize=(15, 13), constrained_layout=True)
    months = tables["months"]
    axes[0, 0].plot(range(len(months)), months.hours, color="#147d92")
    step = max(1, len(months) // 8)
    axes[0, 0].set_xticks(range(0, len(months), step), months.index[::step], rotation=25)
    axes[0, 0].set_title("Monthly listening hours"); axes[0, 0].set_ylabel("Recorded hours")
    artists = tables["artists"].nlargest(8, "plays").sort_values("plays")
    axes[0, 1].barh(artists.index, artists.plays, color="#476ce4"); axes[0, 1].set_title("Top artists · qualifying plays")
    im = axes[1, 0].imshow(tables["habits"], aspect="auto", cmap="YlGnBu")
    axes[1, 0].set_yticks(range(7), ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"])
    axes[1, 0].set_xlabel("Local hour"); axes[1, 0].set_title("Listening hours by weekday and hour"); fig.colorbar(im, ax=axes[1, 0], shrink=.8)
    bursts = patterns["tracks"].loc[lambda x: x.peak_day_plays > 0].nlargest(6, "peak_day_plays").sort_values("peak_day_plays")
    axes[1, 1].barh([s[:38] for s in bursts.track], bursts.peak_day_plays, color="#d58825")
    axes[1, 1].set_title("Most plays of one song in a local day")
    discovery = tables["discovery"]
    axes[2, 0].bar(range(len(discovery)), discovery.values, color="#6c53a4")
    step = max(1, len(discovery) // 8)
    axes[2, 0].set_xticks(range(0, len(discovery), step), discovery.index[::step], rotation=25)
    axes[2, 0].set_title("Artists first observed by month")
    if not clusters.empty:
        for group, rows in clusters.groupby("group"):
            axes[2, 1].scatter(rows.x, rows.y, s=9, alpha=.5, label=f"Group {group}")
        axes[2, 1].legend(markerscale=2, fontsize=8)
    axes[2, 1].set_title("Listening behavior groups · PCA view"); axes[2, 1].set_xlabel("Component 1"); axes[2, 1].set_ylabel("Component 2")
    s = tables["summary"]
    fig.suptitle(f"Your listening history\n{s['qualifying_plays']:,} qualifying plays · {s['measured_hours']:,.0f} recorded hours · {s['songs']:,} songs", fontsize=19)
    fig.savefig(destination, dpi=155, facecolor="white"); plt.close(fig)


def table_html(title, data):
    display = data.copy()
    for column in ("skip_rate", "forward_rate", "peak_day_share", "share"):
        if column in display:
            display[column] = display[column].map(lambda value: "Unknown" if value != value else f"{value:.1%}")
    display = display.rename(columns={"label": "Song", "plays": "Plays", "hours": "Hours", "songs": "Songs",
        "skip_rate": "Skip flag rate", "forward_rate": "Forward-button rate", "first_seen": "First observed", "max_run": "Longest repeat run",
        "peak_day_plays": "Most plays in one day", "peak_day_share": "Share in peak day", "from": "From song",
        "to": "Next song", "count": "Transitions", "share": "Share of changes", "group": "Group", "mean_seconds": "Mean seconds"})
    return display.to_html(index=title in ("Artists first observed", "Behavior group medians"), escape=True, float_format=lambda x: f"{x:.2f}")


def write_report(path, anchor, days, zone, min_seconds, top_k, destination, start=None, end=None):
    frame = recording_frame(load_frame(path, zone, min_seconds))
    past, window = select_window(frame, anchor, days, zone, start, end)
    tables = summarize(past, window)
    patterns = listening_patterns(window, tables)
    clusters, cluster_info = cluster_songs(patterns["tracks"])
    destination.mkdir(parents=True, exist_ok=True)
    figures = report_figures(tables, patterns, clusters, top_k)
    notes = (f"Timezone: {zone}. Plays require {min_seconds}s unless recent API duration is unknown. Hours include all measured music playback, including short plays. "
        "Missing months are gaps, not zero listening; the final month may be incomplete. Discovery means first seen in supplied history. "
        "Records with the same time, song URI, and duration count once; the first metadata is retained when duplicate flags disagree. Hours are assigned to the record timestamp, not split across clock boundaries. "
        "Skip flags are Spotify's labels, not a judgement of dislike. Transitions use consecutive qualifying records with positive timestamp gaps up to 30 minutes; "
        "ties and longer gaps are excluded. Transition share is among observed changes away from that source song. Export timestamps are playback ends; API timestamps differ. "
        "Repeat runs also require consecutive qualifying records within 30 minutes. Burst means the most qualifying plays in one local day. "
        "Clustering uses play frequency, measured mean seconds, active days, repeat runs, forward-button end rate, and peak-day share; songs need five plays and five known end reasons. Historical skip flags can disagree with playback-end reasons. "
        "It is exploratory listening behavior, not audio similarity or a prediction. PCA compresses distances. No report data is sent to a server.")
    tracks = patterns["tracks"]
    grids = {"Top songs": tracks[tracks.plays > 0].nlargest(top_k, "plays")[["label", "plays", "hours", "skip_rate"]],
        "Artists first observed": tables["new_artists"].head(top_k),
        "Consecutive repeat runs": tracks[tracks.max_run >= 2].nlargest(top_k, "max_run")[["label", "max_run", "repeat_start", "repeat_end", "plays"]],
        "Listening bursts": tracks[tracks.peak_day_plays > 0].nlargest(top_k, "peak_day_plays")[["label", "peak_day_plays", "peak_date", "peak_day_share", "plays"]],
        "Common song transitions": patterns["transitions"]}
    from pandas import DataFrame
    grids.update({f"{n}-song sequences": DataFrame(rows) for n, rows in sequence_tables(window, top_k).items()})
    if not clusters.empty:
        grids["Behavior group medians"] = clusters.groupby("group")[["plays", "mean_seconds", "forward_rate", "peak_day_share", "max_run"]].median()
        grids["Example songs in each group"] = clusters.sort_values("plays", ascending=False).groupby("group").head(5).sort_values("group")[["group", "label", "plays"]]
    s = tables["summary"]
    overview = f"{s['qualifying_plays']:,} qualifying plays · {s['measured_hours']:,.0f} measured hours · {s['songs']:,} songs · {s['artist_labels']:,} artist labels"
    coverage = f"Records from {s['from']} through {s['through']}. {s['unknown_duration_events']:,} events have unknown duration. Skip flags cover {s['skip_flag_coverage']:.2%} of events."
    parts = ["<!doctype html><html><meta charset='utf-8'><title>Your Spotify listening report</title><style>body{font:16px Arial;margin:35px auto;max-width:1300px;color:#183047;background:#f7fafc}section{background:white;padding:24px;margin:20px 0;border-radius:12px;overflow:auto}table{border-collapse:collapse;font-size:13px;width:100%}td,th{padding:8px;border-bottom:1px solid #dde4ea;text-align:left}p{line-height:1.6}h1{font-size:34px}html{scroll-behavior:smooth}body{padding-left:220px;padding-right:25px}nav{position:fixed;left:0;top:0;bottom:0;width:195px;background:#19372b;color:#eff8e8;padding:22px 14px;overflow:auto;font-size:12px}nav a{display:block;color:#dbf0d2;text-decoration:none;margin:16px 0}section{scroll-margin-top:18px}@media(max-width:800px){body{padding:12px;margin:0}nav{position:static;width:auto;box-sizing:border-box;border-radius:12px}nav a{display:inline-block;margin:6px 12px 6px 0}}</style><body>",
        "<h1>Your Spotify listening report</h1><p>Hover, zoom, use the time sliders, or click a legend to isolate a song or artist.</p>",
        "<section><h2>" + html.escape(overview) + "</h2><p>" + html.escape(coverage) + "</p><details><summary>How to read this report</summary><p>" + html.escape(notes) + "</p></details></section>"]
    links = [(f"chart-{i}", f.layout.title.text) for i, f in enumerate(figures)] + [(f"table-{i}", title) for i, title in enumerate(grids)]
    parts.insert(1, "<nav><b>LISTENING REPORT</b>" + "".join(f"<a href='#{key}'>" + html.escape(title) + "</a>" for key, title in links) + "</nav>")
    parts.extend(f"<section id='chart-{i}'>" + f.to_html(full_html=False, include_plotlyjs=True if i == 0 else False) + "</section>" for i, f in enumerate(figures))
    parts.extend(f"<section id='table-{i}'><h2>" + title + "</h2>" + table_html(title, data) + "</section>" for i, (title, data) in enumerate(grids.items()))
    cluster_text = cluster_info["note"]
    if not clusters.empty:
        cluster_text += f" {cluster_info['groups']} groups from {cluster_info['songs']:,} songs. Silhouette separation score: {cluster_info['silhouette']} (-1 to 1). The two-dimensional view retains {cluster_info['projection_variance']:.1%} of feature variance."
    parts.append("<section><h2>Clustering limits</h2><p>" + html.escape(cluster_text) + "</p></section></body></html>")
    (destination / "listening_report.html").write_text("\n".join(parts))
    write_overview(tables, patterns, clusters, destination / "listening_overview.png")
    print(overview)
    print(coverage)
    print(cluster_text)
    print("Interactive report:", destination / "listening_report.html")
    print("Overview image:", destination / "listening_overview.png")
    return destination / "listening_report.html"
