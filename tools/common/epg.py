"""Match channel names to XMLTV guide ids so IPTV players can show 'now / next'."""
import gzip
import os
import re
import time
import urllib.request

from m3u import norm

CACHE_DIR = os.path.join(os.path.dirname(__file__), "..", ".cache")
SUFFIXES = ["hd", "sd", "4k", "us", "usa", "uk", "in", "india", "international", "intl", "tv", "channel", "live"]


def load_guide(url, max_age_hours=24):
    """Return {epg_id: [display names]} from an XMLTV guide (cached for a day)."""
    os.makedirs(CACHE_DIR, exist_ok=True)
    path = os.path.join(CACHE_DIR, re.sub(r"[^\w.]", "_", url.rsplit("/", 1)[-1]))
    if not os.path.exists(path) or time.time() - os.path.getmtime(path) > max_age_hours * 3600:
        req = urllib.request.Request(url, headers={"User-Agent": "iptv-playlists/1.0"})
        with urllib.request.urlopen(req, timeout=120) as r, open(path, "wb") as f:
            f.write(r.read())
    opener = gzip.open if path.endswith(".gz") else open
    guide = {}
    with opener(path, "rt", encoding="utf-8", errors="replace") as f:
        text = f.read()
    for cid, body in re.findall(r'<channel id="([^"]+)">(.*?)</channel>', text, re.S):
        guide[cid] = re.findall(r"<display-name[^>]*>([^<]+)</display-name>", body)
    return guide


def _variants(name):
    n = norm(name)
    out = [n]
    stripped = n
    changed = True
    while changed:                        # peel "hd", "tv", "usa"... off the end one at a time
        changed = False
        for s in SUFFIXES:
            if stripped.endswith(s) and len(stripped) > len(s) + 2:
                stripped = stripped[: -len(s)]
                out.append(stripped)
                changed = True
    return out


def build_index(guide):
    index = {}
    for cid, names in guide.items():
        for n in names + [cid.rsplit(".", 1)[0].replace(".", " ")]:
            for v in _variants(n):
                index.setdefault(v, cid)  # first (most exact) wins
    return index


def match(name, index, manual=None):
    if manual and name in manual:
        return manual[name]
    for v in _variants(name):
        if v in index:
            return index[v]
    return None
