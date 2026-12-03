"""Conservative local release matching; no audio or ISRC equivalence claim."""
import re
import unicodedata


def normalized(text):
    text = unicodedata.normalize("NFKD", str(text)).casefold()
    text = "".join(c for c in text if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^\w]+", " ", text).split())


def identify(frame):
    # Earliest observed metadata prevents later edits changing historical keys.
    metadata = frame.sort_values("ts", kind="stable").drop_duplicates("uri").set_index("uri")
    artist, names = metadata.artist, metadata.track
    keys = {uri: normalized(artist[uri]) + " | " + normalized(title) for uri, title in names.items()}
    result = frame.copy()
    result["recording"] = result.uri.map(keys)
    result["artist_key"] = result.uri.map(artist).map(normalized)
    return result


def recording_frame(frame):
    """Reuse all statistics with release IDs merged, retaining a playable URI."""
    result = frame.copy()
    if "recording" not in result:
        result = identify(result)
    result["spotify_uri"] = result.uri
    result["uri"] = result.recording
    names = result.groupby(["artist_key", "artist"]).size().reset_index(name="n").sort_values("n", ascending=False).drop_duplicates("artist_key").set_index("artist_key").artist
    result["artist"] = result.artist_key.map(names)
    return result
