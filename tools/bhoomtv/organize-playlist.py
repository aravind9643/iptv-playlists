"""Reorganize a BhoomTV M3U into "Language | Genre" groups.

Usage: python organize-playlist.py [input.m3u] [output.m3u]
"""
import re
import sys
from collections import defaultdict

SRC = sys.argv[1] if len(sys.argv) > 1 else "all-channels-by-category.m3u"
DST = sys.argv[2] if len(sys.argv) > 2 else "all-channels-by-language.m3u"

# Language display order (Telugu first); anything else goes after, "Other" last.
LANG_ORDER = ["Telugu", "Tamil", "Hindi", "Kannada", "Malayalam", "Bengali", "Marathi", "Gujarati",
              "Punjabi", "Odia", "Bhojpuri", "Rajasthani", "Nepali", "Sinhala", "English", "Other"]
GENRE_ORDER = ["News", "Entertainment", "Movies", "Music", "Kids", "Devotional", "Infotainment", "Sports", "Regional"]

# source group -> (language, genre); None = work it out from the channel name
GROUP_MAP = {
    "Telugu TV": ("Telugu", None), "Telugu News": ("Telugu", "News"),
    "Tamil TV": ("Tamil", None), "Tamil News": ("Tamil", "News"), "Tamil Local TV": ("Tamil", "Regional"),
    "Hindi TV": ("Hindi", None), "Hindi News": ("Hindi", "News"), "National News": ("Hindi", "News"),
    "Malayalam TV": ("Malayalam", None), "Malayalam News": ("Malayalam", "News"),
    "Kannada TV": ("Kannada", None), "Bengali TV": ("Bengali", None), "Marathi TV": ("Marathi", None),
    "Gujarati TV": ("Gujarati", None), "Punjabi TV": ("Punjabi", None), "Oriya TV": ("Odia", None),
    "Bhojpuri TV": ("Bhojpuri", None), "Rajasthan TV": ("Rajasthani", None), "Nepali TV": ("Nepali", None),
    "Sri Lankan TV": ("Sinhala", None), "English TV": ("English", None), "World News": ("English", "News"),
    "Doordarshan TV": (None, None),
    "Kids": (None, "Kids"), "Movies": (None, "Movies"), "Music": (None, "Music"), "Sports": (None, "Sports"),
    "Devotional TV": (None, "Devotional"), "Infotainment": (None, "Infotainment"),
}

LANG_WORDS = [
    ("Telugu", r"telugu|gemini|\bmaa\b|star ?maa|\betv\b|tollywood|cinemalu|bhakthi tv|svbc|\btv9 telugu|janapadalu"),
    ("Tamil", r"tamil|\bsun (tv|music|news|life)|kollywood|vijay|polimer|kalaignar|thanthi|puthiyathalaimurai"),
    ("Malayalam", r"malayalam|asianet|mazhavil|surya|\bkerala|manorama|mathrubhumi"),
    ("Kannada", r"kannada|udaya|suvarna|sandalwood"),
    ("Bengali", r"bangla|bengali|kolkata"),
    ("Marathi", r"marathi|\bmaharashtra"),
    ("Gujarati", r"gujarat"), ("Punjabi", r"punjab|\bptc\b"), ("Odia", r"odia|oriya|odisha"),
    ("Bhojpuri", r"bhojpuri"), ("Nepali", r"nepal"), ("Sinhala", r"sinhala|sri lanka|\bsirasa|hiru|derana"),
    ("Hindi", r"hindi|\bdd (national|india|news)|bollywood|aaj tak|\bzee (tv|cinema|anmol)|sony (sab|max)|\bb4u"),
    ("English", r"english|\bbbc|\bcnn|bloomberg|al jazeera|\bnhk|france 24|\bdw\b|euronews|sky news|\bcbc"),
]
DD_LANG = [("Telugu", r"saptagiri|yadagiri"), ("Tamil", r"podhigai|tamil"), ("Malayalam", r"malayalam"),
           ("Kannada", r"chandana"), ("Bengali", r"bangla"), ("Marathi", r"sahyadri"), ("Gujarati", r"girnar"),
           ("Punjabi", r"punjabi"), ("Odia", r"odia"), ("English", r"\bindia\b")]
GENRE_WORDS = [
    ("News", r"news|\bnow\b|samachar|\btv9\b|\bntv\b|\bv6\b|sakshi|\babn\b|\bhmtv|\btv5\b|10 ?tv|aaj tak"),
    ("Kids", r"kids|cartoon|pogo|\bnick|disney|chintu|chutti|kochu|hungama|sonic|\bcn\b"),
    ("Devotional", r"bhakt|bhakth|bhakti|devotion|aastha|sanskar|\bsvbc|god\b|darshan|keerthana|tirumala|shubh"),
    ("Movies", r"movie|cinema|cinemalu|\bfilms?\b|multiplex|talkies|picture"),
    ("Music", r"music|musix|\bbeats|songs|\bhits\b|\b9xm|janapadalu|folk"),
    ("Sports", r"sport|cricket|\bten\b|football|wwe"),
    ("Infotainment", r"discovery|animal planet|nat ?geo|history|\bfood|health|travel|docu"),
]


def find(table, text):
    for value, rx in table:
        if re.search(rx, text, re.I):
            return value
    return None


def parse(path):
    entries, info = [], None
    for line in open(path, encoding="utf-8"):
        line = line.strip()
        if line.startswith("#EXTINF"):
            info = line
        elif line and not line.startswith("#") and info:
            attrs = dict(re.findall(r'([\w-]+)="([^"]*)"', info))
            title = info.rsplit(",", 1)[-1].strip() if '",' in info else info.split(",", 1)[-1]
            entries.append({"attrs": attrs, "title": title, "url": line})
            info = None
    return entries


def real_name(e):
    base = e["attrs"].get("tvg-name") or e["title"]
    m = re.match(r"^(.*?)\s*\((.+)\)\s*$", e["title"])
    label = m.group(2) if m else ""
    geo = bool(re.search(r"geo ?lock", label, re.I))
    label = re.sub(r"\s*[-–]?\s*(stream \d+|geo ?locked|multi audio|backup|link \d+)\s*$", "", label, flags=re.I).strip(" -")
    # use the stream's own label when it names a different channel (e.g. "Bangla Plus (Zee Bangla HD)")
    name = label if label and not re.fullmatch(r"stream \d+", label, re.I) and len(label) > 2 else base
    return re.sub(r"\s+", " ", name).strip(), geo


def classify(e, name):
    src = e["attrs"].get("group-title", "")
    lang, genre = GROUP_MAP.get(src, (None, None))
    text = f'{name} {e["attrs"].get("tvg-name", "")}'
    if src == "Doordarshan TV":
        lang = find(DD_LANG, text) or "Hindi"
    if lang is None:
        lang = find(LANG_WORDS, text) or "Other"
    if genre is None or genre == "Regional":
        guessed = find(GENRE_WORDS, text)
        genre = guessed or genre or "Entertainment"
    return lang, genre


def main():
    entries = parse(SRC)
    seen, groups = set(), defaultdict(lambda: defaultdict(list))
    dupes = 0
    for e in entries:
        if e["url"] in seen:
            dupes += 1
            continue
        seen.add(e["url"])
        name, geo = real_name(e)
        lang, genre = classify(e, name)
        groups[(lang, genre)][name].append((e, geo))

    # fold tiny language groups (<3 channels) into that language's Entertainment group
    for key in [k for k in groups if k[0] != "Other" and k[1] not in ("News", "Entertainment") and len(groups[k]) < 3]:
        for name, streams in groups.pop(key).items():
            groups[(key[0], "Entertainment")][name].extend(streams)

    def gkey(k):
        lang, genre = k
        li = LANG_ORDER.index(lang) if lang in LANG_ORDER else len(LANG_ORDER) - 1.5
        gi = GENRE_ORDER.index(genre) if genre in GENRE_ORDER else len(GENRE_ORDER)
        return (li, lang, gi, genre)

    out, count = ["#EXTM3U"], 0
    summary = []
    for key in sorted(groups, key=gkey):
        group = key[1] if key[0] == "Other" else f"{key[0]} | {key[1]}"  # no language -> genre-only group
        chans = groups[key]
        summary.append(f"{len(chans):4d} ch  {group}")
        for name in sorted(chans, key=str.casefold):
            streams = chans[name]
            logo = next((e["attrs"].get("tvg-logo") for e, _ in streams if e["attrs"].get("tvg-logo")), "")
            for i, (e, geo) in enumerate(streams, 1):
                title = name + (f" ({i})" if len(streams) > 1 else "") + (" [Geo]" if geo else "")
                out.append(f'#EXTINF:-1 tvg-name="{name.replace(chr(34), "")}" tvg-logo="{logo}" group-title="{group}",{title}')
                out.append(e["url"])
                count += 1
    with open(DST, "w", encoding="utf-8") as f:
        f.write("\n".join(out) + "\n")
    print("\n".join(summary))
    print(f"\n{count} streams, {len(groups)} groups, {dupes} duplicate URLs removed -> {DST}")


if __name__ == "__main__":
    main()
