"""Optional, rate-limited Wikidata CC0 artist context and Wikimedia pageviews."""
from datetime import datetime, timezone, date, timedelta
from calendar import monthrange
from pathlib import Path
from urllib.parse import urlencode, quote
from urllib.request import Request, urlopen
from urllib.error import HTTPError
import json
import fcntl
import re
import time
from .identity import normalized

API = "https://www.wikidata.org/w/api.php"
USER_AGENT = "ListeningRoom/1.0 (personal local music-history exploration)"


class PublicClient:
    def __init__(self):
        self.last_request = 0
        self.cache = {}

    def get(self, url, parameters=None):
        for attempt in range(2):
            time.sleep(max(0, 5 - (time.monotonic() - self.last_request)))
            request = Request(url + ("?" + urlencode(parameters) if parameters else ""), headers={"User-Agent": USER_AGENT})
            self.last_request = time.monotonic()
            try:
                with urlopen(request, timeout=20) as response:
                    return json.load(response)
            except HTTPError as error:
                if attempt or error.code not in (429, 503):
                    raise
                retry = error.headers.get("Retry-After", "60")
                delay = int(retry) if retry.isdecimal() else 60
                if delay > 60:
                    raise
                print(f"Public data provider requested a pause; retrying once in {max(5, delay)} seconds.", flush=True)
                time.sleep(max(5, delay))

    def entities(self, ids):
        if not ids:
            return {}
        missing = set(ids) - self.cache.keys()
        if missing:
            self.cache.update(self.get(API, {"action": "wbgetentities", "ids": "|".join(sorted(missing)),
                "props": "labels|aliases|descriptions|claims|sitelinks", "languages": "en|mul", "format": "json"})["entities"])
        return {key: self.cache[key] for key in ids}


def claim_ids(entity, property_id):
    return [c["mainsnak"]["datavalue"]["value"]["id"] for c in entity.get("claims", {}).get(property_id, [])
        if c.get("rank") != "deprecated" and c.get("mainsnak", {}).get("datavalue", {}).get("type") == "wikibase-entityid"]


def artist_context(name, client, qid=None):
    if qid and not re.fullmatch(r"Q[1-9][0-9]*", qid):
        raise ValueError("A Wikidata artist ID must look like Q33240.")
    if qid:
        entities = client.entities([qid])
    else:
        search = client.get(API, {"action": "query", "list": "search", "srsearch": json.dumps(name, ensure_ascii=False) + " haswbstatement:P434",
            "srnamespace": 0, "srlimit": 50, "srprop": "", "format": "json"})
        entities = client.entities([s["title"] for s in search.get("query", {}).get("search", [])])
    matches = []
    for entity in entities.values():
        names = [v["value"] for v in entity.get("labels", {}).values()]
        names += [v["value"] for aliases in entity.get("aliases", {}).values() for v in aliases]
        same_name = any(normalized(n) == normalized(name) if normalized(name) else n == name for n in names)
        if (qid or same_name) and any(key in entity.get("claims", {}) for key in ("P434", "P1902")):
            matches.append(entity)
    exact = [e["id"] for e in matches]
    if len(matches) != 1:
        return {"status": "ambiguous" if matches else "unmatched", "candidates": exact, "genres": [], "candidate_labels": {e["id"]: e.get("labels", {}).get("en", e.get("labels", {}).get("mul", {})).get("value", "") for e in matches}}
    entity = matches[0]; genre_ids = claim_ids(entity, "P136")
    genre_entities = client.entities(genre_ids)
    labels = lambda e: e.get("labels", {}).get("en", e.get("labels", {}).get("mul", {})).get("value", e.get("id", ""))
    title = entity.get("sitelinks", {}).get("enwiki", {}).get("title")
    return {"status": "matched", "qid": entity["id"], "label": labels(entity),
        "genres": sorted({labels(e) for e in genre_entities.values()}), "genre_ids": genre_ids,
        "wikipedia_title": title, "source": "https://www.wikidata.org/wiki/" + entity["id"],
        "manual_match": bool(qid), "description": entity.get("descriptions", {}).get("en", {}).get("value", ""),
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "match_rule": "Unique exact label/alias in artist-filtered Wikidata search, with a MusicBrainz artist identifier; review the source for homonyms."}


def read_context(path):
    path = Path(path)
    if not path.exists():
        return {"artists": {}, "pageviews": {}}
    value = json.loads(path.read_text())
    if not isinstance(value.get("artists"), dict) or not isinstance(value.get("pageviews"), dict):
        raise ValueError("Invalid public context cache.")
    return value


def write_context(path, changes):
    """Merge only changed records; a process lock prevents concurrent cache updates being lost."""
    path = Path(path); path.parent.mkdir(parents=True, exist_ok=True)
    with path.with_suffix(".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        cache = read_context(path)
        for section in ("artists", "pageviews", "pageview_coverage"):
            for key, value in changes.get(section, {}).items():
                if section == "artists":
                    if cache[section].get(key, {}).get("manual_match") and not value.get("manual_match"):
                        continue
                    if cache[section].get(key, {}).get("wikipedia_title") != value.get("wikipedia_title"):
                        cache.get("pageviews", {}).pop(key, None)
                        cache.get("pageview_coverage", {}).pop(key, None)
                    cache[section][key] = value
                else:
                    cache.setdefault(section, {}).setdefault(key, {}).update(value)
        if "metadata_license" in changes:
            cache["metadata_license"] = changes["metadata_license"]
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(cache, ensure_ascii=False, indent=2, allow_nan=False))
        temporary.replace(path)


def enrich_artists(names, path, refresh=False, progress=print, client=None):
    cache = read_context(path); client = client or PublicClient()
    cache["metadata_license"] = "Wikidata structured data: CC0. https://www.wikidata.org/wiki/Wikidata:Licensing"
    for name in dict.fromkeys(names):
        if cache["artists"].get(name, {}).get("manual_match") or name in cache["artists"] and not refresh:
            continue
        try:
            row = artist_context(name, client)
            row["fetched_at"] = datetime.now(timezone.utc).isoformat()
            cache["artists"][name] = row
            write_context(path, {"artists": {name: row}, "metadata_license": cache["metadata_license"]})
            progress(f"{name}: {row['status']}" + (" · " + ", ".join(row["genres"]) if row["genres"] else ""))
        except (HTTPError, OSError, ValueError) as error:
            progress(f"{name}: lookup failed ({type(error).__name__}: {error}). Existing cache retained.")
            if isinstance(error, HTTPError) and error.code in (429, 403, 503):
                break
    return read_context(path)


def fetch_pageviews(name, start, end, path, client=None):
    cache = read_context(path); artist = cache["artists"].get(name, {})
    title = artist.get("wikipedia_title")
    if not title:
        raise ValueError("This artist needs a matched Wikipedia article. Refresh public context in Terminal first.")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", start) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", end):
        raise ValueError("Use YYYY-MM-DD dates.")
    first = max(date.fromisoformat(start).replace(day=1), date(2015, 7, 1))
    requested_end = date.fromisoformat(end)
    last = min(requested_end.replace(day=monthrange(requested_end.year, requested_end.month)[1]), datetime.now(timezone.utc).date() - timedelta(days=1))
    if first > last:
        raise ValueError("Wikipedia pageviews start in July 2015.")
    url = "https://wikimedia.org/api/rest_v1/metrics/pageviews/per-article/en.wikipedia/all-access/user/" + quote(title.replace(" ", "_"), safe="") + "/monthly/" + first.strftime("%Y%m%d") + "00/" + last.strftime("%Y%m%d") + "00"
    items = (client or PublicClient()).get(url)["items"]
    values = {r["timestamp"][:4] + "-" + r["timestamp"][4:6]: int(r["views"]) for r in items}
    coverage = {}
    for row in items:
        month = row["timestamp"][:4] + "-" + row["timestamp"][4:6]
        month_start = date.fromisoformat(month + "-01")
        month_end = month_start.replace(day=monthrange(month_start.year, month_start.month)[1])
        coverage[month] = {"through": str(min(last, month_end)), "complete": month_end <= last}
    for month in coverage:
        coverage[month]["fetched_at"] = datetime.now(timezone.utc).isoformat()
    write_context(path, {"pageviews": {name: values}, "pageview_coverage": {name: coverage}})
    return len(items)
