"""Small helpers for reading and writing M3U playlists. Used by every tool in this repo."""
import os
import re
from dataclasses import dataclass, field
from datetime import date


@dataclass
class Entry:
    title: str
    url: str
    attrs: dict = field(default_factory=dict)  # tvg-name, tvg-logo, tvg-id, group-title, ...

    @property
    def name(self):
        return self.attrs.get("tvg-name") or self.title

    @property
    def group(self):
        return self.attrs.get("group-title", "")


def read(path):
    """Return (header_attrs, entries)."""
    header, entries, info = {}, [], None
    with open(path, encoding="utf-8") as f:
        for raw in f:
            line = raw.strip()
            if line.startswith("#EXTM3U"):
                header = dict(re.findall(r'([\w-]+)="([^"]*)"', line))
            elif line.startswith("#EXTINF"):
                info = line
            elif line and not line.startswith("#") and info:
                head, _, title = info.partition('",') if '",' in info else info.rpartition(",")
                attrs = dict(re.findall(r'([\w-]+)="([^"]*)"', info))
                entries.append(Entry(title=title.strip(), url=line, attrs=attrs))
                info = None
    return header, entries


ATTR_ORDER = ["tvg-id", "tvg-chno", "tvg-name", "tvg-logo", "group-title"]


def write(path, entries, header=None, comments=()):
    """Write entries; header goes on the #EXTM3U line, comments become '# ...' lines players ignore."""
    head = "#EXTM3U" + "".join(f' {k}="{v}"' for k, v in (header or {}).items())
    lines = [head] + [f"# {c}" for c in comments]
    for e in entries:
        keys = [k for k in ATTR_ORDER if e.attrs.get(k)] + [k for k in e.attrs if k not in ATTR_ORDER and e.attrs[k]]
        attrs = "".join(f' {k}="{str(e.attrs[k]).replace(chr(34), chr(39))}"' for k in keys)
        lines += [f"#EXTINF:-1{attrs},{e.title}", e.url]
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)   # playlists/ isn't committed
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")


def stats(entries):
    return {
        "streams": len(entries),
        "channels": len({(e.group, e.name) for e in entries}),
        "groups": len({e.group for e in entries}),
    }


def stamp(entries, extra=""):
    s = stats(entries)
    return f"Built {date.today().isoformat()} · {s['channels']} channels · {s['streams']} streams · {s['groups']} groups{extra}"


def norm(name):
    """Normalise a channel name for matching: lowercase, '&'->'and', drop punctuation and spaces."""
    n = name.lower().replace("&", "and").replace("+", "plus")
    n = re.sub(r"\[.*?\]|\(\d+\)", "", n)          # drop "[Geo]" and "(2)" suffixes
    return re.sub(r"[^a-z0-9]", "", n)
