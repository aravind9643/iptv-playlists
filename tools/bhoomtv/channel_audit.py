"""Two reports that find channels needing a `renames` entry in rules.json (written by organize-playlist.py):

  reports/bhoomtv/renamed-channels.md     channels whose stream is really another channel - the stream address is
                                          iptv-org's address for a different name, or names a known channel
                                          ("Tollywood Plus" -> .../GEMINI_TV/index.m3u8)
  reports/bhoomtv/possible-duplicates.md  channels in one language that look like the same channel under two names
                                          (same TV-guide id, or one name is a shortened form of the other)
"""
import json
import os
import re
from collections import defaultdict

import epg
import m3u

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
OUT = os.path.join(ROOT, "reports", "bhoomtv")
NL = chr(10)
IPTV_ORG_INDIA = "https://iptv-org.github.io/iptv/countries/in.m3u"
URL_NOISE = {"index", "playlist", "master", "chunklist", "live", "stream", "hls", "manifest", "media", "smil", "http",
             "https", "mono", "tracks", "video", "channel", "channels", "riptv", "fta", "out", "origin", "delay"}


def _same(a, b):
    return bool(set(epg._variants(a)) & set(epg._variants(b)))


def _known_names():
    """iptv-org's India channel names by normalized form, plus their stream urls -> name."""
    names, by_url = {}, {}
    try:
        _, entries = m3u.read(epg.fetch(IPTV_ORG_INDIA))
    except Exception:
        return names, by_url
    for e in entries:
        name = re.sub(r"\s*(\(\d{3,4}[pi]\)|\[[^\]]*\])", "", e.title).strip()
        by_url[e.url] = name
        n = m3u.norm(name)
        if len(n) >= 5:
            names.setdefault(n, name)
    return names, by_url


def renamed(channels, extra_by_url=None):
    """channels: [(language, name, [stream urls from the source itself])]."""
    names, by_url = _known_names()
    by_url.update(extra_by_url or {})
    rows = []
    for lang, name, urls in channels:
        for url in urls:
            real = by_url.get(url)
            why = "iptv-org lists this address as"
            if not real:
                tokens = [m3u.norm(t) for t in re.split(r"[/_\-.?=&]", url.split("://", 1)[-1])]
                real = next((names[t] for t in tokens if t in names and t not in URL_NOISE), None)
                why = "the address names"
            if real and m3u.norm(real) in m3u.norm(name):     # "R Plus" for "R Plus Gold": a sister channel
                real = None
            if real and not _same(real, name) and not _same(real, f"{name} {lang}"):
                rows.append(f"| {lang} | {name} | {why} **{real}** | `\"{name}\": \"{real}\"` |")
                break
    text = ("# Channels that may be listed under another name" + NL + NL +
            "The stream of each channel below looks like a different channel. If the suggestion is right, add the "
            "line from the last column to `renames` in `tools/bhoomtv/rules.json`." + NL + NL +
            "| Group | Listed as | Why | renames entry |" + NL + "|---|---|---|---|" + NL + NL.join(rows) + NL)
    _write("renamed-channels.md", text)
    return len(rows)


def duplicates(channels):
    """channels: [(language, name, tvg-id)]."""
    by_lang = defaultdict(list)
    for lang, name, tvg in channels:
        by_lang[lang].append((name, tvg))
    rows = []
    for lang, chans in by_lang.items():
        by_id = defaultdict(list)
        for name, tvg in chans:
            if tvg:
                by_id[tvg].append(name)
        for tvg, names in by_id.items():
            if len(names) > 1:
                rows.append(f"| {lang} | {' · '.join(sorted(names))} | same TV guide ({tvg}) |")
        seen = set()
        for i, (a, _) in enumerate(chans):
            for b, _ in chans[i + 1:]:
                key = tuple(sorted((a, b)))
                if key in seen or m3u.norm(a) == m3u.norm(b):
                    continue
                if _same(a, b) and not re.search(r"\b(US|USA|UK|ME|AU|APAC|DE)\b", a + " " + b):
                    seen.add(key)
                    rows.append(f"| {lang} | {a} · {b} | similar names |")
    text = ("# Possible duplicate channels" + NL + NL +
            "Channels that may be the same channel under two names. Feeds for other countries (US, UK...) are "
            "usually different and are left out of the name check. To merge two, add `\"Other name\": \"Name to keep\"` "
            "to `renames` in `tools/bhoomtv/rules.json`." + NL + NL +
            "| Group | Channels | Why |" + NL + "|---|---|---|" + NL + NL.join(rows) + NL)
    _write("possible-duplicates.md", text)
    return len(rows)


def _write(name, text):
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, name), "w", encoding="utf-8", newline=NL) as f:
        f.write(text)
