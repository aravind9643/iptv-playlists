"""Build a short "my favourites" playlist from favorites.txt.

Usage:
  python tools/common/make-favorites.py [--list favorites.txt] [--source playlists/bhoomtv/all-channels-by-language.m3u]
                                        [--out playlists/bhoomtv/my-favorites.m3u]

Every stream of each listed channel is kept (backups numbered), in the order of the list.
Channels are numbered 1, 2, 3... in list order (tvg-chno), so you can jump to them with the remote.
"## Section" lines in the list become the playlist groups. Names that aren't found are reported.
"""
import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, HERE)
import m3u  # noqa: E402


def read_list(path):
    section, items = "Favourites", []
    for line in open(path, encoding="utf-8"):
        line = line.strip()
        if line.startswith("##"):
            section = line.lstrip("#").strip() or section
        elif line and not line.startswith("#"):
            items.append((section, line))
    return items


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--list", default=os.path.join(ROOT, "favorites.txt"))
    ap.add_argument("--source", default=os.path.join(ROOT, "playlists/bhoomtv/all-channels-by-language.m3u"))
    ap.add_argument("--out", default=os.path.join(ROOT, "playlists/bhoomtv/my-favorites.m3u"))
    ap.add_argument("--missing-report", help="write the names that weren't found here (one per line; empty file = all found)")
    a = ap.parse_args()

    header, entries = m3u.read(a.source)
    by_name = {}
    for e in entries:
        by_name.setdefault(m3u.norm(e.name), []).append(e)

    out, missing, number = [], [], 0
    for section, wanted in read_list(a.list):
        streams = by_name.get(m3u.norm(wanted), [])[:1]   # one stream per channel (the playlist's best one)
        if not streams:
            missing.append(wanted)
            continue
        number += 1                      # channel number = position in favorites.txt (type it on the remote)
        for i, e in enumerate(streams, 1):
            geo = " [Geo]" if "[Geo]" in e.title else ""
            title = e.name + (f" ({i})" if len(streams) > 1 else "") + geo
            out.append(m3u.Entry(title, e.url, {**e.attrs, "tvg-chno": str(number), "group-title": section}))

    m3u.write(a.out, out, header, [m3u.stamp(out, f" · from {os.path.basename(a.source)}")])
    print(m3u.stamp(out), "->", os.path.relpath(a.out, ROOT))
    if a.missing_report:
        os.makedirs(os.path.dirname(os.path.abspath(a.missing_report)), exist_ok=True)
        with open(a.missing_report, "w", encoding="utf-8", newline="\n") as f:
            f.writelines(m + "\n" for m in missing)
    if missing:
        print(f"Not found in {os.path.basename(a.source)} ({len(missing)}): " + ", ".join(missing))


if __name__ == "__main__":
    main()
