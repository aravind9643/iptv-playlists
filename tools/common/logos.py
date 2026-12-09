"""Find proper (square / landscape) channel logos in the public iptv-org database.

Data: https://iptv-org.github.io/api/channels.json and logos.json (cached for a day in tools/.cache).
"""
import json
import re

from epg import _variants, fetch

API = "https://iptv-org.github.io/api/"
COUNTRY_ORDER = ["IN", "LK", "NP", "BD", "PK", "AE", "GB", "US"]   # prefer Indian-subcontinent entries


def build_index():
    channels = json.load(open(fetch(API + "channels.json"), encoding="utf-8"))
    logos = json.load(open(fetch(API + "logos.json"), encoding="utf-8"))

    best = {}  # channel id -> logo url; prefer the main feed, in use, not taller than wide, then biggest
    def score(l):
        w, h = l.get("width") or 0, l.get("height") or 0
        return (l.get("feed") is None, l.get("in_use", True), h <= w * 1.1, w * h)
    for l in logos:
        cur = best.get(l["channel"])
        if cur is None or score(l) > score(cur):
            best[l["channel"]] = l
    rank = {c: i for i, c in enumerate(COUNTRY_ORDER)}
    channels.sort(key=lambda c: rank.get(c.get("country"), len(rank)))

    index = {}
    for c in channels:
        logo = best.get(c["id"])
        if not logo or c.get("closed") or c.get("is_nsfw"):
            continue
        for n in [c["name"], *c.get("alt_names", [])]:
            for v in _variants(n):
                index.setdefault(v, (logo["url"], c.get("country")))
    return index


def match(name, index, countries=None):
    """Logo url for name. countries: only accept entries from these countries (iptv-org index only)."""
    for v in _variants(name):
        hit = index.get(v)
        if hit is None:
            continue
        if isinstance(hit, tuple):
            url, country = hit
            if countries and country not in countries:
                continue
            return url
        return hit
    return None


# ---- tv-logo/tv-logos: curated transparent PNGs, one folder per country --------------------------------------
TV_LOGOS_TREE = "https://api.github.com/repos/tv-logo/tv-logos/git/trees/main?recursive=1"
TV_LOGOS_RAW = "https://raw.githubusercontent.com/tv-logo/tv-logos/main/"
TV_LOGOS_FOLDERS = ["countries/india/", "countries/sri-lanka/", "countries/nepal/", "countries/bangladesh/",
                    "countries/pakistan/", "countries/united-arab-emirates/", "countries/united-kingdom/",
                    "countries/united-states/", "countries/international/", "countries/world-asia/"]
_SUFFIX = re.compile(r"-(in|lk|np|bd|pk|ae|uk|us|int|asia)$")


def build_tv_logos_index():
    """{name variant: raw png url}; folders earlier in TV_LOGOS_FOLDERS win."""
    tree = json.load(open(fetch(TV_LOGOS_TREE), encoding="utf-8"))["tree"]
    rank = {f: i for i, f in enumerate(TV_LOGOS_FOLDERS)}
    files = []
    for t in tree:
        path = t["path"]
        folder = path.rsplit("/", 1)[0] + "/"
        if folder in rank and path.endswith(".png"):
            files.append((rank[folder], path))
    index = {}
    for _, path in sorted(files):
        name = _SUFFIX.sub("", path.rsplit("/", 1)[1][:-4]).replace("-", " ")
        for v in _variants(name):
            index.setdefault(v, TV_LOGOS_RAW + path)
    return index
