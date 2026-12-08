"""Find proper (square / landscape) channel logos in the public iptv-org database.

Data: https://iptv-org.github.io/api/channels.json and logos.json (cached for a day in tools/.cache).
"""
import json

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
                index.setdefault(v, logo["url"])
    return index


def match(name, index):
    for v in _variants(name):
        if v in index:
            return index[v]
    return None
