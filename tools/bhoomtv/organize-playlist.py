"""Regroup a BhoomTV playlist into one group per language (Telugu first), add TV-guide ids and a build stamp.

Usage:
  python tools/bhoomtv/organize-playlist.py [input.m3u] [output.m3u] [--no-epg] [--no-logos]

Defaults: sources/bhoomtv/all-channels-by-language.m3u (or ...-by-category.m3u, whichever is newer) -> playlists/bhoomtv/all-channels-by-language.m3u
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
import iptv_org  # noqa: E402
import poster_logos  # noqa: E402
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import channel_audit  # noqa: E402

RULES = json.load(open(os.path.join(HERE, "rules.json"), encoding="utf-8"))
LANGS, GENRES = RULES["languages"], RULES["genres"]
SUBCONTINENT = {"IN", "LK", "NP", "BD", "PK", "AE"}   # where Indian-language channels may take iptv-org logos from
NL = chr(10)
RENAMES = {k: v for k, v in RULES.get("renames", {}).items() if not k.startswith("_")}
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
        if c in RULES["languages"]:           # by-language export from the builder: the group is the language
            l = c
        lang = lang or l
        if g and (genre in (None, "Entertainment", "Regional")):
            genre = g
    text = f"{name} {e.name}"
    if "Doordarshan TV" in cats:
        lang = lang or find(LANG_RX, text) or RULES["doordarshan_default_language"]
    if " | " in e.group:                     # input is already organized: keep its language/genre
        lang, genre = e.group.replace(" (Web player)", "").split(" | ", 1)
    lang = lang or find(LANG_RX, text) or RULES.get("default_language")
    if genre in (None, "Entertainment", "Regional"):
        genre = find(GENRE_RX, text) or genre or "Entertainment"
    o = OVERRIDES.get(name) or OVERRIDES.get(e.name) or {}
    return o.get("language", lang), o.get("genre", genre)


def default_source():
    """The newest export in sources/bhoomtv: by language (preferred) or by category."""
    files = [os.path.join(ROOT, "sources/bhoomtv", f) for f in ("all-channels-by-language.m3u", "all-channels-by-category.m3u")]
    files = [f for f in files if os.path.exists(f)]
    return max(files, key=os.path.getmtime) if files else files


def main(argv):
    args = [a for a in argv if not a.startswith("--")]
    src = args[0] if args else default_source()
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
        name = RENAMES.get(name, name)
        lang, genre = classify(name, e)
        groups[(lang, genre)][name].append((e, geo))

    # Second source: iptv-org. A channel we already have gets its streams as extra backups (the checker keeps
    # the best); a channel we don't have is added. Matching is per language, on the usual name variants.
    added_from_iptv_org = extra_streams = 0
    extra = RULES.get("extra_sources", {}).get("iptv-org", {})
    if extra.get("languages") and "--no-iptv-org" not in argv:
        known = {}                                    # (lang, name variant) -> (lang, genre, channel name)
        for (lang, genre), chans in groups.items():
            for name in chans:
                for n in ([name, f"{name} {lang}"] if lang else [name]):
                    for v in epg._variants(n):
                        known.setdefault((lang, v), (lang, genre, name))
        more = iptv_org.load_free_tv(RULES["extra_sources"]["free-tv"]["groups"]) if "free-tv" in RULES.get("extra_sources", {}) else []
        for lang, genre, name, geo, e in iptv_org.load(extra["languages"]) + more:
            if lang is None:                          # Free-TV: language from the name, like site channels
                lang, genre = classify(name, m3u.Entry(name, e.url, {"group-title": ""}))
            if name in RENAMES:
                name = RENAMES[name]
                e.attrs["tvg-name"] = name
            o = RULES.get("overrides", {}).get(name, {})
            lang, genre = o.get("language", lang), o.get("genre", genre)
            if e.url in seen:
                continue
            seen.add(e.url)
            hit = next((known[(lang, v)] for v in epg._variants(name) if (lang, v) in known), None)
            if hit:
                groups[hit[:2]][hit[2]].append((e, geo))
                extra_streams += 1
            else:
                genre = genre or find(GENRE_RX, name) or "Entertainment"
                groups[(lang, genre)][name].append((e, geo))
                for v in epg._variants(name):
                    known.setdefault((lang, v), (lang, genre, name))
                added_from_iptv_org += 1
        print(f"iptv-org + Free-TV: {extra_streams} extra streams for existing channels, {added_from_iptv_org} new streams")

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
    logo_from, poster_icons, to_check = defaultdict(int), set(), []

    out = []
    for key in sorted(groups, key=order):
        group = key
        for name in sorted(groups[key], key=lambda n: channel_order(key, n)):
            streams = groups[key][name]
            # A site post can carry other channels' streams ("Tollywood TV (Maa TV HD)"): its poster only
            # belongs to the channel the post is about, never to the channels it borrows streams from.
            own = lambda e: not e.attrs.get("x-source") and m3u.norm(name) in m3u.norm(e.attrs.get("tvg-name") or e.name)
            stream_logo = next((e.attrs.get("tvg-logo") for e, _ in streams if e.attrs.get("x-source") and e.attrs.get("tvg-logo")), None)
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
                          ("iptv-org stream", stream_logo),
                          ("site poster", site_logo if use_posters else None)]
            src, logo = next(((k, u) for k, u in candidates[:-1] if u), (None, None))
            if not src and "--no-logos" not in argv:      # local channel: square icon cut from the site's poster
                logo = poster_logos.make("bhoomtv", name, site_logo, poster_icons)
                src = "poster icon" if logo else None
            if not src:
                src, logo = next(((k, u) for k, u in candidates[-1:] if u), ("none", ""))
            logo_from[src] += 1
            # a logo found only through a shortened name ("Aaj Tak SD" -> "aajtak") goes in the logo-check report
            index = {"tv-logos": tv_logos, "iptv-org": logo_index}.get(src)
            if index is not None and not any(m3u.norm(n) in index for n in logo_names):
                to_check.append((key, name, src, logo))
            better_logos += src not in ("site poster", "none", "poster icon")
            # every stream is written under the plain channel name; check-streams.py --best-only (or
            # update-playlists.py) then keeps just the best one, so players show each channel once
            for e, geo in streams:
                title = name + (" [Geo]" if geo else "")
                out.append(m3u.Entry(title, e.url, {"tvg-id": tvg_id or "", "tvg-name": name, "tvg-logo": logo, "group-title": group}))

    audit_streams, audit_ids = [], []
    for key in groups:
        for name, streams in groups[key].items():
            own_urls = [e.url for e, _ in streams if not e.attrs.get("x-source")]
            if own_urls:
                audit_streams.append((key, name, own_urls))
    for e in out:
        audit_ids.append((e.group, e.name, e.attrs.get("tvg-id", "")))
    audit_ids = list(dict.fromkeys(audit_ids))
    print(f"Audit: {channel_audit.renamed(audit_streams)} possibly renamed channels, "
          f"{channel_audit.duplicates(audit_ids)} possible duplicates (reports/bhoomtv/)")

    if to_check:
        os.makedirs(os.path.join(ROOT, "reports", "bhoomtv"), exist_ok=True)
        rows = [f"| {g} | {n} | {src} | <img src=\"{u}\" height=\"40\"> |" for g, n, src, u in to_check]
        text = ("# Logos to check" + NL + NL + "These logos were found through a shortened name (HD, TV, USA removed), so "
                "they are usually right but worth a glance. Fix a wrong one with `logos.urls` in "
                "`tools/bhoomtv/rules.json`." + NL + NL + "| Group | Channel | From | Logo |" + NL + "|---|---|---|---|" + NL
                + NL.join(rows) + NL)
        with open(os.path.join(ROOT, "reports", "bhoomtv", "logo-check.md"), "w", encoding="utf-8", newline=NL) as f:
            f.write(text)

    # genre of every channel, for genre playlists (update-playlists.py) - groups themselves are language-only
    os.makedirs(os.path.join(ROOT, "tools", ".cache"), exist_ok=True)
    with open(os.path.join(ROOT, "tools", ".cache", "bhoomtv-genres.json"), "w", encoding="utf-8") as f:
        json.dump({f"{lang}|{name}": g for (lang, name), g in genre_of.items()}, f, ensure_ascii=False)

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
