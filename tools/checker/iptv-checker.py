"""IPTV Checker - test M3U playlists and Xtream Codes accounts in a local web page.

    python tools/checker/iptv-checker.py            # opens http://127.0.0.1:8765 in your browser
    python tools/checker/iptv-checker.py --port 9000 --no-browser

Needs only Python 3.9+ (no packages). Everything runs on your own PC: the page talks to this script, and this
script talks to the stream servers. Nothing is sent anywhere else, and Xtream passwords are kept in memory only.

M3U tab     paste a playlist URL, open a .m3u file or paste its text -> every stream is tested:
            status, response time, HTTP code, stream type, resolution, bitrate, codecs, server, redirects.
            Export the working ones as a new .m3u, or everything as CSV.
Xtream tab  server + username + password -> account status, expiry date, connections, allowed formats, server
            time zone, number of live / movie / series items, then optionally test the live channels.
Stalker tab portal URL + MAC address (MAG / Ministra portals) -> account info, channel / movie / series
            categories, then optionally test the live channels (a fresh link is requested for each one).
"""
import argparse
import csv
import gzip
import io
import json
import re
import ssl
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import webbrowser
import zlib
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) VLC/3.0.20 LibVLC/3.0.20"
NO_VERIFY = ssl.create_default_context()
NO_VERIFY.check_hostname = False
NO_VERIFY.verify_mode = ssl.CERT_NONE           # many IPTV servers use self-signed certificates


# ------------------------------------------------------------------ fetching ------------------------------------
def http_get(url, timeout=10, size=65536, ranged=True):
    """GET up to `size` bytes. Returns dict(code, body, ctype, final, server, ms). Raises on network errors."""
    headers = {"User-Agent": UA, "Accept": "*/*"}
    if ranged:
        headers["Range"] = f"bytes=0-{size - 1}"
    t0 = time.time()
    req = urllib.request.Request(url, headers=headers)
    try:
        r = urllib.request.urlopen(req, timeout=timeout, context=NO_VERIFY)
    except urllib.error.HTTPError as e:
        if e.code == 416:                         # range refused - the file exists
            return {"code": 416, "body": b"", "ctype": "", "final": url, "server": e.headers.get("Server", ""),
                    "ms": int((time.time() - t0) * 1000)}
        raise
    with r:
        body = r.read(size)
        ms = int((time.time() - t0) * 1000)
        if body[:2] == b"\x1f\x8b":
            try:
                body = gzip.decompress(body)
            except Exception:
                body = zlib.decompressobj(31).decompress(body)
        return {"code": r.status, "body": body, "ctype": r.headers.get("Content-Type", ""), "final": r.geturl(),
                "server": r.headers.get("Server", ""), "ms": ms}


def first_uri(text, base):
    for line in text.splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            return urllib.parse.urljoin(base, line)
    return None


def probe(url, timeout=10):
    """Test one stream. Returns a dict with everything we could find out."""
    info = {"url": url, "status": "unknown", "reason": "", "code": "", "ms": "", "type": "", "resolution": "",
            "bitrate": "", "codecs": "", "fps": "", "variants": "", "server": "", "final_url": "", "segment": ""}
    try:
        r = http_get(url, timeout)
        info.update(code=r["code"], ms=r["ms"], server=r["server"], final_url=r["final"] if r["final"] != url else "")
        body, ctype = r["body"], r["ctype"].lower()
        text = body.decode("utf-8", "ignore").lstrip("﻿ \r\n")
        if text.startswith("#EXTM3U"):
            info["type"] = "HLS"
            return _hls(info, text, r["final"], timeout)
        if "<MPD" in text[:800]:
            info["type"] = "DASH"
            heights = [int(h) for h in re.findall(r'height="(\d+)"', text)]
            bw = [int(b) for b in re.findall(r'bandwidth="(\d+)"', text)]
            info.update(status="ok", resolution=f"{max(heights)}p" if heights else "",
                        bitrate=_kbps(max(bw)) if bw else "", reason="DASH manifest (may be DRM protected)"
                        if "ContentProtection" in text else "DASH manifest")
            return info
        if body[:1] == b"G" or "mp2t" in ctype:
            info.update(type="MPEG-TS", status="ok", reason="live TS stream")
            return info
        if "video" in ctype or "octet-stream" in ctype or body[4:8] in (b"ftyp", b"moov"):
            info.update(type=ctype.split(";")[0] or "video", status="ok", reason="video data")
            return info
        if r["code"] == 416:
            info.update(status="ok", reason="answers (range refused)")
            return info
        info.update(status="unknown", type=ctype.split(";")[0], reason="not a stream: " + (ctype or "unknown type"))
    except urllib.error.HTTPError as e:
        info["code"] = e.code
        info["server"] = e.headers.get("Server", "") if e.headers else ""
        if e.code in (404, 410):
            info.update(status="dead", reason=f"HTTP {e.code} - not found")
        elif e.code in (401, 403):
            info.update(status="blocked", reason=f"HTTP {e.code} - refused (often region / user-agent lock; may play in an app)")
        elif e.code == 429:
            info.update(status="unknown", reason="HTTP 429 - too many requests")
        else:
            info.update(status="unknown", reason=f"HTTP {e.code}")
    except urllib.error.URLError as e:
        reason = str(e.reason)
        dns = "getaddrinfo" in reason or "Name or service not known" in reason or "No address" in reason
        info.update(status="dead" if dns else "unknown", reason=("server not found (DNS)" if dns else reason[:120]))
    except Exception as e:
        info.update(status="unknown", reason=type(e).__name__ + (": " + str(e)[:80] if str(e) else ""))
    return info


def _kbps(bps):
    return f"{bps / 1_000_000:.1f} Mbps" if bps >= 1_000_000 else f"{bps // 1000} kbps"


def _hls(info, text, base, timeout):
    """Read an HLS master playlist (variants, resolution, bitrate, codecs) and follow it to the first segment."""
    variants = re.findall(r"#EXT-X-STREAM-INF:([^\n]*)", text)
    if variants:
        res = [(int(w), int(h)) for w, h in re.findall(r"RESOLUTION=(\d+)x(\d+)", text)]
        bws = [int(b) for b in re.findall(r"[^-]BANDWIDTH=(\d+)", "," + text)]
        codecs = sorted(set(re.findall(r'CODECS="([^"]+)"', text)))
        fps = re.findall(r"FRAME-RATE=([\d.]+)", text)
        info.update(variants=len(variants),
                    resolution=" / ".join(f"{h}p" for h in sorted({h for _, h in res}, reverse=True)),
                    bitrate=_kbps(max(bws)) if bws else "", codecs=", ".join(codecs)[:80],
                    fps=f"{float(max(fps, key=float)):g}" if fps else "")
    try:
        for _ in range(3):                                   # master -> media playlist
            if "#EXT-X-STREAM-INF" not in text:
                break
            uri = first_uri(text, base)
            r = http_get(uri, timeout)
            text, base = r["body"].decode("utf-8", "ignore"), r["final"]
            if not text.lstrip("﻿ \r\n").startswith("#EXTM3U"):
                info.update(status="broken", reason="variant playlist is not HLS")
                return info
        if "#EXT-X-KEY" in text and "METHOD=NONE" not in text:
            info["codecs"] = (info["codecs"] + " · encrypted").strip(" ·")
        if "#EXTINF" not in text:
            info.update(status="broken", reason="playlist has no segments")
            return info
        seg = first_uri(text, base)
        r = http_get(seg, timeout, 4096)
        info["segment"] = f"{r['code']} {r['ctype'].split(';')[0]}".strip()
        info.update(status="ok", reason="plays (segment downloaded)")
    except urllib.error.HTTPError as e:
        info.update(status="broken", reason=f"manifest ok, segment HTTP {e.code}", segment=str(e.code))
    except Exception as e:
        info.update(status="broken", reason=f"manifest ok, segment failed ({type(e).__name__})")
    return info


# ------------------------------------------------------------------ playlists -----------------------------------
def parse_m3u(text):
    """Return (header attrs, [entry dicts])."""
    header, entries, cur = {}, [], None
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("#EXTM3U"):
            header = dict(re.findall(r'([\w-]+)="([^"]*)"', line))
        elif line.startswith("#EXTINF"):
            attrs = dict(re.findall(r'([\w-]+)="([^"]*)"', line))
            name = line.rsplit(",", 1)[1].strip() if "," in line else ""
            cur = {"name": name or attrs.get("tvg-name", ""), "group": attrs.get("group-title", ""),
                   "logo": attrs.get("tvg-logo", ""), "tvg_id": attrs.get("tvg-id", ""), "extinf": line}
        elif line and not line.startswith("#"):
            e = cur or {"name": line.rsplit("/", 1)[-1][:60], "group": "", "logo": "", "tvg_id": "", "extinf": ""}
            e["url"] = line
            entries.append(e)
            cur = None
    return header, entries


def load_text(source):
    if re.match(r"https?://", source.strip()):
        r = http_get(source.strip(), timeout=30, size=50_000_000, ranged=False)
        return r["body"].decode("utf-8", "replace")
    return source


# ------------------------------------------------------------------ xtream codes --------------------------------
def xtream_parts(server, user, pw):
    """Accept either a server address or a full get.php / player_api.php link and return (base, user, pass)."""
    q = urllib.parse.urlparse(server.strip())
    params = urllib.parse.parse_qs(q.query)
    user = user or params.get("username", [""])[0]
    pw = pw or params.get("password", [""])[0]
    base = f"{q.scheme or 'http'}://{q.netloc or q.path.split('/')[0]}"
    return base.rstrip("/"), user, pw


def xtream_api(base, user, pw, action="", timeout=20, size=80_000_000):
    url = f"{base}/player_api.php?username={urllib.parse.quote(user)}&password={urllib.parse.quote(pw)}"
    if action:
        url += "&action=" + action
    r = http_get(url, timeout=timeout, size=size, ranged=False)
    return json.loads(r["body"].decode("utf-8", "replace") or "null"), r


def _short(ts):
    try:
        d = datetime.fromtimestamp(int(ts), timezone.utc)
        return f"{d.month}/{d.day}/{d.year}"
    except (TypeError, ValueError):
        return "Unlimited" if ts in (None, "", "null", 0, "0") else str(ts)


def _date(ts):
    try:
        return datetime.fromtimestamp(int(ts), timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    except (TypeError, ValueError):
        return "unlimited" if ts in (None, "", "null") else str(ts)


def xtream_info(server, user, pw):
    base, user, pw = xtream_parts(server, user, pw)
    if not (user and pw):
        return {"error": "Username and password are needed."}
    try:
        data, r = xtream_api(base, user, pw)
    except urllib.error.HTTPError as e:
        return {"error": f"Server answered HTTP {e.code}" + (" - wrong username/password or blocked" if e.code in (401, 403) else "")}
    except json.JSONDecodeError:
        return {"error": "The server did not return Xtream data (is this an Xtream Codes server?)"}
    except Exception as e:
        return {"error": f"Cannot reach the server: {e}"}
    if not isinstance(data, dict) or not data.get("user_info"):
        return {"error": "Login failed - the server returned no account (wrong username/password?)"}
    u, s = data.get("user_info", {}), data.get("server_info", {})
    if str(u.get("auth", 1)) == "0":
        return {"error": "Login failed - wrong username or password"}
    exp = u.get("exp_date")
    days = ""
    try:
        days = int((int(exp) - time.time()) // 86400)
    except (TypeError, ValueError):
        pass
    info = {
        "base": base, "response_ms": r["ms"],
        "account": {
            "Username": u.get("username", user), "Status": u.get("status", ""),
            "Expires": _date(exp) + (f"  ({days} days left)" if days != "" and days >= 0 else "  (expired)" if days != "" else ""),
            "Created": _date(u.get("created_at")), "Trial": "yes" if str(u.get("is_trial")) == "1" else "no",
            "Active connections": u.get("active_cons", ""), "Max connections": u.get("max_connections", ""),
            "Allowed formats": ", ".join(u.get("allowed_output_formats") or []),
            "Message": u.get("message", ""),
        },
        "server": {
            "URL": s.get("url", ""), "Port": s.get("port", ""), "HTTPS port": s.get("https_port", ""),
            "Protocol": s.get("server_protocol", ""), "RTMP port": s.get("rtmp_port", ""),
            "Time zone": s.get("timezone", ""), "Server time": s.get("time_now", ""),
        },
        "links": {
            "M3U (all)": f"{base}/get.php?username={user}&password=***&type=m3u_plus&output=ts",
            "M3U (HLS)": f"{base}/get.php?username={user}&password=***&type=m3u_plus&output=m3u8",
            "EPG": f"{base}/xmltv.php?username={user}&password=***",
        },
        "counts": {},
    }
    info["categories"] = {}
    for label, action, cat_action in (("Live", "get_live_streams", "get_live_categories"),
                                      ("VOD", "get_vod_streams", "get_vod_categories"),
                                      ("Series", "get_series", "get_series_categories")):
        try:
            items, _ = xtream_api(base, user, pw, action, timeout=90)
            items = items if isinstance(items, list) else []
            info["counts"][label] = f"{len(items):,}"
        except Exception as e:
            items, info["counts"][label] = [], f"error ({type(e).__name__})"
        try:
            cats, _ = xtream_api(base, user, pw, cat_action)
            names = {str(c.get("category_id")): c.get("category_name", "") for c in (cats or []) if isinstance(c, dict)}
        except Exception:
            names = {}
        info["categories"][label] = category_counts(names, (str(i.get("category_id")) for i in items if isinstance(i, dict)))
    active = str(u.get("status", "")).lower() == "active" and (days == "" or days >= 0)
    info["summary"] = [
        ("🌐", "Host", urllib.parse.urlparse(base).hostname or base),
        ("🔌", "Port", s.get("port") or urllib.parse.urlparse(base).port or 80),
        ("⏲️", "Timezone", s.get("timezone", "")),
        ("📡", "Live Channels", info["counts"]["Live"]),
        ("🎬", "VOD", info["counts"]["VOD"]),
        ("📺", "Series", info["counts"]["Series"]),
        ("🤝", "Status", ("✅ " if active else "❌ ") + (u.get("status") or "Unknown") + ("" if days == "" or days >= 0 else " (expired)")),
        ("👶🏻", "Created", _short(u.get("created_at"))),
        ("👴🏻", "Expiry", _short(exp) + (f" ({days} days left)" if days != "" and days >= 0 else "")),
        ("👨‍👩‍👧‍👦", "Max Connections", u.get("max_connections", "")),
        ("👨", "Active Connections", u.get("active_cons", "")),
    ]
    if str(u.get("is_trial")) == "1":
        info["summary"].insert(7, ("🧪", "Trial", "Yes"))
    return info


def xtream_live_entries(server, user, pw, fmt="m3u8"):
    base, user, pw = xtream_parts(server, user, pw)
    cats = {str(c.get("category_id")): c.get("category_name", "") for c in (xtream_api(base, user, pw, "get_live_categories")[0] or [])}
    out = []
    for s in xtream_api(base, user, pw, "get_live_streams", timeout=60)[0] or []:
        sid = s.get("stream_id")
        out.append({"name": s.get("name", ""), "group": cats.get(str(s.get("category_id")), ""),
                    "logo": s.get("stream_icon", ""), "tvg_id": s.get("epg_channel_id") or "",
                    "url": f"{base}/live/{user}/{pw}/{sid}.{fmt}", "extinf": ""})
    return out


# ------------------------------------------------------------------ stalker portal (MAG / Ministra) ------------
STB_UA = "Mozilla/5.0 (QtEmbedded; U; Linux; C) AppleWebKit/533.3 (KHTML, like Gecko) MAG200 stbapp ver: 2 rev: 250 Safari/533.3"


class Stalker:
    """Minimal Stalker/Ministra client: handshake with the MAC address, then JSON calls with the token."""

    def __init__(self, portal, mac, timeout=20):
        self.mac = mac.strip().upper()
        if not re.fullmatch(r"([0-9A-F]{2}:){5}[0-9A-F]{2}", self.mac):
            raise ValueError("MAC address must look like 00:1A:79:12:34:56")
        p = portal.strip().rstrip("/")
        p = re.sub(r"/c$", "", p)
        self.root = re.sub(r"/(stalker_portal/server/load|server/load|portal)\.php.*$", "", p)
        self.timeout, self.token, self.api = timeout, "", None
        answered = False
        for path in ("/portal.php", "/server/load.php", "/stalker_portal/server/load.php"):
            try:
                js = self._call({"type": "stb", "action": "handshake", "token": "", "prehash": "0"}, self.root + path)
                answered = answered or js is not None
                if isinstance(js, dict) and js.get("token"):
                    self.api, self.token = self.root + path, js["token"]
                    break
            except Exception:
                continue
        if not self.api and answered:
            raise RuntimeError("The portal refused this MAC address (not registered, expired or blocked)")
        if not self.api:
            raise RuntimeError("No Stalker portal answered at that address (tried portal.php and load.php)")
        self.profile = self._call({"type": "stb", "action": "get_profile", "hd": "1", "num_banks": "2",
                                   "stb_type": "MAG250", "sn": "", "ver": "ImageDescription: 0.2.18-r23-250"}) or {}

    def _call(self, params, api=None):
        params = {**params, "JsHttpRequest": "1-xml"}
        url = (api or self.api) + "?" + urllib.parse.urlencode(params)
        headers = {"User-Agent": STB_UA, "X-User-Agent": "Model: MAG250; Link: WiFi",
                   "Referer": self.root + "/c/", "Accept": "*/*",
                   "Cookie": f"mac={urllib.parse.quote(self.mac)}; stb_lang=en; timezone=UTC"}
        if self.token:
            headers["Authorization"] = "Bearer " + self.token
        for attempt in range(4):                  # portals rate-limit bursts: wait and retry on HTTP 429
            req = urllib.request.Request(url, headers=headers)
            try:
                with urllib.request.urlopen(req, timeout=self.timeout, context=NO_VERIFY) as r:
                    data = json.loads(r.read().decode("utf-8", "replace") or "null")
                break
            except urllib.error.HTTPError as e:
                if e.code != 429 or attempt == 3:
                    raise
                wait = e.headers.get("Retry-After", "") if e.headers else ""
                time.sleep(min(10, int(wait)) if wait.isdigit() else 1.5 * (attempt + 1))
        return data.get("js") if isinstance(data, dict) else None

    def genres(self):
        return {str(g.get("id")): g.get("title", "") for g in (self._call({"type": "itv", "action": "get_genres"}) or [])}

    def channels(self):
        genres = self.genres()
        js = self._call({"type": "itv", "action": "get_all_channels"}) or {}
        data = js.get("data", []) if isinstance(js, dict) else js
        return [{"name": c.get("name", ""), "group": genres.get(str(c.get("tv_genre_id")), ""), "logo": c.get("logo", ""),
                 "tvg_id": c.get("xmltv_id") or "", "url": c.get("cmd", ""), "cmd": c.get("cmd", ""), "extinf": ""}
                for c in data or []]

    def link(self, entry):
        js = self._call({"type": "itv", "action": "create_link", "cmd": entry["cmd"], "series": "", "forced_storage": "0",
                         "disable_ad": "0", "download": "0"}) or {}
        cmd = (js.get("cmd") if isinstance(js, dict) else "") or entry["cmd"]
        url = re.sub(r"^\S*ffmpeg\s+|^auto\s+", "", cmd.strip())
        if not url.startswith("http"):
            raise RuntimeError("no http link")
        return url


def category_counts(names, ids):
    """[[name, items], ...] in the server's own order; categories with no items keep a count of 0."""
    n = {k: 0 for k in names}
    for i in ids:
        n[i] = n.get(i, 0) + 1
    return [[names.get(k) or f"Category {k}", c] for k, c in n.items() if names.get(k) or c]


def _days_left(text):
    """Days until an expiry date written as 2027-04-08 / 'April 8, 2027, 3:33 am' / a timestamp. None if unknown."""
    t = str(text or "").strip()
    if not t or t.startswith("0000"):
        return None
    if t.isdigit() and len(t) >= 9:
        d = datetime.fromtimestamp(int(t), timezone.utc).replace(tzinfo=None)
    else:
        t = re.sub(r"\s+", " ", t.replace(",", "")).strip()
        d = None
        for f in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d", "%B %d %Y %I:%M %p", "%B %d %Y", "%d.%m.%Y"):
            try:
                d = datetime.strptime(t if "%p" not in f else t.upper().replace("AM", "AM"), f)
                break
            except ValueError:
                continue
        if d is None:
            return None
    return (d - datetime.now()).days


CAT_CACHE = {}                                   # (portal, MAC, kind) -> {category title: items}
COUNT_SLOTS = threading.BoundedSemaphore(4)      # at most 4 counting requests at once, for all accounts together


def stalker_category_counts(portal, mac, kind, only=None):
    """{name: items} for the movie ('VOD') or series categories of one Stalker account - all of them, or just
    the names in `only`. One request per category, so it runs only when asked for; results are cached."""
    known = CAT_CACHE.setdefault((portal, mac.upper(), kind), {})
    want = set(only) if only else None
    t = {"VOD": "vod", "Series": "series"}[kind]
    st = Stalker(portal, mac)
    cats = [c for c in (st._call({"type": t, "action": "get_categories"}) or [])
            if isinstance(c, dict) and str(c.get("id")) != "*" and c.get("title")
            and (want is None or c["title"] in want) and c["title"] not in known]

    def count(c):
        with COUNT_SLOTS:
            try:
                js = st._call({"type": t, "action": "get_ordered_list", "category": c.get("id"), "p": "1"}) or {}
                n = js.get("total_items") if isinstance(js, dict) else None
                if str(n).isdigit():
                    known[c["title"]] = int(n)
            except Exception:
                pass
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(count, cats))
    return {k: v for k, v in known.items() if want is None or k in want}


def stalker_info(portal, mac):
    try:
        st = Stalker(portal, mac)
    except Exception as e:
        return {"error": str(e)}
    p = st.profile if isinstance(st.profile, dict) else {}
    try:
        main = st._call({"type": "account_info", "action": "get_main_info"}) or {}
    except Exception:
        main = {}
    blocked = str(p.get("blocked", "0")) == "1" or str(p.get("status", "")) in ("1",)
    info = {
        "account": {
            "MAC": st.mac, "Status": "blocked / not active" if blocked else "active",
            "Expires": (main.get("phone") or main.get("end_date") or p.get("expire_billing_date") or "") if isinstance(main, dict) else "",
            "Tariff": p.get("tariff_plan_id") or p.get("tariff_plan") or "", "Login": p.get("login", ""),
            "Account balance": (main.get("account_balance") if isinstance(main, dict) else "") or "",
            "Max connections": p.get("max_connections") or "",
            "Last seen": p.get("last_active") or "", "Time zone": p.get("default_timezone") or "",
        },
        "server": {"Portal": st.root, "API": st.api.replace(st.root, "") , "Locale": p.get("locale", ""),
                   "Storages": ", ".join((p.get("storages") or {}).keys()) if isinstance(p.get("storages"), dict) else ""},
        "counts": {},
    }
    info["categories"] = {}
    try:
        js = st._call({"type": "itv", "action": "get_all_channels"}) or {}
        data = js.get("data", []) if isinstance(js, dict) else js
        info["counts"]["Live"] = f"{len(data or []):,}"
        try:
            genres = st.genres()
        except Exception:
            genres = {}
        genres.pop("*", None)
        info["categories"]["Live"] = category_counts(genres, (str(c.get("tv_genre_id")) for c in data or []))
    except Exception as e:
        info["counts"]["Live"] = f"error ({type(e).__name__})"
    for label, t in (("VOD", "vod"), ("Series", "series")):
        try:
            cats = st._call({"type": t, "action": "get_categories"}) or []
            info["categories"][label] = [[c.get("title", ""), None] for c in cats
                                         if isinstance(c, dict) and str(c.get("id")) != "*" and c.get("title")]
        except Exception:
            pass
    for label, t in (("VOD", "vod"), ("Series", "series")):
        try:
            js = st._call({"type": t, "action": "get_ordered_list", "p": "1"}) or {}
            total = js.get("total_items") if isinstance(js, dict) else None
            info["counts"][label] = f"{int(total):,}" if total not in (None, "") else "n/a"
        except Exception as e:
            info["counts"][label] = f"error ({type(e).__name__})"
    pu = urllib.parse.urlparse(st.root)
    # profile "status" means different things on different portals, so judge by what the account can actually get
    exp = info["account"]["Expires"]
    days = _days_left(exp)
    live = int(str(info["counts"]["Live"]).replace(",", "")) if str(info["counts"]["Live"]).replace(",", "").isdigit() else 0
    if str(p.get("blocked", "0")) == "1":
        verdict = "❌ Blocked"
    elif days is not None and days < 0:
        verdict = "❌ Expired"
    elif not live:
        verdict = "❌ Not active (no channels)"
    else:
        verdict = "✅ Active"
    info["days_left"] = days
    if days is not None and days >= 0:
        exp = f"{exp} ({days} days left)"
    info["summary"] = [
        ("🌐", "Portal", pu.hostname or st.root), ("🔌", "Port", pu.port or (443 if pu.scheme == "https" else 80)),
        ("⏲️", "Timezone", p.get("default_timezone") or ""),
        ("📡", "Live Channels", info["counts"]["Live"]), ("🎬", "VOD", info["counts"]["VOD"]),
        ("📺", "Series", info["counts"]["Series"]),
        ("🤝", "Status", verdict),
        ("👴🏻", "Expiry", exp if days is not None else (exp or "Unknown")),
        ("💳", "Tariff", info["account"]["Tariff"]),
        ("👨‍👩‍👧‍👦", "Max Connections", info["account"]["Max connections"]),
    ]
    return info


# ------------------------------------------------------------------ jobs ----------------------------------------
JOBS = {}
VOD = re.compile(r"/(movie|series)/|\.(mkv|mp4|avi)(\?|$)", re.I)


class Job:
    def __init__(self, entries, header=None, secret=None, resolve=None, title="", source="", meta=None):
        self.id = uuid.uuid4().hex[:10]
        self.entries, self.header = entries, header or {}
        self.secrets = [x for x in (secret if isinstance(secret, (list, tuple)) else [secret]) if x]
        self.resolve = resolve                   # Stalker: turns a channel's cmd into a playable link first
        self.results = [None] * len(entries)
        self.done, self.running, self.cancel = 0, False, False
        self.order = []                          # indexes in the order they finished
        self.started = self.finished = None
        self.title, self.source, self.meta, self.history = title, source, meta or {}, None

    def start(self, workers, timeout):
        self.running, self.started = True, time.time()

        def one(i):
            if self.cancel:
                return
            e = self.entries[i]
            if self.resolve and not e.get("resolved"):
                try:
                    e["url"], e["resolved"] = self.resolve(e), True
                except Exception as ex:
                    self.results[i] = {"url": e["url"], "status": "dead", "reason": f"portal gave no link ({ex})",
                                       "code": "", "ms": "", "type": "", "resolution": "", "bitrate": "", "codecs": "",
                                       "fps": "", "variants": "", "server": "", "final_url": "", "segment": ""}
                    self.order.append(i)
                    self.done += 1
                    return
            res = probe(e["url"], timeout)
            self.results[i] = res
            self.order.append(i)
            self.done += 1

        def run():
            with ThreadPoolExecutor(max(1, min(workers, 64))) as pool:
                list(pool.map(one, range(len(self.entries))))
            self.running, self.finished = False, time.time()
            ok = sum(1 for r in self.results if r and r.get("status") == "ok")
            done = sum(1 for r in self.results if r)
            self.history = history_save("streams", self.title or f"{len(self.entries)} streams", {
                "source": self.source, "header": self.header, "meta": self.meta, "secrets": self.secrets,
                "entries": self.entries, "results": self.results, "order": self.order,
                "seconds": round(self.finished - self.started, 1)}, ok, done - ok)

        threading.Thread(target=run, daemon=True).start()

    def hide(self, text):
        for sec in self.secrets:
            if text:
                text = text.replace(sec, "***").replace(urllib.parse.quote(sec), "***")
        return text

    def rows(self, since=0):
        out = []
        for i in self.order[since:]:
            e, r = self.entries[i], self.results[i] or {}
            out.append({"i": i, "name": e["name"], "group": e["group"], "logo": e["logo"], "tvg_id": e["tvg_id"],
                        "url": self.hide(e["url"]), **{k: (self.hide(str(v)) if k in ("url", "final_url") else v)
                                                       for k, v in r.items() if k != "url"}})
        return out


# ------------------------------------------------------------------ automatic detection + many links -------------
MAC_RE = re.compile(r"\b([0-9A-Fa-f]{2}(?::[0-9A-Fa-f]{2}){5})\b")
XT_PATH = re.compile(r"^/(?:live/)?([^/]+)/([^/]+)/\d+(?:\.\w+)?$")


def detect(line):
    """Work out what a pasted line is. Returns dict(kind, url, user, pass, mac)."""
    line = line.strip()
    mac = MAC_RE.search(line)
    url = re.search(r"https?://\S+", line)
    url = url.group(0) if url else line
    q = urllib.parse.urlparse(url)
    p = urllib.parse.parse_qs(q.query)
    if p.get("username") and p.get("password"):
        return {"kind": "xtream", "url": url, "user": p["username"][0], "pass": p["password"][0]}
    if mac or re.search(r"/c/?$|portal\.php|stalker_portal|server/load\.php", q.path):
        return {"kind": "stalker", "url": url, "mac": mac.group(1) if mac else ""}
    m = XT_PATH.match(q.path)                     # a single Xtream channel link: /live/user/pass/123.ts
    if m and q.netloc:
        return {"kind": "xtream", "url": f"{q.scheme}://{q.netloc}", "user": m.group(1), "pass": m.group(2)}
    return {"kind": "m3u", "url": url}


def expand_lines(text):
    """One entry per thing to check. MAC addresses on their own lines belong to the portal URL above them,
    so  'http://host/c/' + three MAC lines  becomes three portal checks. Several MACs on one line work too."""
    out, portal, waiting = [], None, False
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        url = re.search(r"https?://\S+", line)
        macs = MAC_RE.findall(line)
        if url:
            if waiting:                       # previous portal had no MAC lines after it - check it as it is
                out.append(portal)
            if macs or detect(line)["kind"] != "stalker":
                out += [f"{url.group(0)} {m}" for m in macs] if macs else [line]
                portal, waiting = url.group(0) if macs else None, False
            else:
                portal, waiting = url.group(0), True
        elif macs and portal:
            out += [f"{portal} {m}" for m in macs]
            waiting = False
    if waiting:
        out.append(portal)
    return out


def mask(text, *secrets):
    for s in secrets:
        if s:
            text = text.replace(s, "***").replace(urllib.parse.quote(s), "***")
    return text


def check_link(line, sample=10, timeout=10):
    """Everything worth knowing about one link, without testing every channel."""
    d = detect(line)
    out = {"kind": d["kind"], "url": mask(d["url"], d.get("pass")), "line": line.strip()}
    if d.get("mac"):
        out["url"] += "  ·  MAC " + d["mac"].upper()
    t0 = time.time()
    if d["kind"] == "xtream":
        info = xtream_info(d["url"], d["user"], d["pass"])
    elif d["kind"] == "stalker":
        info = {"error": "Add the MAC address on the same line, e.g.  http://host/c/  00:1A:79:12:34:56"} \
            if not d["mac"] else stalker_info(d["url"], d["mac"])
    else:
        info = m3u_overview(d["url"], sample, timeout)
        if info.get("xtream"):                    # an M3U whose channels are Xtream links -> show the account too
            x = info.pop("xtream")
            acc = xtream_info(*x)
            if not acc.get("error"):
                info["summary"] = acc["summary"] + info["summary"]
                info["kind_note"] = "Xtream account"
    out.update(info)
    out["ok"] = not info.get("error")
    out["seconds"] = round(time.time() - t0, 1)
    if out["ok"]:
        status = next((v for _, k, v in info.get("summary", []) if k == "Status"), "")
        out["ok"] = "✅" in str(status)
    return out


def _groups(entries):
    n = {}
    for e in entries:
        n[e["group"] or "(no group)"] = n.get(e["group"] or "(no group)", 0) + 1
    return [[g, c] for g, c in n.items()]


def m3u_overview(url, sample, timeout):
    try:
        header, entries = parse_m3u(load_text(url))
    except urllib.error.HTTPError as e:
        return {"error": f"HTTP {e.code}" + (" - not found" if e.code == 404 else " - refused" if e.code in (401, 403) else "")}
    except urllib.error.URLError as e:
        return {"error": "Server not found" if "getaddrinfo" in str(e.reason) else f"Server not reachable ({str(e.reason)[:60]})"}
    except Exception as e:
        return {"error": f"Cannot load it ({type(e).__name__})"}
    if not entries:
        return {"error": "Not a playlist (no streams inside)"}
    live = [e for e in entries if not VOD.search(e["url"])]
    picks = (live or entries)[:: max(1, len(live or entries) // sample)][:sample]   # spread over the list
    with ThreadPoolExecutor(sample) as pool:
        res = list(pool.map(lambda e: probe(e["url"], timeout), picks))
    ok = sum(r["status"] == "ok" for r in res)
    groups = len({e["group"] for e in entries})
    first = urllib.parse.urlparse(entries[0]["url"])
    m = XT_PATH.match(first.path)
    info = {"summary": [
        ("📡", "Live Channels", f"{len(live):,}"),
        ("🎬", "Movies & Series", f"{len(entries) - len(live):,}"),
        ("🗂️", "Groups", f"{groups:,}"),
        ("🧪", "Sample test", f"{ok} of {len(res)} working"),
        ("🤝", "Status", "✅ Working" if ok else "❌ Not working"),
        ("📅", "EPG", "yes" if header.get("url-tvg") or header.get("x-tvg-url") else "no"),
    ], "sample_ok": ok, "sample": len(res),
        "categories": {"Live": _groups(live), "VOD": _groups([e for e in entries if VOD.search(e["url"])])}}
    if m and first.netloc:
        info["xtream"] = (f"{first.scheme}://{first.netloc}", m.group(1), m.group(2))
    return info


# ------------------------------------------------------------------ build playlists ------------------------------
PLAYLISTS = {}                 # id -> m3u text, served at /playlist/<id>.m3u while the checker runs
SESSIONS = {}                  # (portal, MAC) -> logged-in Stalker client, reused for fresh links
SESSION_LOCK = threading.Lock()


def _attr(v):
    return str(v or "").replace('"', "'").replace("\n", " ").strip()


def _extinf(name, group, logo="", tvg_id=""):
    return (f'#EXTINF:-1 tvg-id="{_attr(tvg_id)}" tvg-name="{_attr(name)}" tvg-logo="{_attr(logo)}" '
            f'group-title="{_attr(group)}",{str(name or "").strip()}')


def _pick(cats, wanted):
    """None = every category; otherwise a set of names to keep."""
    return None if wanted is None else set(wanted)


def xtream_playlist(server, user, pw, kinds, wanted, fmt="ts"):
    base, user, pw = xtream_parts(server, user, pw)
    q = f"username={urllib.parse.quote(user)}&password={urllib.parse.quote(pw)}"
    lines, n = [f'#EXTM3U url-tvg="{base}/xmltv.php?{q}" x-tvg-url="{base}/xmltv.php?{q}"'], 0
    for kind, cat_action, action, path in (("Live", "get_live_categories", "get_live_streams", "live"),
                                           ("VOD", "get_vod_categories", "get_vod_streams", "movie")):
        if kind not in kinds:
            continue
        keep = _pick(None, (wanted or {}).get(kind))
        cats = {str(c.get("category_id")): c.get("category_name", "")
                for c in (xtream_api(base, user, pw, cat_action)[0] or []) if isinstance(c, dict)}
        for it in xtream_api(base, user, pw, action, timeout=120)[0] or []:
            if not isinstance(it, dict):
                continue
            group = cats.get(str(it.get("category_id")), "")
            if keep is not None and group not in keep:
                continue
            sid = it.get("stream_id")
            ext = fmt if kind == "Live" else (it.get("container_extension") or "mp4")
            lines += [_extinf(it.get("name"), group, it.get("stream_icon"), it.get("epg_channel_id") if kind == "Live" else ""),
                      f"{base}/{path}/{user}/{pw}/{sid}.{ext}"]
            n += 1
    return "\n".join(lines) + "\n", n


def stalker_session(portal, mac, fresh=False):
    key = (portal, mac.upper())
    with SESSION_LOCK:
        if fresh or key not in SESSIONS:
            SESSIONS[key] = Stalker(portal, mac)
        return SESSIONS[key]


def stalker_play(portal, mac, cmd):
    """A playable link for one channel right now (tokens expire, so this is asked for at play time)."""
    for fresh in (False, True):
        try:
            return stalker_session(portal, mac, fresh).link({"cmd": cmd})
        except Exception:
            if fresh:
                raise


def stalker_playlist(portal, mac, wanted, mode, host):
    st = stalker_session(portal, mac, fresh=True)
    keep = _pick(None, (wanted or {}).get("Live"))
    lines, n, local = ["#EXTM3U"], 0, 0
    for c in st.channels():
        if keep is not None and c["group"] not in keep:
            continue
        cmd = c["cmd"]
        direct = re.sub(r"^\S*ffmpeg\s+|^auto\s+", "", (cmd or "").strip())
        needs_token = not direct.startswith("http") or urllib.parse.urlparse(direct).hostname in ("localhost", "127.0.0.1", None)
        if mode == "direct" and not needs_token:
            url = direct
        else:
            local += needs_token and mode == "direct"
            url = f"{host}/stalker/play?" + urllib.parse.urlencode({"portal": portal, "mac": mac.upper(), "cmd": cmd})
        lines += [_extinf(c["name"], c["group"], c["logo"], c["tvg_id"]), url]
        n += 1
    return "\n".join(lines) + "\n", n, local


def build_playlist(b, host):
    """POST /api/playlist: {line, kinds:[Live,VOD], categories:{Live:[names]|null, VOD:[...]}, fmt, mode}"""
    d = detect(b.get("line", ""))
    kinds, wanted = set(b.get("kinds") or ["Live"]), b.get("categories") or {}
    note = ""
    if d["kind"] == "xtream":
        text, n = xtream_playlist(d["url"], d["user"], d["pass"], kinds, wanted, b.get("fmt", "ts"))
        name = f"{d['user']}@{urllib.parse.urlparse(d['url']).hostname}"
    elif d["kind"] == "stalker" and d.get("mac"):
        text, n, local = stalker_playlist(d["url"], d["mac"], wanted, b.get("mode", "proxy"), host)
        name = f"{d['mac'].replace(':', '')}@{urllib.parse.urlparse(d['url']).hostname}"
        if local:
            note = f"{local:,} channels have no direct link on this portal, so they go through this PC anyway."
    else:
        return {"error": "Playlists can be built for Xtream accounts and Stalker portals (with a MAC)."}
    pid = uuid.uuid4().hex[:8]
    PLAYLISTS[pid] = text
    safe = re.sub(r"[^\w.@-]+", "_", name)
    return {"id": pid, "count": n, "text": text if len(text) < 3_000_000 else "", "size": len(text),
            "url": f"{host}/playlist/{pid}.m3u", "filename": f"{safe}.m3u", "note": note}


# ------------------------------------------------------------------ history --------------------------------------
HISTORY = Path(__file__).resolve().parent / "history"     # one JSON file per finished check; git-ignored
HISTORY_LOCK = threading.Lock()


def history_save(kind, title, record, ok=0, bad=0):
    """Keep a finished check on disk so it can be reopened later. Returns its id."""
    hid = time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6]
    meta = {"id": hid, "time": time.strftime("%Y-%m-%d %H:%M:%S"), "kind": kind, "title": title[:160],
            "ok": ok, "bad": bad, "total": ok + bad}
    try:
        with HISTORY_LOCK:
            HISTORY.mkdir(exist_ok=True)
            (HISTORY / f"{hid}.json").write_text(json.dumps({**meta, **record}), encoding="utf-8")
            (HISTORY / f"{hid}.meta.json").write_text(json.dumps(meta), encoding="utf-8")
    except OSError as e:
        print("Could not save history:", e)
    return hid


def history_list():
    out = []
    for f in sorted(HISTORY.glob("*.meta.json"), reverse=True) if HISTORY.exists() else []:
        try:
            out.append(json.loads(f.read_text(encoding="utf-8")))
        except Exception:
            continue
    return out


def history_get(hid):
    f = HISTORY / f"{hid}.json"
    if not re.fullmatch(r"[\w-]+", hid) or not f.exists():
        return None
    return json.loads(f.read_text(encoding="utf-8"))


def history_delete(hid=None):
    if not HISTORY.exists():
        return 0
    ids = [f.name[:-10] for f in HISTORY.glob("*.meta.json")] if hid is None else \
        ([hid] if re.fullmatch(r"[\w-]+", hid or "") else [])
    n = 0
    for i in ids:
        for f in (HISTORY / f"{i}.json", HISTORY / f"{i}.meta.json"):
            if f.exists():
                f.unlink()
        n += 1
    return n


def batch_title(lines):
    hosts = []
    for l in lines:
        h = urllib.parse.urlparse(detect(l)["url"]).hostname or l[:40]
        if h not in hosts:
            hosts.append(h)
    return f"{len(lines)} link{'s' if len(lines) != 1 else ''} · " + ", ".join(hosts[:3]) + (f" +{len(hosts) - 3}" if len(hosts) > 3 else "")


BATCHES = {}


class Batch:
    def __init__(self, lines, text=""):
        self.id = uuid.uuid4().hex[:10]
        self.lines, self.results, self.text = lines, [None] * len(lines), text
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        def one(i):
            try:
                self.results[i] = check_link(self.lines[i])
            except Exception as e:
                self.results[i] = {"kind": "?", "url": self.lines[i][:80], "ok": False, "error": f"{type(e).__name__}: {e}"}
        with ThreadPoolExecutor(4) as pool:
            list(pool.map(one, range(len(self.lines))))
        ok = sum(bool(r and r.get("ok")) for r in self.results)
        self.history = history_save("batch", batch_title(self.lines), {
            "text": self.text, "links": [dict(detect(l), line=l.strip()) for l in self.lines], "results": self.results},
            ok, len(self.results) - ok)

# ------------------------------------------------------------------ web server ----------------------------------
class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, body, ctype="application/json", code=200, extra=None):
        data = body if isinstance(body, bytes) else (json.dumps(body) if ctype == "application/json" else body).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype + ("; charset=utf-8" if "text" in ctype or "javascript" in ctype or "json" in ctype else ""))
        self.send_header("Content-Length", str(len(data)))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def _body(self):
        n = int(self.headers.get("Content-Length", 0))
        return json.loads(self.rfile.read(n) or b"{}")

    def do_GET(self):
        path, _, query = self.path.partition("?")
        q = urllib.parse.parse_qs(query)
        if path in STATIC:
            name, ctype = STATIC[path]
            return self._send((WEB / name).read_bytes(), ctype, extra={"Cache-Control": "no-cache"})
        m = re.match(r"^/api/job/(\w+)$", path)
        if m and m.group(1) in JOBS:
            job = JOBS[m.group(1)]
            since = int(q.get("since", ["0"])[0])
            done_rows = job.rows(since)
            return self._send({"total": len(job.entries), "done": job.done, "running": job.running,
                               "seconds": round((job.finished or time.time()) - (job.started or time.time()), 1),
                               "rows": done_rows})
        m = re.match(r"^/playlist/(\w+)\.m3u8?$", path)
        if m:
            text = PLAYLISTS.get(m.group(1))
            if text is None:
                return self._send({"error": "This playlist was built in an earlier session - build it again."}, code=404)
            return self._send(text, "audio/x-mpegurl")
        if path == "/stalker/play":
            try:
                url = stalker_play(q["portal"][0], q["mac"][0], q["cmd"][0])
            except Exception as e:
                return self._send({"error": f"Portal gave no link: {e}"}, code=502)
            self.send_response(302)
            self.send_header("Location", url)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if path == "/api/history":
            return self._send({"items": history_list()})
        m = re.match(r"^/api/batch/(\w+)$", path)
        if m and m.group(1) in BATCHES:
            res = BATCHES[m.group(1)].results
            return self._send({"done": sum(r is not None for r in res), "total": len(res), "results": res,
                               "history": getattr(BATCHES[m.group(1)], "history", None)})
        m = re.match(r"^/api/export/(\w+)$", path)
        if m and m.group(1) in JOBS:
            return self._export(JOBS[m.group(1)], q.get("fmt", ["m3u"])[0], q.get("which", ["ok"])[0])
        self._send({"error": "not found"}, code=404)

    def _export(self, job, fmt, which):
        keep = {"ok": {"ok"}, "playable": {"ok", "blocked"}, "all": None}.get(which, {"ok"})
        idx = [i for i, r in enumerate(job.results) if r and (keep is None or r["status"] in keep)]
        if fmt == "csv":
            buf = io.StringIO()
            cols = ["name", "group", "status", "reason", "ms", "code", "type", "resolution", "bitrate", "codecs", "fps",
                    "variants", "server", "url"]
            w = csv.writer(buf)
            w.writerow(cols)
            for i in idx:
                e, r = job.entries[i], job.results[i]
                w.writerow([e["name"], e["group"]] + [r.get(c, "") for c in cols[2:-1]] + [e["url"]])
            return self._send(buf.getvalue(), "text/csv", extra={"Content-Disposition": 'attachment; filename="check-results.csv"'})
        head = "#EXTM3U" + "".join(f' {k}="{v}"' for k, v in job.header.items())
        lines = [head, f"# Checked {time.strftime('%Y-%m-%d %H:%M')} with iptv-checker.py · {len(idx)} streams ({which})"]
        for i in idx:
            e = job.entries[i]
            lines += [e["extinf"] or f'#EXTINF:-1 tvg-id="{e["tvg_id"]}" tvg-logo="{e["logo"]}" group-title="{e["group"]}",{e["name"]}', e["url"]]
        return self._send("\n".join(lines) + "\n", "audio/x-mpegurl",
                          extra={"Content-Disposition": f'attachment; filename="checked-{which}.m3u"'})

    def do_POST(self):
        try:
            b = self._body()
            if self.path == "/api/m3u":
                src = b.get("source", "").strip()
                text = load_text(src)
                header, entries = parse_m3u(text)
                if not entries:
                    return self._send({"error": "No streams found in that playlist."})
                skipped = cut = 0
                if b.get("live_only"):
                    live = [e for e in entries if not VOD.search(e["url"])]
                    skipped, entries = len(entries) - len(live), live
                if b.get("limit") and len(entries) > int(b["limit"]):
                    entries, cut = entries[: int(b["limit"])], 1
                if not entries:
                    return self._send({"error": "No live streams found (only movies / series)."})
                pw = urllib.parse.parse_qs(urllib.parse.urlparse(src).query).get("password", [""])[0] if src.startswith("http") else ""
                title = mask(src, pw)[:120] if src.startswith("http") else f"Pasted playlist · {len(entries):,} streams"
                meta = {"skipped": skipped, "cut": cut}
                return self._start(Job(entries, header, secret=pw, title=title, source=src if src.startswith("http") else "",
                                       meta=meta), b, header, skipped=skipped, cut=cut)
            if self.path == "/api/xtream/info":
                d = xtream_info(b.get("server", ""), b.get("user", ""), b.get("pass", ""))
                if not d.get("error"):
                    good = any(k == "Status" and "✅" in str(v) for _, k, v in d.get("summary", []))
                    d["history"] = history_save("xtream", f"Xtream · {b.get('user', '')} @ {urllib.parse.urlparse(b.get('server', '')).hostname or b.get('server', '')}",
                                                {"input": {k: b.get(k, "") for k in ("server", "user", "pass")}, "data": d}, int(good), int(not good))
                return self._send(d)
            if self.path == "/api/stalker/info":
                d = stalker_info(b.get("portal", ""), b.get("mac", ""))
                if not d.get("error"):
                    good = any(k == "Status" and "✅" in str(v) for _, k, v in d.get("summary", []))
                    d["history"] = history_save("stalker", f"Stalker · {b.get('mac', '').upper()} @ {urllib.parse.urlparse(b.get('portal', '')).hostname or b.get('portal', '')}",
                                                {"input": {k: b.get(k, "") for k in ("portal", "mac")}, "data": d}, int(good), int(not good))
                return self._send(d)
            if self.path == "/api/playlist":
                return self._send(build_playlist(b, f"http://{self.headers.get('Host') or '127.0.0.1'}"))
            if self.path == "/api/history/delete":
                return self._send({"deleted": history_delete(None if b.get("all") else b.get("id", ""))})
            if self.path == "/api/history/open":
                rec = history_get(b.get("id", ""))
                if not rec:
                    return self._send({"error": "That check is no longer in the history."})
                if rec["kind"] == "streams":                 # rebuild the job so the table, filters and exports work
                    job = Job(rec["entries"], rec.get("header"), secret=rec.get("secrets"), title=rec["title"])
                    job.results, job.order = rec["results"], rec.get("order") or [i for i, r in enumerate(rec["results"]) if r]
                    job.done = len(job.order)
                    job.finished = time.time()
                    job.started = job.finished - float(rec.get("seconds") or 0)
                    JOBS[job.id] = job
                    groups = len({e["group"] for e in job.entries})
                    return self._send({"kind": "streams", "id": rec["id"], "time": rec["time"], "title": rec["title"],
                                       "source": rec.get("source", ""), "job": job.id, "total": len(job.entries), "groups": groups,
                                       "epg": (rec.get("header") or {}).get("url-tvg", ""), **(rec.get("meta") or {})})
                return self._send(rec)
            if self.path == "/api/detect":
                lines = expand_lines(b.get("text", ""))
                if b.get("text", "").lstrip().startswith("#EXTM3U") or not lines:
                    return self._send({"kind": "text" if b.get("text", "").strip() else "", "links": []})
                return self._send({"kind": "many" if len(lines) > 1 else detect(lines[0])["kind"],
                                   "links": [dict(detect(l), line=l.strip()) for l in lines]})
            if self.path == "/api/categories":
                d = detect(b.get("line", ""))
                if d["kind"] != "stalker" or not d.get("mac"):
                    return self._send({"error": "Only Stalker accounts need this."})
                return self._send({"counts": stalker_category_counts(d["url"], d["mac"], b.get("kind", "VOD"), b.get("only"))})
            if self.path == "/api/batch":
                lines = expand_lines(b.get("text", ""))
                if not lines:
                    return self._send({"error": "No links found."})
                job = Batch(lines[:200], b.get("text", ""))
                BATCHES[job.id] = job
                return self._send({"batch": job.id, "total": len(job.lines)})
            if self.path == "/api/stop":
                job = JOBS.get(b.get("job"))
                if job:
                    job.cancel = True
                return self._send({"ok": True})
        except Exception as e:
            return self._send({"error": f"{type(e).__name__}: {e}"})
        self._send({"error": "not found"}, code=404)

    def _start(self, job, b, header, **extra):
        JOBS[job.id] = job
        job.start(int(b.get("workers", 20)), float(b.get("timeout", 10)))
        groups = {}
        for e in job.entries:
            groups[e["group"]] = groups.get(e["group"], 0) + 1
        return self._send({"job": job.id, "total": len(job.entries), "groups": len(groups),
                           "epg": header.get("url-tvg") or header.get("x-tvg-url") or "", **extra})


WEB = Path(__file__).resolve().parent / "web"
STATIC = {"/": ("index.html", "text/html"), "/app.css": ("app.css", "text/css"), "/app.js": ("app.js", "text/javascript")}


def main():
    ap = argparse.ArgumentParser(description="IPTV Checker - local web UI for M3U and Xtream Codes")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args()
    ThreadingHTTPServer.allow_reuse_address = False      # on Windows reuse would let two copies share the port
    try:
        server = ThreadingHTTPServer(("127.0.0.1", a.port), Handler)
    except OSError:
        sys.exit(f"Port {a.port} is busy - the checker may already be running (open http://127.0.0.1:{a.port}) "
                 f"or start it with --port {a.port + 1}")
    url = f"http://127.0.0.1:{a.port}"
    print(f"IPTV Checker running at {url}  (Ctrl+C to stop)")
    if not a.no_browser:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
