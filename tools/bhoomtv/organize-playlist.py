"""Regroup a BhoomTV playlist into one group per language (Telugu first), add TV-guide ids and a build stamp.

Usage:
  python tools/bhoomtv/organize-playlist.py [input.m3u] [output.m3u] [--no-epg] [--no-logos]

Defaults: sources/bhoomtv/all-channels-by-category.m3u -> playlists/bhoomtv/all-channels-by-language.m3u
Grouping rules and manual fixes live in tools/bhoomtv/rules.json.
"""
import json
import os
import re
import sys
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(HERE, "..", "common"))
import m3u  # noqa: E402
import epg  # noqa: E402
import logos  # noqa: E402
import poster_logos  # noqa: E402

RULES = json.load(open(os.path.join(HERE, "rules.json"), encoding="utf-8"))
LANGS, GENRES = RULES["languages"], RULES["genres"]
SUBCONTINENT = {"IN", "LK", "NP", "BD", "PK", "AE"}   # where Indian-language channels may take iptv-org logos from
OTHER = "Other"                              # group for channels whose language is unknown (Kids, Sports...)
CATS = RULES["site_categories"]
LANG_RX = [(l, re.compile(rx, re.I)) for l, rx in RULES["language_keywords"]]
GENRE_RX = [(g, re.compile(rx, re.I)) for g, rx in RULES["genre_keywords"]]
OVERRIDES = {k: v for k, v in RULES.get("overrides", {}).items() if not k.startswith("Example")}


def find(table, text):
    return next((v for v, rx in table if rx.search(text)), None)


def real_name(e):
    """'Tollywood Max (Zee Telugu HD - Stream 2)' -> 'Zee Telugu HD'; plain names pass through."""
    m = re.match(r"^(.*?)\s*\((.+)\)\s*(\[Geo\])?\s*$", e.title)
    label = m.group(2) if m else ""
    geo = bool(re.search(r"geo ?lock", label, re.I) or "[Geo]" in e.title)
    if re.fullmatch(r"\d+", label):          # already-organized input: "(2)" backup numbering
        label = ""
    label = re.sub(r"\s*[-–]?\s*(stream \d+|geo ?locked|multi audio|backup|link \d+)\s*$", "", label, flags=re.I).strip(" -")
    name = label if len(label) > 2 and not re.fullmatch(r"stream \d+", label, re.I) else e.name
    return re.sub(r"\s+", " ", name).strip(), geo


def classify(name, e):
    cats = [c.strip() for c in re.split(r"\s+·\s+", e.group.replace(" (Web player)", ""))]
    lang = genre = None
    for c in cats:
        l, g = CATS.get(c, (None, None))
        lang = lang or l
        if g and (genre in (None, "Entertainment", "Regional")):
            genre = g
    text = f"{name} {e.name}"
    if "Doordarshan TV" in cats:
        lang = lang or find(LANG_RX, text) or RULES["doordarshan_default_language"]
    if " | " in e.group:                     # input is already organized: keep its language/genre
        lang, genre = e.group.replace(" (Web player)", "").split(" | ", 1)
    lang = lang or find(LANG_RX, text)
    if genre in (None, "Entertainment", "Regional"):
        genre = find(GENRE_RX, text) or genre or "Entertainment"
    o = OVERRIDES.get(name) or OVERRIDES.get(e.name) or {}
    return o.get("language", lang), o.get("genre", genre)


def main(argv):
    args = [a for a in argv if not a.startswith("--")]
    src = args[0] if args else os.path.join(ROOT, "sources/bhoomtv/all-channels-by-category.m3u")
    dst = args[1] if len(args) > 1 else os.path.join(ROOT, "playlists/bhoomtv/all-channels-by-language.m3u")
    _, entries = m3u.read(src)

    seen, dupes = set(), 0
    groups = defaultdict(lambda: defaultdict(list))
    for e in entries:
        if e.url in seen:
            dupes += 1
            continue
        seen.add(e.url)
        name, geo = real_name(e)
        lang, genre = classify(name, e)
        groups[(lang, genre)][name].append((e, geo))

    # One group per language: genre only decides the order inside it (news, entertainment, movies...).
    by_lang = defaultdict(lambda: defaultdict(list))
    genre_of = {}
    for (lang, genre), chans in groups.items():
        for name, streams in chans.items():
            by_lang[lang or OTHER][name].extend(streams)
            genre_of.setdefault((lang or OTHER, name), genre)
    groups = by_lang

    pref = RULES.get("preferred_language")
    def order(lang):
        return (-1 if lang == pref else (LANGS.index(lang) if lang in LANGS else len(LANGS)), lang == OTHER, lang)

    def channel_order(lang, name):
        g = genre_of[(lang, name)]
        return (GENRES.index(g) if g in GENRES else len(GENRES), name.casefold())

    use_epg = "--no-epg" not in argv
    indexes, guides, manual_ids, matched = [], [], RULES["epg"].get("ids", {}), 0
    if use_epg:                              # guides are optional; a failed download never blocks a rebuild
        indexes, guides = epg.build_indexes(RULES["epg"]["urls"])
        use_epg = bool(guides)
    # Logos, best first: tv-logo/tv-logos (transparent PNGs) -> the TV guide's own channel icon -> iptv-org.
    # Channels with none of those get a square icon cut from the middle of the site's poster (logos/bhoomtv/).
    tv_logos, guide_icon, logo_index, better_logos = {}, {}, {}, 0
    if "--no-logos" not in argv:
        for label, load in (("tv-logos", logos.build_tv_logos_index), ("iptv-org", logos.build_index)):
            try:
                if label == "tv-logos":
                    tv_logos = load()
                else:
                    logo_index = load()
            except Exception as ex:
                print(f"Logo source {label} skipped:", ex)
        if use_epg:
            guide_icon = epg.guide_icons(guides)
    use_posters = RULES.get("logos", {}).get("use_site_posters", False)
    logo_from, poster_icons = defaultdict(int), set()

    out = []
    for key in sorted(groups, key=order):
        group = key
        for name in sorted(groups[key], key=lambda n: channel_order(key, n)):
            streams = groups[key][name]
            # A site post can carry other channels' streams ("Tollywood TV (Maa TV HD)"): its poster only
            # belongs to the channel the post is about, never to the channels it borrows streams from.
            own = lambda e: m3u.norm(name) in m3u.norm(e.attrs.get("tvg-name") or e.name)
            site_logo = next((e.attrs.get("tvg-logo") for e, _ in streams if own(e) and e.attrs.get("tvg-logo")), "")
            # try "NTV Telugu" before "NTV", and "ETV HD" (language word removed) after "ETV Telugu HD"
            lang = key if key != OTHER else ""
            names = [f"{name} {lang}", name, re.sub(r"\s*\b" + re.escape(lang) + r"\b", "", name).strip()] if lang else [name]
            tvg_id = (manual_ids.get(name) or next((i for n in names if (i := epg.match(n, indexes))), "")) if use_epg else ""
            matched += bool(tvg_id)
            manual_logo = RULES.get("logos", {}).get("urls", {}).get(name)
            # logos: never the name with its language word removed ("World Punjabi TV" -> "World" = Star World);
            # Indian-language channels only take iptv-org logos registered in the subcontinent ("PCN" = a US channel)
            logo_names = names[:2]
            countries = SUBCONTINENT if lang not in ("", "English") else None
            candidates = [("manual", manual_logo),
                          ("tv-logos", next((u for n in logo_names if (u := logos.match(n, tv_logos))), None)),
                          ("guide", guide_icon.get(tvg_id)),
                          ("iptv-org", next((u for n in logo_names if (u := logos.match(n, logo_index, countries))), None)),
                          ("site poster", site_logo if use_posters else None)]
            src, logo = next(((k, u) for k, u in candidates[:-1] if u), (None, None))
            if not src and "--no-logos" not in argv:      # local channel: square icon cut from the site's poster
                logo = poster_logos.make("bhoomtv", name, site_logo, poster_icons)
                src = "poster icon" if logo else None
            if not src:
                src, logo = next(((k, u) for k, u in candidates[-1:] if u), ("none", ""))
            logo_from[src] += 1
            better_logos += src not in ("site poster", "none", "poster icon")
            # every stream is written under the plain channel name; check-streams.py --best-only (or
            # update-playlists.py) then keeps just the best one, so players show each channel once
            for e, geo in streams:
                title = name + (" [Geo]" if geo else "")
                out.append(m3u.Entry(title, e.url, {"tvg-id": tvg_id or "", "tvg-name": name, "tvg-logo": logo, "group-title": group}))

    header = {"url-tvg": ",".join(guides)} if use_epg else {}
    channels = sum(len(v) for v in groups.values())
    m3u.write(dst, out, header, [m3u.stamp(out, f" · TV guide for {matched}/{channels} channels" if use_epg else "")])
    print(m3u.stamp(out), f"· {dupes} duplicate URLs removed", f"· EPG matched {matched}/{channels}" if use_epg else "",
          f"· clean logos {better_logos}/{channels}", "->", dst)
    if poster_icons:
        poster_logos.prune("bhoomtv", poster_icons)
    print("Logos from:", ", ".join(f"{k} {v}" for k, v in sorted(logo_from.items(), key=lambda kv: -kv[1])))


if __name__ == "__main__":
    main(sys.argv[1:])
