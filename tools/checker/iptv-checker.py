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
    for label, action in (("Live", "get_live_streams"), ("VOD", "get_vod_streams"), ("Series", "get_series")):
        try:
            items, _ = xtream_api(base, user, pw, action, timeout=90)
            info["counts"][label] = f"{len(items):,}" if isinstance(items, list) else "0"
        except Exception as e:
            info["counts"][label] = f"error ({type(e).__name__})"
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
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=self.timeout, context=NO_VERIFY) as r:
            data = json.loads(r.read().decode("utf-8", "replace") or "null")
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
    try:
        js = st._call({"type": "itv", "action": "get_all_channels"}) or {}
        data = js.get("data", []) if isinstance(js, dict) else js
        info["counts"]["Live"] = f"{len(data or []):,}"
    except Exception as e:
        info["counts"]["Live"] = f"error ({type(e).__name__})"
    for label, t in (("VOD", "vod"), ("Series", "series")):
        try:
            js = st._call({"type": t, "action": "get_ordered_list", "p": "1"}) or {}
            total = js.get("total_items") if isinstance(js, dict) else None
            info["counts"][label] = f"{int(total):,}" if total not in (None, "") else "n/a"
        except Exception as e:
            info["counts"][label] = f"error ({type(e).__name__})"
    pu = urllib.parse.urlparse(st.root)
    info["summary"] = [
        ("🌐", "Portal", pu.hostname or st.root), ("🔌", "Port", pu.port or (443 if pu.scheme == "https" else 80)),
        ("⏲️", "Timezone", p.get("default_timezone") or ""),
        ("📡", "Live Channels", info["counts"]["Live"]), ("🎬", "VOD", info["counts"]["VOD"]),
        ("📺", "Series", info["counts"]["Series"]),
        ("🤝", "Status", "❌ Blocked" if blocked else "✅ Active"),
        ("👴🏻", "Expiry", info["account"]["Expires"] or "Unknown"),
        ("💳", "Tariff", info["account"]["Tariff"]),
        ("👨‍👩‍👧‍👦", "Max Connections", info["account"]["Max connections"]),
    ]
    return info


# ------------------------------------------------------------------ jobs ----------------------------------------
JOBS = {}
VOD = re.compile(r"/(movie|series)/|\.(mkv|mp4|avi)(\?|$)", re.I)


class Job:
    def __init__(self, entries, header=None, secret=None, resolve=None):
        self.id = uuid.uuid4().hex[:10]
        self.entries, self.header = entries, header or {}
        self.secrets = [x for x in (secret if isinstance(secret, (list, tuple)) else [secret]) if x]
        self.resolve = resolve                   # Stalker: turns a channel's cmd into a playable link first
        self.results = [None] * len(entries)
        self.done, self.running, self.cancel = 0, False, False
        self.order = []                          # indexes in the order they finished
        self.started = self.finished = None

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
    ], "sample_ok": ok, "sample": len(res)}
    if m and first.netloc:
        info["xtream"] = (f"{first.scheme}://{first.netloc}", m.group(1), m.group(2))
    return info


BATCHES = {}


class Batch:
    def __init__(self, lines):
        self.id = uuid.uuid4().hex[:10]
        self.lines, self.results = lines, [None] * len(lines)
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        def one(i):
            try:
                self.results[i] = check_link(self.lines[i])
            except Exception as e:
                self.results[i] = {"kind": "?", "url": self.lines[i][:80], "ok": False, "error": f"{type(e).__name__}: {e}"}
        with ThreadPoolExecutor(4) as pool:
            list(pool.map(one, range(len(self.lines))))

# ------------------------------------------------------------------ web server ----------------------------------
class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, body, ctype="application/json", code=200, extra=None):
        data = body if isinstance(body, bytes) else (json.dumps(body) if ctype == "application/json" else body).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype + ("; charset=utf-8" if "text" in ctype or "json" in ctype else ""))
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
        if path == "/":
            return self._send(PAGE, "text/html")
        m = re.match(r"^/api/job/(\w+)$", path)
        if m and m.group(1) in JOBS:
            job = JOBS[m.group(1)]
            since = int(q.get("since", ["0"])[0])
            done_rows = job.rows(since)
            return self._send({"total": len(job.entries), "done": job.done, "running": job.running,
                               "seconds": round((job.finished or time.time()) - (job.started or time.time()), 1),
                               "rows": done_rows})
        m = re.match(r"^/api/batch/(\w+)$", path)
        if m and m.group(1) in BATCHES:
            res = BATCHES[m.group(1)].results
            return self._send({"done": sum(r is not None for r in res), "total": len(res), "results": res})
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
                return self._start(Job(entries, header, secret=pw), b, header, skipped=skipped, cut=cut)
            if self.path == "/api/xtream/info":
                return self._send(xtream_info(b.get("server", ""), b.get("user", ""), b.get("pass", "")))
            if self.path == "/api/stalker/info":
                return self._send(stalker_info(b.get("portal", ""), b.get("mac", "")))
            if self.path == "/api/detect":
                lines = expand_lines(b.get("text", ""))
                if b.get("text", "").lstrip().startswith("#EXTM3U") or not lines:
                    return self._send({"kind": "text" if b.get("text", "").strip() else "", "links": []})
                return self._send({"kind": "many" if len(lines) > 1 else detect(lines[0])["kind"],
                                   "links": [dict(detect(l), line=l.strip()) for l in lines]})
            if self.path == "/api/batch":
                lines = expand_lines(b.get("text", ""))
                if not lines:
                    return self._send({"error": "No links found."})
                job = Batch(lines[:200])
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


PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>IPTV Checker</title>
<style>
:root{--bg:#f6f7f9;--surface:#fff;--sunk:#f0f2f5;--line:#e3e6ea;--text:#16191f;--muted:#69707d;--faint:#9aa1ad;
--accent:#3b6cf6;--accent-soft:#e8eefe;--ok:#1f9d55;--blocked:#b7791f;--broken:#dd6b20;--dead:#e03e3e;--unknown:#8a91a0;
--shadow:0 1px 2px rgba(16,24,40,.05),0 1px 3px rgba(16,24,40,.06);--r:14px}
@media (prefers-color-scheme:dark){:root{--bg:#0d0f13;--surface:#15181e;--sunk:#0f1216;--line:#252a33;--text:#e8eaee;--muted:#9097a4;
--faint:#5f6672;--accent:#6b93ff;--accent-soft:#1a2340;--shadow:none}}
*{box-sizing:border-box}html,body{margin:0}body{background:var(--bg);color:var(--text);font:14px/1.5 "Segoe UI Variable","Segoe UI",system-ui,-apple-system,sans-serif;-webkit-font-smoothing:antialiased}
button,input,select,textarea{font:inherit;color:inherit}
.top{display:flex;align-items:center;gap:12px;padding:14px 28px;border-bottom:1px solid var(--line);background:var(--surface)}
.mark{width:28px;height:28px;border-radius:8px;background:linear-gradient(135deg,var(--accent),#8b5cf6);display:grid;place-items:center;color:#fff;font-weight:700;font-size:13px}
.top b{font-size:15px}.pill{margin-left:auto;display:flex;align-items:center;gap:6px;font-size:12px;color:var(--muted);background:var(--sunk);border:1px solid var(--line);padding:4px 10px;border-radius:999px}
.pill i{width:7px;height:7px;border-radius:50%;background:var(--ok)}
.wrap{max-width:1180px;margin:0 auto;padding:36px 24px 60px}
.hero h1{font-size:26px;letter-spacing:-.02em;margin:0 0 6px}.hero p{margin:0 0 22px;color:var(--muted)}
.box{background:var(--surface);border:1px solid var(--line);border-radius:var(--r);box-shadow:var(--shadow)}
.input{padding:6px;display:flex;flex-direction:column}
.field{position:relative}
#src{width:100%;min-height:64px;max-height:220px;resize:vertical;border:0;outline:0;background:none;padding:14px 14px 10px;font-size:15px}
#src::placeholder{color:var(--faint)}
.bar{display:flex;align-items:center;gap:8px;padding:6px 8px 6px 12px;border-top:1px solid var(--line);flex-wrap:wrap}
.detect{font-size:12px;color:var(--muted);display:flex;align-items:center;gap:6px}
.tag{font-size:11px;font-weight:600;letter-spacing:.03em;text-transform:uppercase;padding:3px 8px;border-radius:6px;background:var(--sunk);color:var(--muted);border:1px solid var(--line)}
.tag.on{background:var(--accent-soft);color:var(--accent);border-color:transparent}
.grow{flex:1}
.btn{border:0;border-radius:10px;padding:9px 16px;font-weight:600;cursor:pointer;background:var(--accent);color:#fff;display:inline-flex;align-items:center;gap:8px;white-space:nowrap}
.btn:hover{filter:brightness(1.06)}.btn:disabled{opacity:.55;cursor:default}
.btn.sec{background:var(--sunk);color:var(--text);border:1px solid var(--line);font-weight:500}
.btn.link{background:none;color:var(--muted);padding:8px 10px;font-weight:500}.btn.link:hover{color:var(--text)}
.extra{display:none;gap:10px;padding:0 8px 10px;grid-template-columns:repeat(auto-fit,minmax(180px,1fr))}.extra.show{display:grid}
label{display:block;font-size:12px;color:var(--muted);margin:0 0 4px;font-weight:500}
.in{width:100%;background:var(--sunk);border:1px solid var(--line);border-radius:9px;padding:8px 10px;outline:0}
.in:focus{border-color:var(--accent);box-shadow:0 0 0 3px var(--accent-soft)}
.check{display:flex;align-items:center;gap:8px;font-size:13px;color:var(--text);margin-top:22px}
.hints{display:flex;gap:18px;margin:14px 2px 0;color:var(--faint);font-size:12px;flex-wrap:wrap}.hints span b{color:var(--muted);font-weight:500}
.drop{border:1.5px dashed var(--accent)!important}
.status{display:none;align-items:center;gap:10px;margin:18px 2px 0;color:var(--muted)}.status.show{display:flex}
.status.err{color:var(--dead)}.spin{width:16px;height:16px;border-radius:50%;border:2px solid var(--line);border-top-color:var(--accent);animation:s .8s linear infinite}
.status.err .spin{display:none}@keyframes s{to{transform:rotate(360deg)}}
section{margin-top:28px}.sh{display:flex;align-items:center;gap:10px;margin:0 2px 12px}.sh h2{font-size:15px;margin:0}.sh .grow+*{margin-left:auto}
.sum{display:grid;grid-template-columns:repeat(auto-fill,minmax(200px,1fr));gap:0;background:var(--surface);box-shadow:var(--shadow);border-radius:var(--r);overflow:hidden;border:1px solid var(--line)}
.sum div{background:var(--surface);outline:1px solid var(--line);padding:14px 16px}.sum span{display:block;font-size:12px;color:var(--muted)}.sum b{font-size:16px;font-weight:600;word-break:break-word}
.sum .em{font-size:15px;margin-right:6px}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:10px}
.kpi{background:var(--surface);border:1px solid var(--line);border-radius:12px;padding:12px 14px;cursor:pointer;text-align:left;box-shadow:var(--shadow);transition:.15s}
.kpi .l{font-size:12px;color:var(--muted);display:flex;align-items:center;gap:6px}.kpi .v{font-size:24px;font-weight:650;letter-spacing:-.02em;font-variant-numeric:tabular-nums}
.kpi.off{opacity:.45}.kpi:hover{border-color:var(--faint)}.kpi.info{cursor:default}
.d{width:8px;height:8px;border-radius:50%;display:inline-block;flex:none}
.ok{background:var(--ok)}.blocked{background:var(--blocked)}.broken{background:var(--broken)}.dead{background:var(--dead)}.unknown{background:var(--unknown)}
.prog{height:6px;border-radius:3px;background:var(--sunk);overflow:hidden;display:flex;margin:14px 0 4px}.prog i{display:block;height:100%;transition:width .4s}
.pmeta{display:flex;gap:12px;font-size:12px;color:var(--muted);font-variant-numeric:tabular-nums}
.tools{display:flex;gap:8px;padding:10px;border-bottom:1px solid var(--line);flex-wrap:wrap}
.tools .in{width:auto}.tools .q{flex:1;min-width:200px}
.menu{position:relative}.menu ul{display:none;position:absolute;right:0;top:calc(100% + 6px);list-style:none;margin:0;padding:6px;background:var(--surface);border:1px solid var(--line);border-radius:10px;box-shadow:0 8px 24px rgba(0,0,0,.12);min-width:230px;z-index:5}
.menu.open ul{display:block}.menu li{padding:8px 10px;border-radius:7px;cursor:pointer}.menu li:hover{background:var(--sunk)}.menu li small{display:block;color:var(--muted)}
.tbl{max-height:64vh;overflow:auto}table{width:100%;border-collapse:collapse}
th{position:sticky;top:0;background:var(--surface);font-size:12px;font-weight:500;color:var(--muted);text-align:left;padding:9px 12px;border-bottom:1px solid var(--line);cursor:pointer;white-space:nowrap;user-select:none}
th.s::after{content:" ↓"}th.s.up::after{content:" ↑"}
td{padding:9px 12px;border-bottom:1px solid var(--line);vertical-align:middle}tr:last-child td{border-bottom:0}
tbody tr{cursor:pointer}tbody tr:hover td{background:var(--sunk)}
.ch{display:flex;align-items:center;gap:10px;min-width:220px}.logo{width:32px;height:32px;border-radius:7px;background:var(--sunk);flex:none;object-fit:contain;display:grid;place-items:center;font-size:12px;color:var(--faint);font-weight:600}
.nm{font-weight:550}.sub{font-size:12px;color:var(--muted)}.num{font-variant-numeric:tabular-nums;white-space:nowrap}
.st{display:inline-flex;align-items:center;gap:6px;font-size:12px;font-weight:550;white-space:nowrap}
.q-hd{font-size:11px;font-weight:700;padding:1px 5px;border-radius:4px;background:var(--accent-soft);color:var(--accent);margin-right:6px}
.det td{background:var(--sunk);cursor:default}.det .kv{display:grid;grid-template-columns:repeat(auto-fill,minmax(240px,1fr));gap:8px 24px;font-size:12px}
.det .kv span{color:var(--muted);display:block}.det .kv b{font-weight:500;word-break:break-all}
.empty{padding:40px;text-align:center;color:var(--muted)}
.toast{position:fixed;bottom:22px;left:50%;transform:translateX(-50%) translateY(20px);background:var(--text);color:var(--bg);padding:8px 14px;border-radius:8px;font-size:13px;opacity:0;transition:.2s;pointer-events:none}
.toast.show{opacity:1;transform:translateX(-50%)}
.cards{display:grid;grid-template-columns:repeat(auto-fill,minmax(330px,1fr));gap:12px}
.card{background:var(--surface);border:1px solid var(--line);border-radius:var(--r);padding:14px;box-shadow:var(--shadow);display:flex;flex-direction:column;gap:8px}
.card.good{border-left:3px solid var(--ok)}.card.bad{border-left:3px solid var(--dead)}
.ch2{display:flex;align-items:center;gap:8px}.u{font-size:12px;color:var(--muted);word-break:break-all;font-family:ui-monospace,Consolas,monospace}
.mini{display:grid;grid-template-columns:1fr 1fr;gap:4px 14px;font-size:13px}.mini div{display:flex;justify-content:space-between;gap:8px;border-bottom:1px dashed var(--line);padding:3px 0}
.mini span{color:var(--muted);white-space:nowrap}.mini b{font-weight:550;text-align:right}
.errline{color:var(--dead);font-size:13px}.cact{display:flex;gap:6px;margin-top:auto}.cact .btn{padding:6px 12px;font-size:13px}
[hidden]{display:none!important}
</style></head><body>
<div class="top"><div class="mark">TV</div><b>IPTV Checker</b><div class="pill"><i></i>Runs locally · nothing leaves this PC</div></div>
<div class="wrap">
  <div class="hero"><h1>Check a playlist or IPTV account</h1><p>Paste anything: an M3U link, an Xtream <code>get.php</code> link, a Stalker portal, or the playlist text itself.</p></div>

  <div class="box input" id="box">
    <div class="field"><textarea id="src" rows="2" placeholder="Paste one or more links, one per line: M3U, Xtream get.php, or a Stalker portal with its MAC addresses on the lines below it. Or paste playlist text, or drop a .m3u file." spellcheck="false"></textarea></div>
    <div class="extra" id="x-xt">
      <div><label>Server</label><input class="in" id="xs" placeholder="http://host:port"></div>
      <div><label>Username</label><input class="in" id="xu" autocomplete="off"></div>
      <div><label>Password</label><input class="in" id="xp" type="password" autocomplete="off"></div>
    </div>
    <div class="extra" id="x-st">
      <div><label>MAC address</label><input class="in" id="sm" placeholder="00:1A:79:XX:XX:XX" autocomplete="off"></div>
    </div>
    <div class="extra" id="x-opt">
      <div><label>Parallel checks</label><input class="in" id="w" type="number" value="20" min="1" max="64"></div>
      <div><label>Timeout per stream (seconds)</label><input class="in" id="to" type="number" value="10" min="2" max="60"></div>
      <div><label>Test at most</label><select class="in" id="lim"><option value="0">All streams</option><option value="100">First 100</option><option value="500">First 500</option><option value="2000">First 2,000</option></select></div>
      <label class="check"><input type="checkbox" id="live" checked> Live TV only (skip movies &amp; series)</label>
    </div>
    <div class="bar">
      <div class="detect"><span class="tag" data-k="m3u">M3U</span><span class="tag" data-k="xt">Xtream</span><span class="tag" data-k="st">Stalker</span><span id="dtxt"></span></div>
      <div class="grow"></div>
      <button class="btn link" id="optb">Options</button>
      <label class="btn link" style="margin:0">Open file<input type="file" id="file" accept=".m3u,.m3u8,.txt" hidden></label>
      <button class="btn sec" id="go2" hidden></button>
      <button class="btn" id="go">Check</button>
    </div>
  </div>
  <div class="hints"><span><b>⌘/Ctrl + Enter</b> to run</span><span><b>Many links?</b> Paste one per line and each one is detected and checked</span><span><b>Passwords &amp; MACs</b> are masked in results and exports</span></div>
  <div class="status" id="status"><div class="spin"></div><span id="stxt"></span><button class="btn link" id="stopb" hidden>Stop</button></div>

  <section id="batch" hidden>
    <div class="sh"><h2>Links</h2><span class="sub" id="bmeta"></span><div class="grow"></div><button class="btn sec" id="copyall">Copy all</button></div>
    <div class="cards" id="cards"></div>
  </section>

  <section id="acc" hidden>
    <div class="sh"><h2 id="acct">Account</h2><div class="grow"></div><button class="btn sec" id="copy">Copy summary</button></div>
    <div class="sum" id="sum"></div>
  </section>

  <section id="res" hidden>
    <div class="sh"><h2>Streams</h2><span class="sub" id="rmeta"></span></div>
    <div class="kpis" id="kpis"></div>
    <div class="prog" id="prog"></div>
    <div class="pmeta" id="pmeta"></div>
    <div class="box" style="margin-top:14px">
      <div class="tools">
        <input class="in q" id="q" placeholder="Search channel, group or reason">
        <select class="in" id="grp"><option value="">All groups</option></select>
        <div class="menu" id="exm"><button class="btn sec" id="exb">Export ▾</button><ul>
          <li data-x="m3u&which=ok">Working streams<small>.m3u playlist, ready for your player</small></li>
          <li data-x="m3u&which=playable">Working + blocked<small>.m3u, blocked may still play in apps</small></li>
          <li data-x="csv&which=all">Full report<small>.csv with every detail</small></li></ul></div>
      </div>
      <div class="tbl"><table><thead><tr>
        <th data-k="name">Channel</th><th data-k="status">Status</th><th data-k="h">Quality</th><th data-k="ms">Response</th><th data-k="type">Type</th>
      </tr></thead><tbody id="tb"></tbody></table><div class="empty" id="empty" hidden>No streams match these filters.</div></div>
    </div>
  </section>
</div>
<div class="toast" id="toast"></div>
<script>
const $=s=>document.querySelector(s),$$=s=>[...document.querySelectorAll(s)];
const esc=s=>String(s??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const ST={ok:'Working',blocked:'Blocked',broken:'No video',dead:'Dead',unknown:'Error'};
const TIP={ok:'Video downloaded',blocked:'401/403 · may still play in an app',broken:'Manifest but no video',dead:'404 or host not found',unknown:'Timeout or server error'};
let mode='m3u',job=null,rows=[],shown=new Set(Object.keys(ST)),sortK='i',sortD=1,timer=null,openRow=-1,since=0;
const toast=m=>{const t=$('#toast');t.textContent=m;t.classList.add('show');setTimeout(()=>t.classList.remove('show'),1600);};
const status=(m,err)=>{const s=$('#status');s.classList.toggle('show',!!m);s.classList.toggle('err',!!err);$('#stxt').textContent=m||'';};
async function post(u,b){const r=await fetch(u,{method:'POST',body:JSON.stringify(b)});return r.json();}

/* ---------- smart detection ---------- */
const KIND={m3u:'m3u',xtream:'xt',stalker:'st',text:'m3u',many:'many'};
const KNAME={m3u:'M3U',xtream:'Xtream',stalker:'Stalker'};
let dt=null,links=[];
function detect(){clearTimeout(dt);dt=setTimeout(async()=>{const v=$('#src').value;let d={kind:'',links:[]};
  if(v.trim()){try{d=await post('/api/detect',{text:v});}catch(e){}}
  links=d.links||[];mode=KIND[d.kind]||'m3u';let note='';
  if(d.kind==='many'){const c={};links.forEach(l=>c[l.kind]=(c[l.kind]||0)+1);
    note=`${links.length} links · `+Object.entries(c).map(([k,n])=>`${n} ${KNAME[k]}`).join(', ');}
  else if(d.kind==='xtream'){const l=links[0];$('#xs').value=l.url.replace(/\/(get|player_api)\.php.*$/,'').replace(/\/$/,'');try{$('#xs').value=new URL(l.url).origin;}catch(e){}
    $('#xu').value=l.user;$('#xp').value=l.pass;note='Xtream account detected';}
  else if(d.kind==='stalker'){if(links[0].mac)$('#sm').value=links[0].mac;note=links[0].mac?'Stalker portal + MAC detected':'Stalker portal · add the MAC';}
  else if(d.kind==='m3u')note='M3U playlist link';
  else if(d.kind==='text')note=`pasted playlist · ${(v.match(/^#EXTINF/gm)||[]).length.toLocaleString()} entries`;
  $$('.tag').forEach(t=>t.classList.toggle('on',d.kind==='many'?links.some(l=>KIND[l.kind]===t.dataset.k):!!d.kind&&t.dataset.k===mode));
  $('#dtxt').textContent=note;
  $('#x-xt').classList.toggle('show',mode==='xt');$('#x-st').classList.toggle('show',mode==='st');
  $('#go').textContent={m3u:'Check streams',xt:'Get account info',st:'Check portal',many:`Check ${links.length} links`}[mode];
  $('#go2').hidden=mode!=='xt';$('#go2').textContent='Test live streams';},200);}
let btimer=null;
async function runBatch(){$('#batch').hidden=false;$('#cards').innerHTML='';status('Checking links…');
  const d=await post('/api/batch',{text:$('#src').value});if(d.error){status(d.error,true);return;}
  const poll=async()=>{const r=await(await fetch('/api/batch/'+d.batch)).json();drawCards(r);
    if(r.done<r.total){status(`Checking links · ${r.done} of ${r.total} done`);btimer=setTimeout(poll,1200);}else status('');};
  poll();}
function cardText(r){return [`${KNAME[r.kind]||''} · ${r.url}`,...(r.error?['❌ '+r.error]:(r.summary||[]).filter(x=>x[2]!==''&&x[2]!=null).map(([i,k,v])=>`${i} ${k}: ${v}`))].join('\n');}
function drawCards(r){const res=r.results;const ok=res.filter(x=>x&&x.ok).length,bad=res.filter(x=>x&&!x.ok).length;
  $('#bmeta').textContent=`${ok} working · ${bad} not working`+(r.done<r.total?` · ${r.total-r.done} checking`:'');
  $('#cards').innerHTML=res.map((x,i)=>{const l=links[i]||{};if(!x)return `<div class="card"><div class="ch2"><span class="tag on">${KNAME[l.kind]||'Link'}</span><div class="spin"></div></div><div class="u">${esc((l.line||'').replace(l.pass||'\u0000','***'))}</div></div>`;
    const rows=(x.summary||[]).filter(s=>s[2]!==''&&s[2]!=null);
    return `<div class="card ${x.ok?'good':'bad'}"><div class="ch2"><span class="tag on">${KNAME[x.kind]||'?'}</span>${x.kind_note?`<span class="tag">${esc(x.kind_note)}</span>`:''}<span class="st"><span class="d ${x.ok?'ok':'dead'}"></span>${x.ok?'Working':'Not working'}</span><span class="grow"></span><span class="sub">${x.seconds??''}s</span></div>
      <div class="u">${esc(x.url)}</div>
      ${x.error?`<div class="errline">${esc(x.error)}</div>`:`<div class="mini">${rows.map(([e,k,v])=>`<div><span>${e} ${esc(k)}</span><b>${esc(v)}</b></div>`).join('')}</div>`}
      <div class="cact"><button class="btn sec" data-copy="${i}">Copy</button><button class="btn link" data-open="${i}">Open in detail</button></div></div>`;}).join('');
  $$('[data-copy]').forEach(b=>b.onclick=()=>{navigator.clipboard.writeText(cardText(res[b.dataset.copy]));toast('Copied');});
  $$('[data-open]').forEach(b=>b.onclick=()=>{$('#src').value=res[b.dataset.open].line;$('#batch').hidden=true;detect();window.scrollTo({top:0,behavior:'smooth'});});
  $('#copyall').onclick=()=>{navigator.clipboard.writeText(res.filter(Boolean).map(cardText).join('\n\n'));toast('All results copied');};}
$('#src').addEventListener('input',detect);
$('#optb').onclick=()=>$('#x-opt').classList.toggle('show');
const readFile=f=>{const r=new FileReader();r.onload=()=>{$('#src').value=r.result;detect();toast(`Loaded ${f.name}`);};r.readAsText(f);};
$('#file').onchange=e=>e.target.files[0]&&readFile(e.target.files[0]);
const box=$('#box');['dragover','dragenter'].forEach(ev=>box.addEventListener(ev,e=>{e.preventDefault();box.classList.add('drop');}));
['dragleave','drop'].forEach(ev=>box.addEventListener(ev,()=>box.classList.remove('drop')));
box.addEventListener('drop',e=>{e.preventDefault();const f=e.dataTransfer.files[0];f&&readFile(f);});
document.addEventListener('keydown',e=>{if((e.ctrlKey||e.metaKey)&&e.key==='Enter')$('#go').click();});

/* ---------- actions ---------- */
const opts=()=>({workers:+$('#w').value,timeout:+$('#to').value,limit:+$('#lim').value,live_only:$('#live').checked});
function busy(b){$('#go').disabled=$('#go2').disabled=b;}
$('#go').onclick=async()=>{const v=$('#src').value.trim();if(!v&&mode!=='xt'){status('Paste a link or a playlist first.',true);$('#src').focus();return;}
  busy(true);$('#acc').hidden=true;$('#res').hidden=true;$('#batch').hidden=true;clearTimeout(timer);clearTimeout(btimer);
  try{
    if(mode==='many'){await runBatch();}
    else if(mode==='xt'){status('Contacting the server… counting channels can take up to a minute on big servers');
      showAcc(await post('/api/xtream/info',{server:$('#xs').value,user:$('#xu').value,pass:$('#xp').value}),'Xtream account');}
    else if(mode==='st'){if(!$('#sm').value.trim()){status('Enter the MAC address for this portal.',true);$('#sm').focus();return;}
      status('Logging in to the portal…');showAcc(await post('/api/stalker/info',{portal:(links[0]||{}).url||v,mac:$('#sm').value}),'Stalker portal');}
    else{status('Downloading the playlist…');begin(await post('/api/m3u',{source:v,...opts()}));}
  }catch(e){status('Could not reach the checker. Is the script still running?',true);}finally{busy(false);}};
$('#go2').onclick=async()=>{busy(true);status('Downloading the channel list…');
  const u=`${$('#xs').value.replace(/\/$/,'')}/get.php?username=${encodeURIComponent($('#xu').value)}&password=${encodeURIComponent($('#xp').value)}&type=m3u_plus&output=ts`;
  const o=opts();if(!o.limit){o.limit=500;}
  try{begin(await post('/api/m3u',{source:u,...o,live_only:true}));}finally{busy(false);}};
function showAcc(d,title){if(d.error){status(d.error,true);return;}status('');
  $('#acct').textContent=title;const list=d.summary.filter(r=>r[2]!==''&&r[2]!=null);
  $('#sum').innerHTML=list.map(([i,k,v])=>`<div><span><span class="em">${i}</span>${esc(k)}</span><b>${esc(v)}</b></div>`).join('');
  $('#copy').onclick=()=>{navigator.clipboard.writeText(list.map(([i,k,v])=>`${i} ${k}: ${v}`).join('\n'));toast('Summary copied');};
  $('#acc').hidden=false;$('#acc').scrollIntoView({behavior:'smooth',block:'start'});}
function begin(d){if(d.error){status(d.error,true);return;}
  job=d.job;rows=[];since=0;openRow=-1;$('#res').hidden=false;$('#stopb').hidden=false;
  $('#rmeta').textContent=[`${d.total.toLocaleString()} streams`,`${d.groups} group${d.groups===1?'':'s'}`,d.skipped?`${d.skipped.toLocaleString()} movies/series skipped`:'' ,d.cut?`limited to first ${d.total.toLocaleString()}`:''].filter(Boolean).join(' · ');
  poll();}
$('#stopb').onclick=()=>{job&&post('/api/stop',{job});toast('Stopping…');};
async function poll(){clearTimeout(timer);const d=await(await fetch(`/api/job/${job}?since=${since}`)).json();
  rows.push(...d.rows);since+=d.rows.length;
  const pct=Math.round(100*d.done/Math.max(1,d.total));
  status(d.running?`Checking streams · ${d.done.toLocaleString()} of ${d.total.toLocaleString()} (${pct}%)`:'');
  $('#stopb').hidden=!d.running;
  const c={};rows.forEach(r=>c[r.status]=(c[r.status]||0)+1);
  $('#prog').innerHTML=Object.keys(ST).map(s=>`<i class="${s}" style="width:${100*(c[s]||0)/Math.max(1,d.total)}%"></i>`).join('');
  const okms=rows.filter(r=>r.status==='ok'&&r.ms).map(r=>+r.ms).sort((a,b)=>a-b);
  $('#pmeta').innerHTML=`<span>${d.done.toLocaleString()} / ${d.total.toLocaleString()} checked</span><span>${d.seconds}s</span>`+(okms.length?`<span>median response ${okms[okms.length>>1]} ms</span>`:'')+(d.running?'':'<span>✓ done</span>');
  render(c);if(d.running)timer=setTimeout(poll,1000);}

/* ---------- table ---------- */
const height=r=>parseInt(r.resolution)||0;
function render(c){c=c||rows.reduce((a,r)=>(a[r.status]=(a[r.status]||0)+1,a),{});
  const hd=rows.filter(r=>r.status==='ok'&&height(r)>=720).length;
  $('#kpis').innerHTML=Object.keys(ST).map(s=>`<button class="kpi ${shown.has(s)?'':'off'}" data-s="${s}" title="${TIP[s]}"><div class="l"><span class="d ${s}"></span>${ST[s]}</div><div class="v">${(c[s]||0).toLocaleString()}</div></button>`).join('')
    +`<div class="kpi info"><div class="l">HD working (720p+)</div><div class="v">${hd.toLocaleString()}</div></div>`;
  $$('.kpi[data-s]').forEach(k=>k.onclick=()=>{const s=k.dataset.s;
    if(shown.size===5){shown=new Set([s]);}else if(shown.has(s)&&shown.size===1){shown=new Set(Object.keys(ST));}else{shown.has(s)?shown.delete(s):shown.add(s);}render();});
  const gs=[...new Set(rows.map(r=>r.group).filter(Boolean))].sort(),cur=$('#grp').value;
  if($('#grp').options.length!==gs.length+1)$('#grp').innerHTML='<option value="">All groups</option>'+gs.map(g=>`<option ${g===cur?'selected':''}>${esc(g)}</option>`).join('');
  const q=$('#q').value.toLowerCase(),g=$('#grp').value;
  let list=rows.filter(r=>shown.has(r.status)&&(!g||r.group===g)&&(!q||(r.name+' '+r.group+' '+r.reason).toLowerCase().includes(q)));
  const key=r=>sortK==='h'?height(r):r[sortK];const num=['ms','i','h'].includes(sortK);
  list.sort((a,b)=>{const x=key(a),y=key(b);return(num?((+x||(sortK==='h'?0:1e9))-(+y||(sortK==='h'?0:1e9))):String(x).localeCompare(String(y)))*sortD;});
  $$('th').forEach(th=>{th.classList.toggle('s',th.dataset.k===sortK);th.classList.toggle('up',sortD<0);});
  $('#empty').hidden=list.length>0;
  $('#tb').innerHTML=list.slice(0,2000).map(r=>{const h=height(r);return `<tr data-i="${r.i}">
    <td><div class="ch">${r.logo?`<img class="logo" loading="lazy" src="${esc(r.logo)}" onerror="this.outerHTML='<div class=logo>${esc((r.name||'?')[0])}</div>'">`:`<div class="logo">${esc((r.name||'?')[0])}</div>`}
      <div><div class="nm">${esc(r.name)}</div><div class="sub">${esc(r.group)}</div></div></div></td>
    <td><span class="st"><span class="d ${r.status}"></span>${ST[r.status]}</span><div class="sub">${esc(r.reason)}</div></td>
    <td class="num">${h>=720?'<span class="q-hd">HD</span>':''}${esc((r.resolution||'').split(' / ')[0])}<div class="sub">${esc(r.bitrate)}</div></td>
    <td class="num">${r.ms!==''&&r.ms!=null?esc(r.ms)+' ms':'–'}</td><td>${esc(r.type)||'–'}</td></tr>`+(openRow===r.i?detail(r):'');}).join('');
  $$('#tb tr[data-i]').forEach(tr=>tr.onclick=()=>{openRow=openRow===+tr.dataset.i?-1:+tr.dataset.i;render();});}
function detail(r){const f=[['Stream URL',r.url],['Redirects to',r.final_url],['HTTP code',r.code],['All resolutions',r.resolution],['Variants',r.variants],['Codecs',r.codecs],['Frame rate',r.fps&&r.fps+' fps'],['Server',r.server],['First segment',r.segment],['EPG id',r.tvg_id]].filter(x=>x[1]!==''&&x[1]!=null);
  return `<tr class="det"><td colspan="5"><div class="kv">${f.map(([k,v])=>`<div><span>${k}</span><b>${esc(v)}</b></div>`).join('')}</div>
    <div style="margin-top:10px"><button class="btn sec" onclick="event.stopPropagation();navigator.clipboard.writeText(${esc(JSON.stringify(r.url))});toast('URL copied')">Copy URL</button></div></td></tr>`;}
$('#q').oninput=()=>render();$('#grp').onchange=()=>render();
$$('th[data-k]').forEach(th=>th.onclick=()=>{const k=th.dataset.k;sortD=sortK===k?-sortD:(k==='h'?-1:1);sortK=k;render();});
$('#exb').onclick=e=>{e.stopPropagation();$('#exm').classList.toggle('open');};document.addEventListener('click',()=>$('#exm').classList.remove('open'));
$$('[data-x]').forEach(li=>li.onclick=()=>job&&(location.href=`/api/export/${job}?fmt=${li.dataset.x}`));
detect();
</script></body></html>"""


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
