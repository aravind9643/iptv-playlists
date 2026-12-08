"""Rebuild every BhoomTV playlist from the raw by-category download, in one go.

Usage:
  python tools/bhoomtv/update-playlists.py            # organize + TV guide + subsets + favourites + README stats
  python tools/bhoomtv/update-playlists.py --check    # ...and also remove dead streams first (takes ~2 min)

Steps:
  1. all-channels-by-category.m3u  -> all-channels-by-language.m3u   (organize-playlist.py, adds TV-guide ids)
  2. --check: drop dead streams from all-channels-by-language.m3u     (common/check-streams.py --fix)
  3. telugu-tv-and-news.m3u / telugu-tv-only.m3u cut from the organized playlist
  4. my-favorites.m3u from favorites.txt                              (common/make-favorites.py)
  5. the stats table in README.md
"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(HERE, "..", "common"))
import m3u  # noqa: E402

PL = os.path.join(ROOT, "playlists", "bhoomtv")
ALL = os.path.join(PL, "all-channels-by-language.m3u")
SUBSETS = {  # file -> which groups of the organized playlist go in it
    "telugu-tv-and-news.m3u": lambda g: g.startswith("Telugu |"),
    "telugu-tv-only.m3u": lambda g: g.startswith("Telugu |") and g != "Telugu | News",
}


def run(*args):
    print("\n$", " ".join(os.path.relpath(a, ROOT) if os.path.isabs(a) else a for a in args))
    subprocess.run([sys.executable, *args], check=True, env={**os.environ, "PYTHONIOENCODING": "utf-8"})


def readme_stats():
    raw = "https://raw.githubusercontent.com/aravind9643/iptv-playlists/main/playlists/bhoomtv/"
    rows = ["| Playlist | Channels | Streams | Groups | Built | Link for IPTV apps |", "|---|---:|---:|---:|---|---|"]
    for f in sorted(os.listdir(PL)):
        if f.endswith(".m3u"):
            path = os.path.join(PL, f)
            s = m3u.stats(m3u.read(path)[1])
            built = next((l.split("Built ", 1)[1].split(" ")[0] for l in open(path, encoding="utf-8") if l.startswith("# Built")), "-")
            rows.append(f"| [`{f}`](playlists/bhoomtv/{f}) | {s['channels']} | {s['streams']} | {s['groups']} | {built} | `{raw}{f}` |")
    readme = os.path.join(ROOT, "README.md")
    text = open(readme, encoding="utf-8").read()
    start, end = "<!-- STATS:bhoomtv -->", "<!-- /STATS:bhoomtv -->"
    if start in text:
        before, rest = text.split(start, 1)
        text = before + start + "\n" + "\n".join(rows) + "\n" + end + rest.split(end, 1)[1]
        open(readme, "w", encoding="utf-8", newline="\n").write(text)
        print("\nREADME stats updated")


def main():
    run(os.path.join(HERE, "organize-playlist.py"))
    if "--check" in sys.argv:
        run(os.path.join(ROOT, "tools", "common", "check-streams.py"), ALL, "--fix")

    header, entries = m3u.read(ALL)
    for name, keep in SUBSETS.items():
        sub = [e for e in entries if keep(e.group)]
        m3u.write(os.path.join(PL, name), sub, header, [m3u.stamp(sub, " · cut from all-channels-by-language.m3u")])
        print(f"\n{name}: {m3u.stamp(sub)}")

    run(os.path.join(ROOT, "tools", "common", "make-favorites.py"))
    readme_stats()


if __name__ == "__main__":
    main()
