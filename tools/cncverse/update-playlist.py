"""Build an M3U playlist from the CNCVerse Bridge Stremio addon.

Live TV channel ids embed their stream (url, headers, DRM) as base64 JSON, so
those are decoded directly. Catalog items without a url (e.g. highlights) are
resolved through the addon's /stream endpoint.

Usage: python tools/cncverse/update-playlist.py [manifest_url]
"""
import base64, json, re, sys, urllib.request, urllib.parse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "common"))
import epg  # noqa: E402
import m3u  # noqa: E402

# Language and TV-guide settings are shared with the BhoomTV playlists.
RULES = json.loads((ROOT / "tools" / "bhoomtv" / "rules.json").read_text(encoding="utf-8"))
LANG_RX = [(l, re.compile(rx, re.I)) for l, rx in RULES["language_keywords"]]
OVERRIDES = {k: v for k, v in RULES.get("overrides", {}).items() if not k.startswith("Example")}
LANG_ORDER = [RULES["preferred_language"]] + [l for l in RULES["languages"] if l != RULES["preferred_language"]]
LANG_ORDER += [l for l in ("Assamese", "French", "Sindhi") if l not in LANG_ORDER]
GENRE_ORDER = RULES["genres"]
# JioTV guide first (these are JioTV channels), then the all-OTT guide, then the shared Indian guides.
EPG_URLS = ["https://avkb.short.gy/jioepg.xml.gz", "https://avkb.short.gy/epg.xml.gz"] + RULES["epg"]["urls"]

# JioTV's public channel list gives each channel's language; ids below are its channelLanguageId values.
JIO_LIST = ("https://jiotvapi.cdn.jio.com/apis/v3.0/getMobileChannelList/get/"
            "?langId=6&os=android&devicetype=phone&usertype=JIO&version=343")
JIO_LANGS = {1: "Hindi", 2: "Marathi", 3: "Punjabi", 4: "Urdu", 5: "Bengali", 6: "English", 7: "Malayalam",
             8: "Tamil", 9: "Gujarati", 10: "Odia", 11: "Telugu", 12: "Bhojpuri", 13: "Kannada",
             14: "Assamese", 15: "Nepali", 16: "French", 21: "Sindhi"}


def jio_languages():
    """Channel-name variant -> language from JioTV's channel list (empty if it can't be fetched)."""
    try:
        req = urllib.request.Request(JIO_LIST, headers={"User-Agent": "okhttp/4.9.3"})
        with urllib.request.urlopen(req, timeout=60) as r:
            channels = json.load(r)["result"]
    except Exception as ex:
        print("JioTV channel list skipped:", ex)
        return {}
    out = {}
    for c in channels:
        lang = JIO_LANGS.get(c.get("channelLanguageId"))
        if lang:
            for v in epg._variants(c["channel_name"]):
                out.setdefault(v, lang)
    return out


def known_languages():
    """Channel-name variant -> language: JioTV's list first, then the organized BhoomTV playlist."""
    known = jio_languages()
    src = ROOT / "playlists" / "bhoomtv" / "all-channels-by-language.m3u"
    if src.exists():
        for e in m3u.read(str(src))[1]:
            lang = e.attrs.get("group-title", "")
            if lang in RULES["languages"]:
                for v in epg._variants(e.attrs.get("tvg-name") or e.name):
                    known.setdefault(v, lang)
    return known


def language(name, known):
    o = OVERRIDES.get(name, {})
    if o.get("language"):
        return o["language"]
    hit = next((known[v] for v in epg._variants(name) if v in known), None)
    return hit or next((l for l, rx in LANG_RX if rx.search(name)), None)

MANIFEST = sys.argv[1] if len(sys.argv) > 1 else \
    "https://cncverse.dpdns.org/u/p_i7pl1rwa8tt3va/manifest.json"
BASE = MANIFEST.rsplit("/", 1)[0]
OUT = ROOT / "JioTV.m3u"


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def decode(meta_id):
    raw = meta_id.split(":", 1)[1]
    raw = raw.replace("-", "+").replace("_", "/")
    txt = base64.b64decode(raw + "=" * (-len(raw) % 4)).decode("utf-8", "replace")
    payload = txt.split("::", 1)[1] if "::" in txt else txt
    data = json.loads(payload)
    return data if isinstance(data, list) else [data]


def catalog(cat):
    metas, skip = [], 0
    while True:
        url = f"{BASE}/catalog/{cat['type']}/{cat['id']}"
        url += f"/skip={skip}.json" if skip else ".json"
        page = get(url).get("metas", [])
        new = [m for m in page if m["id"] not in {x["id"] for x in metas}]
        if not new:
            return metas
        metas += new
        skip = len(metas)


def stream_entries(meta):
    out = []
    for s in get(f"{BASE}/stream/{meta['type']}/{urllib.parse.quote(meta['id'], safe='')}.json").get("streams", []):
        if s.get("url"):
            hdrs = (s.get("behaviorHints") or {}).get("proxyHeaders", {}).get("request", {})
            out.append({"url": s["url"], "title": meta["name"], "headers": hdrs})
    return out


def entries_for(meta):
    try:
        items = [i for i in decode(meta["id"]) if i.get("url")]
    except Exception:
        items = []
    if not items:
        try:
            items = stream_entries(meta)
        except Exception as e:
            print("  stream failed:", meta.get("name"), e)
    return items


_KEY_SERVERS = {}


def is_clearkey(license_url):
    """True when the licence server hands out ClearKey JSON ({"keys": [...]}) instead of Widevine.
    Probed once per server path (e.g. https://sxcce.dpdns.org/jtv/ck/)."""
    server = license_url.split("?", 1)[0].rsplit("/", 1)[0]
    if server not in _KEY_SERVERS:
        try:
            req = urllib.request.Request(license_url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=20) as r:
                _KEY_SERVERS[server] = "keys" in json.loads(r.read(65536))
        except Exception:
            _KEY_SERVERS[server] = False
    return _KEY_SERVERS[server]


_CLEARKEYS = {}   # licence URL -> "kid:key,kid:key" in hex, filled by prefetch_clearkeys()


def _b64hex(s):
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4)).hex()


def _fetch_clearkeys(license_url):
    try:
        req = urllib.request.Request(license_url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=20) as r:
            keys = json.loads(r.read(65536)).get("keys", [])
        return ",".join(f"{_b64hex(k['kid'])}:{_b64hex(k['k'])}" for k in keys) or None
    except Exception:
        return None


def prefetch_clearkeys(urls):
    """Players like OTT Navigator and TiviMate can't fetch ClearKey keys from a URL, so the keys are
    written into the playlist. A URL whose keys can't be fetched is kept as a URL."""
    urls = [u for u in set(urls) if is_clearkey(u)]
    with ThreadPoolExecutor(16) as ex:
        for u, k in zip(urls, ex.map(_fetch_clearkeys, urls)):
            if k:
                _CLEARKEYS[u] = k
    print(f"ClearKey keys inlined for {len(_CLEARKEYS)} of {len(urls)} channels")


def extinf(meta, item, group, tvg_id=""):
    name = item.get("title") or meta["name"]
    logo = item.get("poster") or meta.get("poster", "")
    tid = f'tvg-id="{tvg_id}" ' if tvg_id else ""
    lines = [f'#EXTINF:-1 {tid}tvg-name="{name}" tvg-logo="{logo}" group-title="{group}",{name}']
    hdr = dict(item.get("headers") or {})
    if item.get("userAgent"):
        hdr["User-Agent"] = item["userAgent"]
    if item.get("cookie"):
        hdr["Cookie"] = item["cookie"]
    url = item["url"]
    if ".mpd" in url:
        lines.append("#KODIPROP:inputstream.adaptive.manifest_type=mpd")
    if item.get("keyid") and item.get("key"):
        lines.append("#KODIPROP:inputstream.adaptive.license_type=clearkey")
        lines.append(f"#KODIPROP:inputstream.adaptive.license_key={item['keyid']}:{item['key']}")
    elif item.get("drmKeys"):
        k = ",".join(f"{a}:{b}" for a, b in item["drmKeys"].items())
        lines.append("#KODIPROP:inputstream.adaptive.license_type=clearkey")
        lines.append(f"#KODIPROP:inputstream.adaptive.license_key={k}")
    elif item.get("licenseUrl"):
        kind = "clearkey" if is_clearkey(item["licenseUrl"]) else "com.widevine.alpha"
        lines.append(f"#KODIPROP:inputstream.adaptive.license_type={kind}")
        key = _CLEARKEYS.get(item["licenseUrl"], item["licenseUrl"])
        lines.append(f"#KODIPROP:inputstream.adaptive.license_key={key}")
    if hdr.get("User-Agent"):
        lines.append(f"#EXTVLCOPT:http-user-agent={hdr['User-Agent']}")
    if hdr.get("Referer"):
        lines.append(f"#EXTVLCOPT:http-referrer={hdr['Referer']}")
    if hdr:
        url += "|" + "&".join(f"{k}={urllib.parse.quote(str(v), safe='')}" for k, v in hdr.items())
    lines.append(url)
    return "\n".join(lines)


def main():
    man = get(MANIFEST)
    known = known_languages()
    indexes, guides = epg.build_indexes(EPG_URLS)
    manual_ids = RULES["epg"].get("ids", {})
    rows, seen = [], set()
    for cat in man.get("catalogs", []):
        label = cat["name"].replace(" (tv)", "").strip("🎬📺 ").strip()
        metas = catalog(cat)
        with ThreadPoolExecutor(16) as ex:
            results = list(ex.map(entries_for, metas))
        n = 0
        for meta, items in zip(metas, results):
            for item in items:
                if item["url"] in seen:
                    continue
                seen.add(item["url"])
                name = item.get("title") or meta["name"]
                genre = item.get("nation") or (meta.get("genres") or [""])[0] or ""
                if "Highlights" in label:
                    group, tvg_id = "Sports Highlights", ""
                else:
                    group = language(name, known) or "Other"
                    tvg_id = epg.match(name, indexes, manual_ids) or ""
                rows.append((group, genre, name, meta, item, tvg_id))
                n += 1
        print(f"{cat['name']}: {len(metas)} items, {n} streams")

    def gkey(g):
        return LANG_ORDER.index(g) if g in LANG_ORDER else len(LANG_ORDER) + (g == "Sports Highlights")
    def genkey(g):
        return GENRE_ORDER.index(g) if g in GENRE_ORDER else len(GENRE_ORDER)
    rows.sort(key=lambda r: (gkey(r[0]), genkey(r[1]), r[2].lower()))
    prefetch_clearkeys(r[4]["licenseUrl"] for r in rows if r[4].get("licenseUrl"))
    blocks = [extinf(m, it, g, t) for g, _, _, m, it, t in rows]

    header = f'#EXTM3U url-tvg="{",".join(guides)}"' if guides else "#EXTM3U"
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(header + "\n" + "\n".join(blocks) + "\n", encoding="utf-8")
    counts = {}
    for r in rows:
        counts[r[0]] = counts.get(r[0], 0) + 1
    print(f"Wrote {len(blocks)} entries, {sum(1 for r in rows if r[5])} with guide ids -> {OUT}")
    print(", ".join(f"{g} {c}" for g, c in sorted(counts.items(), key=lambda x: gkey(x[0]))))


if __name__ == "__main__":
    main()
