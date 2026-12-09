"""Match channel names to XMLTV guide ids so IPTV players can show 'now / next'.

Several guides can be combined: ids are looked up guide by guide, in the order given.
"""
import gzip
import os
import re
import time
import urllib.request

from m3u import norm

CACHE_DIR = os.path.join(os.path.dirname(__file__), "..", ".cache")
SUFFIXES = ["hd", "sd", "4k", "us", "usa", "uk", "in", "india", "international", "intl", "tv", "channel", "live"]
PREFIXES = ["star", "sun"]          # "STAR MAA" ~ "Maa", "Sun Gemini" ~ "Gemini"
# A shortened name that ends up as one of these words says nothing about the channel ("Star Movies" -> "movies",
# "Telugu One" -> "one"): such variants are never used for matching. Only the full name may be generic.
GENERIC = {"news", "movies", "movie", "music", "world", "one", "cinema", "sports", "sport", "kids", "history",
           "plus", "gold", "live", "channel", "tv", "films", "comedy", "shorts", "classic", "hits", "local", "city",
           "bhakti", "bhakthi", "devotional", "action", "drama", "life", "max", "prime", "gem", "first"}


def fetch(url, max_age_hours=24):
    """Download url into tools/.cache (re-used for a day) and return the local path."""
    os.makedirs(CACHE_DIR, exist_ok=True)
    path = os.path.join(CACHE_DIR, re.sub(r"[^\w.]", "_", url.split("://", 1)[-1]))
    if not os.path.exists(path) or time.time() - os.path.getmtime(path) > max_age_hours * 3600:
        headers = {"User-Agent": "iptv-playlists/1.0"}
        if "api.github.com" in url and os.environ.get("GITHUB_TOKEN"):   # avoid the shared-IP rate limit in Actions
            headers["Authorization"] = "Bearer " + os.environ["GITHUB_TOKEN"]
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=180) as r:
            data = r.read()
        with open(path, "wb") as f:
            f.write(data)
    return path


def load_guide(url):
    """Return {epg_id: [display names]} from an XMLTV guide (gzip or plain)."""
    raw = open(fetch(url), "rb").read()
    text = (gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw).decode("utf-8", "replace")
    guide = {}
    for cid, body in re.findall(r'<channel id="([^"]+)"[^>]*>(.*?)</channel>', text, re.S):
        names = re.findall(r"<display-name[^>]*>([^<]+)</display-name>", body)
        guide[cid] = [re.sub(r"^[A-Z]{2} - ", "", n) for n in names]   # "IN - ZEE TELUGU" -> "ZEE TELUGU"
    return guide


def _variants(name):
    n = norm(name)
    out, stripped, changed = [n], n, True
    while changed:                        # peel "hd", "tv", "usa"... off the end one at a time
        changed = False
        for s in SUFFIXES:
            if stripped.endswith(s) and len(stripped) > len(s) + 2:
                stripped = stripped[: -len(s)]
                out.append(stripped)
                changed = True
    for v in list(out):
        for p in PREFIXES:
            if v.startswith(p) and len(v) > len(p) + 2:
                out.append(v[len(p):])
    # Telugu/Hindi spellings vary: "Bhakthi" = "Bhakti", "Jyothi" = "Jyoti", "Subhavaartha" = "Subhavartha"
    out += [_spelling(v) for v in out if _spelling(v) != v]
    return [out[0]] + [v for v in dict.fromkeys(out[1:]) if v not in GENERIC and len(v) >= 3]


def _spelling(v):
    v = v.replace("th", "t").replace("dh", "d").replace("bh", "b").replace("sh", "s")
    return re.sub(r"([aeiou])" + chr(92) + "1+", chr(92) + "1", v)


def build_index(guide):
    index = {}
    for cid, names in guide.items():
        id_name = re.sub(r"\.[a-z]{2}$", "", cid).replace(".", " ")
        for n in names + [id_name]:
            for v in _variants(n):
                index.setdefault(v, cid)  # first (most exact) wins
    return index


def build_indexes(urls):
    """One index per guide; a guide that fails to download is skipped (and reported)."""
    indexes, used = [], []
    for url in urls:
        try:
            indexes.append(build_index(load_guide(url)))
            used.append(url)
        except Exception as ex:
            print(f"TV guide skipped ({url}): {ex}")
    return indexes, used


def match(name, indexes, manual=None):
    if manual and name in manual:
        return manual[name]
    for variant in _variants(name):      # most exact name variant first, across all guides
        for index in indexes:
            if variant in index:
                return index[variant]
    return None


def guide_icons(urls):
    """{epg_id: channel icon url} from the guides' <channel><icon src=...> (first guide wins)."""
    icons = {}
    for url in urls:
        try:
            raw = open(fetch(url), "rb").read()
            text = (gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw).decode("utf-8", "replace")
        except Exception:
            continue
        for cid, body in re.findall(r'<channel id="([^"]+)"[^>]*>(.*?)</channel>', text, re.S):
            m = re.search(r'<icon src="([^"]+)"', body)
            if m:
                icons.setdefault(cid, m.group(1).replace("http://", "https://", 1))
    return icons
