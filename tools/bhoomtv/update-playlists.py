"""Rebuild every BhoomTV playlist from the raw by-category download, in one go.

Usage:
  python tools/bhoomtv/update-playlists.py            # organize + TV guide + subsets + favourites + README stats
  python tools/bhoomtv/update-playlists.py --check    # ...and also remove dead streams first (takes ~2 min)

Steps:
  1. all-channels-by-category.m3u  -> all-channels-by-language.m3u   (organize-playlist.py, adds TV-guide ids)
  2. --check: drop dead streams from all-channels-by-language.m3u     (common/check-streams.py --fix)
  3. telugu-tv-and-news.m3u / telugu-tv-only.m3u cut from the organized playlist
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
RAW = "https://raw.githubusercontent.com/aravind9643/iptv-playlists/main/"
SUBSETS = {  # file -> which groups of the organized playlist go in it
    "telugu-tv-and-news.m3u": lambda g: g.startswith("Telugu |"),
    "telugu-tv-only.m3u": lambda g: g.startswith("Telugu |") and g != "Telugu | News",
}


def run(*args):
    print("\n$", " ".join(os.path.relpath(a, ROOT) if os.path.isabs(a) else a for a in args))
    subprocess.run([sys.executable, *args], check=True, env={**os.environ, "PYTHONIOENCODING": "utf-8"})


def language_playlists(header, entries):
    """languages/<lang>.m3u for every language group; drops files of languages that fell below the minimum."""
    by_lang = {}
    for e in entries:
        if " | " in e.group:
            by_lang.setdefault(e.group.split(" | ", 1)[0], []).append(e)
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
    raw = RAW + "playlists/bhoomtv/"
    rows = ["| Playlist | Channels | Streams | Groups | Built | Link for IPTV apps |", "|---|---:|---:|---:|---|---|"]
    for f in sorted(os.listdir(PL)):
        if f.endswith(".m3u"):
            path = os.path.join(PL, f)
            s = m3u.stats(m3u.read(path)[1])
            built = next((l.split("Built ", 1)[1].split(" ")[0] for l in open(path, encoding="utf-8") if l.startswith("# Built")), "-")
            rows.append(f"| [`{f}`](playlists/bhoomtv/{f}) | {s['channels']} | {s['streams']} | {s['groups']} | {built} | `{raw}{f}` |")
    langs = ["| Language | Channels | Streams | Link for IPTV apps |", "|---|---:|---:|---|"]
    for f in sorted(os.listdir(LANG_DIR)):
        s = m3u.stats(m3u.read(os.path.join(LANG_DIR, f))[1])
        langs.append(f"| {f[:-4].title()} | {s['channels']} | {s['streams']} | `{raw}languages/{f}` |")
    readme = os.path.join(ROOT, "README.md")
    text = open(readme, encoding="utf-8").read()
    text = _replace_block(text, "STATS:bhoomtv", rows)
    text = _replace_block(text, "LANGUAGES:bhoomtv", langs)
    open(readme, "w", encoding="utf-8", newline="\n").write(text)
    print("\nREADME stats updated")


def main():
    before = reports.channel_names(m3u.read(ALL)[1]) if os.path.exists(ALL) else set()
    run(os.path.join(HERE, "organize-playlist.py"))
    if "--check" in sys.argv:
        organized = len(m3u.read(ALL)[1])
        run(os.path.join(ROOT, "tools", "common", "check-streams.py"), ALL, "--fix")

    header, entries = m3u.read(ALL)
    for name, keep in SUBSETS.items():
        sub = [e for e in entries if keep(e.group)]
        m3u.write(os.path.join(PL, name), sub, header, [m3u.stamp(sub, " · cut from all-channels-by-language.m3u")])
        print(f"\n{name}: {m3u.stamp(sub)}")

    language_playlists(header, entries)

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
