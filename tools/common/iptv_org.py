"""Streams from the public iptv-org collection (https://github.com/iptv-org/iptv), one playlist per language.

Used to fill in channels a source doesn't have, and to give channels it does have extra backup streams
(the stream checker then keeps the best one). Lists are cached for a day in tools/.cache.
"""
import re

import m3u
from epg import fetch

LIST_URL = "https://iptv-org.github.io/iptv/languages/{code}.m3u"
# their category -> our genre (anything else: decided by our own keyword rules)
GENRES = {"News": "News", "Movies": "Movies", "Music": "Music", "Kids": "Kids", "Animation": "Kids",
          "Religious": "Devotional", "Sports": "Sports", "Documentary": "Infotainment", "Education": "Infotainment",
          "Entertainment": "Entertainment", "General": "Entertainment", "Comedy": "Entertainment", "Series": "Entertainment"}


def clean_name(title):
    """'6 TV Telugu (576p) [Not 24/7]' -> ('6 TV Telugu', geo=False); '[Geo-blocked]' -> geo=True."""
    geo = "geo-blocked" in title.lower()
    name = re.sub(r"\s*\[[^\]]*\]", "", title)               # [Not 24/7], [Geo-blocked]
    name = re.sub(r"\s*\(\d{3,4}[pi]\)", "", name)            # (576p), (1080i)
    return re.sub(r"\s+", " ", name).strip(), geo


def load(languages):
    """languages: {iptv-org language code: our language name}. Returns [(language, genre or None, name, geo, Entry)]."""
    out = []
    for code, lang in languages.items():
        try:
            _, entries = m3u.read(fetch(LIST_URL.format(code=code)))
        except Exception as ex:
            print(f"iptv-org {code} skipped: {ex}")
            continue
        for e in entries:
            name, geo = clean_name(e.title)
            cats = e.attrs.get("group-title", "").split(";")
            genre = next((GENRES[c] for c in cats if c in GENRES), None)
            entry = m3u.Entry(name, e.url, {"tvg-name": name, "tvg-logo": e.attrs.get("tvg-logo", ""),
                                            "x-source": "iptv-org"})
            out.append((lang, genre, name, geo, entry))
    return out
