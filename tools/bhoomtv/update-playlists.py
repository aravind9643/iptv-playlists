"""Rebuild every BhoomTV playlist from the raw by-category download, in one go.

Usage:
  python tools/bhoomtv/update-playlists.py            # organize + TV guide + one stream per channel + languages + favourites + README stats
  python tools/bhoomtv/update-playlists.py --check    # ...and also remove dead streams first (takes ~2 min)

Steps:
  1. sources/bhoomtv/all-channels-by-language.m3u (or -by-category) -> all-channels-by-language.m3u  (one group per language)
  2. one stream per channel: --check keeps the fastest working one (check-streams.py --fix --best-only),
     without --check the first one
  4. my-favorites.m3u from favorites.txt                              (common/make-favorites.py)
  4b. languages/<language>.m3u - one playlist per language (with at least MIN_LANGUAGE_CHANNELS channels)
  5. the stats tables in README.md
  6. reports/bhoomtv/: history.md, changes.md, epg-coverage.md, missing-favorites.txt  (see reports.py)
"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(HERE, "..", "common"))
import m3u  # noqa: E402
sys.path.insert(0, HERE)
import reports  # noqa: E402

PL = os.path.join(ROOT, "playlists", "bhoomtv")
ALL = os.path.join(PL, "all-channels-by-language.m3u")
LANG_DIR = os.path.join(PL, "languages")
MIN_LANGUAGE_CHANNELS = 10
PAGES = "https://aravind9643.github.io/iptv-playlists/"   # playlists are published here (not committed)


def run(*args):
    print("\n$", " ".join(os.path.relpath(a, ROOT) if os.path.isabs(a) else a for a in args))
    subprocess.run([sys.executable, *args], check=True, env={**os.environ, "PYTHONIOENCODING": "utf-8"})


GENRE_PLAYLISTS = ["News", "Movies"]          # extra playlists for the preferred language: telugu-news.m3u ...


def favourites_first(entries):
    """Channels listed in favorites.txt go to the top of their language group, in list order."""
    fav = []
    for line in open(os.path.join(ROOT, "favorites.txt"), encoding="utf-8"):
        line = line.strip()
        if line and not line.startswith("#"):
            fav.append(m3u.norm(line))
    rank = {n: i for i, n in enumerate(dict.fromkeys(fav))}
    group_pos = {}
    for i, e in enumerate(entries):
        group_pos.setdefault(e.group, i)
    keyed = [(group_pos[e.group], rank.get(m3u.norm(e.name), len(rank)), i, e) for i, e in enumerate(entries)]
    return [k[-1] for k in sorted(keyed, key=lambda k: k[:3])]


NUMBERS = os.path.join(HERE, "channel-numbers.json")
PICKS = os.path.join(HERE, "stream-picks.json")           # each channel's chosen stream, kept while it works
FIRST_SEEN = os.path.join(HERE, "first-seen.json")        # date each channel first appeared -> new-channels.m3u
HIDE = os.path.join(ROOT, "hide.txt")


def hide_unwanted(entries):
    """Drop channels listed in hide.txt (one name per line, # comments)."""
    if not os.path.exists(HIDE):
        return entries
    with open(HIDE, encoding="utf-8") as f:
        names = {m3u.norm(l) for l in (x.strip() for x in f) if l and not l.startswith("#")}
    kept = [e for e in entries if m3u.norm(e.name) not in names]
    print(f"hide.txt: {len(entries) - len(kept)} channels hidden")
    return kept


def number_channels(entries):
    """Give every channel a fixed number (tvg-chno), kept in channel-numbers.json so it never changes:
    each language has its own block of 1000 (Telugu 1001+, then the others in rules.json order, Other last)."""
    import json
    rules = json.load(open(os.path.join(HERE, "rules.json"), encoding="utf-8"))
    pref = rules.get("preferred_language")
    langs = [pref] + [l for l in rules["languages"] if l != pref]
    numbers = json.load(open(NUMBERS, encoding="utf-8")) if os.path.exists(NUMBERS) else {}
    used = set(numbers.values())
    for e in entries:
        key = f"{e.group}|{e.name}"
        if key not in numbers:
            block = (langs.index(e.group) + 1 if e.group in langs else len(langs) + 1) * 1000
            n = block + 1
            while n in used:
                n += 1
            numbers[key] = n
            used.add(n)
        e.attrs["tvg-chno"] = str(numbers[key])
    with open(NUMBERS, "w", encoding="utf-8", newline=chr(10)) as f:
        json.dump(dict(sorted(numbers.items(), key=lambda kv: kv[1])), f, ensure_ascii=False, indent=0)
        f.write(chr(10))
    return entries


def save_state(entries):
    """stream-picks.json (today's stream per channel) and first-seen.json (when each channel appeared)."""
    import json
    from datetime import date
    if "--check" in sys.argv:                           # only checked picks are worth keeping
        with open(PICKS, "w", encoding="utf-8", newline=chr(10)) as f:
            json.dump({f"{e.group}|{e.name}": e.url for e in entries}, f, ensure_ascii=False, indent=0, sort_keys=True)
    seen = json.load(open(FIRST_SEEN, encoding="utf-8")) if os.path.exists(FIRST_SEEN) else {}
    first_run = not seen
    today = date.today().isoformat()
    for e in entries:
        seen.setdefault(f"{e.group}|{e.name}", "2000-01-01" if first_run else today)   # first run: nothing is "new"
    with open(FIRST_SEEN, "w", encoding="utf-8", newline=chr(10)) as f:
        json.dump(seen, f, ensure_ascii=False, indent=0, sort_keys=True)
    return seen


def new_channels_playlist(header, entries, seen, days=7):
    """new-channels.m3u: channels that first appeared in the last `days` days, newest first."""
    from datetime import date, timedelta
    since = (date.today() - timedelta(days=days)).isoformat()
    new = [e for e in entries if seen.get(f"{e.group}|{e.name}", "") >= since]
    new.sort(key=lambda e: seen[f"{e.group}|{e.name}"], reverse=True)
    out = [m3u.Entry(e.title, e.url, {**e.attrs, "group-title": f"New · {e.group}"}) for e in new]
    m3u.write(os.path.join(PL, "new-channels.m3u"), out, header,
              [m3u.stamp(out, f" · channels added in the last {days} days")])
    print(f"new-channels.m3u: {len(out)} channels")


def genre_playlists(header, entries):
    import json
    path = os.path.join(ROOT, "tools", ".cache", "bhoomtv-genres.json")
    if not os.path.exists(path):
        return
    genres = json.load(open(path, encoding="utf-8"))
    pref = json.load(open(os.path.join(HERE, "rules.json"), encoding="utf-8")).get("preferred_language", "Telugu")
    for g in GENRE_PLAYLISTS:
        sub = [e for e in entries if e.group == pref and genres.get(f"{pref}|{e.name}") == g]
        fn = f"{pref.lower()}-{g.lower()}.m3u"
        m3u.write(os.path.join(LANG_DIR, fn), sub, header, [m3u.stamp(sub, f" · {pref} {g} from all-channels-by-language.m3u")])
        print(f"languages/{fn}: {len(sub)} channels")


def language_playlists(header, entries):
    """languages/<lang>.m3u for every language group; drops files of languages that fell below the minimum."""
    by_lang = {}
    for e in entries:
        if e.group != "Other":
            by_lang.setdefault(e.group, []).append(e)
    os.makedirs(LANG_DIR, exist_ok=True)
    keep = set()
    for lang, sub in by_lang.items():
        if len({e.name for e in sub}) >= MIN_LANGUAGE_CHANNELS:
            fn = lang.lower() + ".m3u"
            keep.add(fn)
            m3u.write(os.path.join(LANG_DIR, fn), sub, header, [m3u.stamp(sub, " · cut from all-channels-by-language.m3u")])
    for fn in os.listdir(LANG_DIR):
        if fn.endswith(".m3u") and fn not in keep:
            os.remove(os.path.join(LANG_DIR, fn))
    print(f"\nlanguages/: {len(keep)} playlists")


def _replace_block(text, key, rows):
    start, end = f"<!-- {key} -->", f"<!-- /{key} -->"
    if start not in text:
        return text
    before, rest = text.split(start, 1)
    return before + start + "\n" + "\n".join(rows) + "\n" + end + rest.split(end, 1)[1]


def readme_stats():
    import importlib.util
    spec = importlib.util.spec_from_file_location("build_site", os.path.join(ROOT, "tools", "build-site.py"))
    site = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(site)
    link = lambda f: PAGES + site.SHORT.get(f, f)
    rows = ["| Playlist | Channels | Streams | Groups | Built | Link for IPTV apps |", "|---|---:|---:|---:|---|---|"]
    for f in sorted(os.listdir(PL)):
        if f.endswith(".m3u"):
            path = os.path.join(PL, f)
            s = m3u.stats(m3u.read(path)[1])
            built = next((l.split("Built ", 1)[1].split(" ")[0] for l in open(path, encoding="utf-8") if l.startswith("# Built")), "-")
            rows.append(f"| [`{f}`]({link(f)}) | {s['channels']} | {s['streams']} | {s['groups']} | {built} | `{link(f)}` |")
    langs = ["| Language | Channels | Streams | Link for IPTV apps |", "|---|---:|---:|---|"]
    for f in sorted(os.listdir(LANG_DIR)):
        s = m3u.stats(m3u.read(os.path.join(LANG_DIR, f))[1])
        langs.append(f"| {f[:-4].title()} | {s['channels']} | {s['streams']} | `{link(f)}` |")
    readme = os.path.join(ROOT, "README.md")
    text = open(readme, encoding="utf-8").read()
    text = _replace_block(text, "STATS:bhoomtv", rows)
    text = _replace_block(text, "LANGUAGES:bhoomtv", langs)
    open(readme, "w", encoding="utf-8", newline="\n").write(text)
    print("\nREADME stats updated")


def main():
    import json
    # yesterday's channel list: from the committed stream picks (the playlists themselves aren't committed)
    before = {k.split("|", 1)[1] for k in json.load(open(PICKS, encoding="utf-8"))} if os.path.exists(PICKS) else set()
    run(os.path.join(HERE, "organize-playlist.py"))
    if "--check" in sys.argv:
        organized = len(m3u.read(ALL)[1])
        os.makedirs(reports.OUT, exist_ok=True)
        run(os.path.join(ROOT, "tools", "common", "check-streams.py"), ALL, "--fix", "--best-only",
            "--hidden-report", os.path.join(reports.OUT, "hidden-channels.txt"), "--prefer", PICKS)
    else:                                    # no check: keep each channel's first stream
        header, entries = m3u.read(ALL)
        seen = set()
        entries = [e for e in entries if not ((e.group, e.name) in seen or seen.add((e.group, e.name)))]
        m3u.write(ALL, entries, header, [m3u.stamp(entries, " · first stream per channel (not checked)")])

    header, entries = m3u.read(ALL)
    entries = number_channels(favourites_first(hide_unwanted(entries)))
    with open(ALL, encoding="utf-8") as f:
        comments = [l[2:].rstrip() for l in f if l.startswith("# ")]
    m3u.write(ALL, entries, header, comments)
    language_playlists(header, entries)
    genre_playlists(header, entries)
    new_channels_playlist(header, entries, save_state(entries))

    run(os.path.join(ROOT, "tools", "common", "make-favorites.py"),
        "--missing-report", os.path.join(reports.OUT, "missing-favorites.txt"))

    if "--check" in sys.argv:
        reports.history(entries, organized - len(entries))
    added, gone = reports.changes(before, reports.channel_names(entries))
    ok, n = reports.epg_coverage(entries)
    print(f"\nreports/bhoomtv: {len(added)} channels added, {len(gone)} removed · TV guide {ok}/{n}")
    readme_stats()


if __name__ == "__main__":
    main()
