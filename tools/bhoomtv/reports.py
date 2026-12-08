"""Reports written by update-playlists.py into reports/bhoomtv/.

  history.md        one line per --check run: channels, streams, streams removed      (health trend)
  changes.md        channels added / removed compared with the previous build          (release notes)
  epg-coverage.md   channels that still have no TV guide id or no logo                (what to fix in rules.json)
  missing-favorites.txt   favourites with no stream left (empty = all fine)           (written by make-favorites.py)
"""
import os
import sys
from collections import Counter
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "common"))
import m3u  # noqa: E402

ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
OUT = os.path.join(ROOT, "reports", "bhoomtv")


def _write(name, text):
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, name), "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def channel_names(entries):
    return {e.name for e in entries}


def history(entries, removed):
    path = os.path.join(OUT, "history.md")
    head = "# Playlist health\n\nOne line per stream check of `all-channels-by-language.m3u`.\n\n" \
           "| Date (UTC) | Channels | Streams | Dead streams removed |\n|---|---:|---:|---:|\n"
    rows = open(path, encoding="utf-8").read().split("|---:|\n", 1)[1] if os.path.exists(path) else ""
    s = m3u.stats(entries)
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")
    _write("history.md", head + rows + f"| {today} | {s['channels']} | {s['streams']} | {removed} |\n")


def changes(before, after):
    added, gone = sorted(after - before), sorted(before - after)
    lines = [f"# Changes since the previous build\n",
             f"{len(after)} channels now · **{len(added)} added** · **{len(gone)} removed**\n"]
    if added:
        lines += ["## Added", *[f"- {n}" for n in added], ""]
    if gone:
        lines += ["## Removed", *[f"- {n}" for n in gone], ""]
    _write("changes.md", "\n".join(lines) + "\n")
    return added, gone


def epg_coverage(entries):
    seen, no_epg, no_logo = set(), [], []
    for e in entries:
        if e.name in seen:
            continue
        seen.add(e.name)
        if not e.attrs.get("tvg-id"):
            no_epg.append((e.group, e.name))
        if not e.attrs.get("tvg-logo"):
            no_logo.append((e.group, e.name))
    n = len(seen)
    per_group = Counter(g for g, _ in no_epg)
    lines = ["# TV guide & logo coverage\n",
             f"- TV guide: **{n - len(no_epg)} / {n}** channels ({100 * (n - len(no_epg)) // max(n, 1)}%)",
             f"- Logo: **{n - len(no_logo)} / {n}** channels\n",
             "Fix a missing guide by adding the channel to `epg.ids` in `tools/bhoomtv/rules.json` "
             "(look up the id in the guide files listed in `epg.urls`).\n",
             "## Channels without a TV guide, by group\n"]
    for group in sorted(per_group, key=lambda g: (not g.startswith("Telugu"), g)):
        names = sorted(nm for g, nm in no_epg if g == group)
        lines += [f"<details><summary>{group} ({len(names)})</summary>\n", *[f"- {x}" for x in names], "\n</details>\n"]
    _write("epg-coverage.md", "\n".join(lines))
    return n - len(no_epg), n
