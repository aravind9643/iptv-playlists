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
    for label, action in (("Live categories", "get_live_categories"), ("Live channels", "get_live_streams"),
                          ("Movie categories", "get_vod_categories"), ("Movies", "get_vod_streams"),
                          ("Series categories", "get_series_categories"), ("Series", "get_series")):
        try:
            items, _ = xtream_api(base, user, pw, action, timeout=60)
            info["counts"][label] = len(items) if isinstance(items, list) else 0
        except Exception as e:
            info["counts"][label] = f"error ({type(e).__name__})"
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
        for path in ("/portal.php", "/server/load.php", "/stalker_portal/server/load.php"):
            try:
                js = self._call({"type": "stb", "action": "handshake", "token": "", "prehash": "0"}, self.root + path)
                if isinstance(js, dict) and js.get("token"):
                    self.api, self.token = self.root + path, js["token"]
                    break
            except Exception:
                continue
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
        info["counts"]["Live channels"] = len(st.channels())
        info["counts"]["Live categories"] = len(st.genres())
    except Exception as e:
        info["counts"]["Live channels"] = f"error ({type(e).__name__})"
    for label, t in (("Movie categories", "vod"), ("Series categories", "series")):
        try:
            info["counts"][label] = len(st._call({"type": t, "action": "get_categories"}) or [])
        except Exception as e:
            info["counts"][label] = f"error ({type(e).__name__})"
    return info


# ------------------------------------------------------------------ jobs ----------------------------------------
JOBS = {}


class Job:
    def __init__(self, entries, header=None, secret=None, resolve=None):
        self.id = uuid.uuid4().hex[:10]
        self.entries, self.header = entries, header or {}
        self.secrets = [x for x in (secret if isinstance(secret, (list, tuple)) else [secret]) if x]
        self.resolve = resolve                   # Stalker: turns a channel's cmd into a playable link first
        self.results = [None] * len(entries)
        self.done, self.running, self.cancel = 0, False, False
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
                    self.done += 1
                    return
            res = probe(e["url"], timeout)
            self.results[i] = res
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
        for i in range(since, len(self.entries)):
            e, r = self.entries[i], self.results[i] or {}
            out.append({"i": i, "name": e["name"], "group": e["group"], "logo": e["logo"], "tvg_id": e["tvg_id"],
                        "url": self.hide(e["url"]), **{k: (self.hide(str(v)) if k in ("url", "final_url") else v)
                                                       for k, v in r.items() if k != "url"}})
        return out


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
            done_rows = [r for r in job.rows(since) if r.get("status")]
            return self._send({"total": len(job.entries), "done": job.done, "running": job.running,
                               "seconds": round((job.finished or time.time()) - (job.started or time.time()), 1),
                               "rows": done_rows})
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
                text = load_text(b.get("source", ""))
                header, entries = parse_m3u(text)
                if not entries:
                    return self._send({"error": "No streams found in that playlist."})
                return self._start(Job(entries, header), b, header)
            if self.path == "/api/xtream/info":
                return self._send(xtream_info(b.get("server", ""), b.get("user", ""), b.get("pass", "")))
            if self.path == "/api/xtream/check":
                _, user, pw = xtream_parts(b.get("server", ""), b.get("user", ""), b.get("pass", ""))
                entries = xtream_live_entries(b.get("server", ""), user, pw, b.get("fmt", "m3u8"))
                if b.get("limit"):
                    entries = entries[: int(b["limit"])]
                if not entries:
                    return self._send({"error": "The account has no live channels."})
                return self._start(Job(entries, secret=pw), b, {})
            if self.path == "/api/stalker/info":
                return self._send(stalker_info(b.get("portal", ""), b.get("mac", "")))
            if self.path == "/api/stalker/check":
                st = Stalker(b.get("portal", ""), b.get("mac", ""))
                entries = st.channels()
                if b.get("limit"):
                    entries = entries[: int(b["limit"])]
                if not entries:
                    return self._send({"error": "The portal returned no live channels."})
                return self._start(Job(entries, secret=[st.mac, st.token], resolve=st.link), b, {})
            if self.path == "/api/stop":
                job = JOBS.get(b.get("job"))
                if job:
                    job.cancel = True
                return self._send({"ok": True})
        except Exception as e:
            return self._send({"error": f"{type(e).__name__}: {e}"})
        self._send({"error": "not found"}, code=404)

    def _start(self, job, b, header):
        JOBS[job.id] = job
        job.start(int(b.get("workers", 20)), float(b.get("timeout", 10)))
        groups = {}
        for e in job.entries:
            groups[e["group"]] = groups.get(e["group"], 0) + 1
        return self._send({"job": job.id, "total": len(job.entries), "groups": len(groups),
                           "epg": header.get("url-tvg") or header.get("x-tvg-url") or ""})


PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>IPTV Checker</title>
<style>
:root{--bg:#0f1117;--card:#181b24;--line:#272b38;--text:#e6e8ef;--muted:#8b90a0;--accent:#4f8cff;
--ok:#2fbf71;--dead:#ef4b4b;--broken:#f08a24;--blocked:#c9a227;--unknown:#7c8296}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:14px/1.45 system-ui,Segoe UI,sans-serif}
header{padding:16px 24px;border-bottom:1px solid var(--line);display:flex;align-items:center;gap:16px}
header h1{font-size:18px;margin:0}header span{color:var(--muted)}
main{padding:20px 24px;max-width:1500px;margin:auto}
.tabs{display:flex;gap:4px;margin-bottom:16px}.tabs button{background:none;border:1px solid var(--line);color:var(--muted);
padding:8px 18px;border-radius:8px;cursor:pointer;font-size:14px}.tabs button.on{background:var(--accent);color:#fff;border-color:var(--accent)}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:16px;margin-bottom:16px}
label{display:block;color:var(--muted);font-size:12px;margin:0 0 4px}
input,textarea,select{width:100%;background:#0c0e14;color:var(--text);border:1px solid var(--line);border-radius:8px;padding:8px 10px;font:inherit}
textarea{height:90px;resize:vertical;font-family:ui-monospace,Consolas,monospace;font-size:12px}
.row{display:grid;gap:12px;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));margin-bottom:12px}
.btn{background:var(--accent);color:#fff;border:0;border-radius:8px;padding:9px 18px;cursor:pointer;font:inherit;font-weight:600}
.btn.ghost{background:none;border:1px solid var(--line);color:var(--text);font-weight:400}.btn:disabled{opacity:.5;cursor:default}
.actions{display:flex;gap:8px;flex-wrap:wrap;align-items:center}
.hint{color:var(--muted);font-size:12px}
.err{color:var(--dead);margin-top:8px}
.bar{height:8px;background:#0c0e14;border-radius:4px;overflow:hidden;margin:10px 0}.bar i{display:block;height:100%;background:var(--accent);width:0;transition:width .3s}
.chips{display:flex;gap:8px;flex-wrap:wrap;margin:8px 0}.chip{border:1px solid var(--line);border-radius:999px;padding:4px 12px;cursor:pointer;user-select:none}
.chip.on{border-color:var(--accent);background:#1d2742}.chip b{margin-left:6px}
.dot{display:inline-block;width:9px;height:9px;border-radius:50%;margin-right:6px;vertical-align:middle}
.ok{background:var(--ok)}.dead{background:var(--dead)}.broken{background:var(--broken)}.blocked{background:var(--blocked)}.unknown{background:var(--unknown)}
.kv{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:4px 24px}.kv div{display:flex;justify-content:space-between;
border-bottom:1px dashed var(--line);padding:4px 0;gap:12px}.kv span{color:var(--muted)}.kv b{font-weight:500;text-align:right;word-break:break-all}
h3{margin:4px 0 10px;font-size:14px;color:var(--muted);font-weight:600;text-transform:uppercase;letter-spacing:.04em}
table{width:100%;border-collapse:collapse;font-size:13px}th,td{text-align:left;padding:7px 8px;border-bottom:1px solid var(--line);vertical-align:top}
th{color:var(--muted);font-weight:500;cursor:pointer;position:sticky;top:0;background:var(--card);white-space:nowrap}
td.n{white-space:nowrap}td img{width:28px;height:28px;object-fit:contain;border-radius:4px;background:#0c0e14}
.wrap{max-height:62vh;overflow:auto}.reason{color:var(--muted);font-size:12px}.url{color:var(--muted);font-size:11px;word-break:break-all}
tr:hover td{background:#1c202b}.copy{cursor:pointer;color:var(--accent)}
</style></head><body>
<header><h1>IPTV Checker</h1><span>Test M3U playlists and Xtream Codes accounts · runs on this PC only</span></header>
<main>
<div class="tabs"><button class="on" data-t="m3u">M3U playlist</button><button data-t="xt">Xtream Codes</button><button data-t="st">Stalker portal</button></div>

<section id="t-m3u" class="card">
  <label>Playlist URL, or paste the playlist text</label>
  <textarea id="src" placeholder="https://example.com/playlist.m3u   — or paste #EXTM3U ... here"></textarea>
  <div class="row" style="margin-top:12px">
    <div><label>…or open a file</label><input type="file" id="file" accept=".m3u,.m3u8,.txt"></div>
    <div><label>Parallel checks</label><input id="w1" type="number" value="20" min="1" max="64"></div>
    <div><label>Timeout per stream (s)</label><input id="to1" type="number" value="10" min="2" max="60"></div>
  </div>
  <div class="actions"><button class="btn" id="go1">Check playlist</button><span class="hint">Each stream is followed down to real video, so "ok" means it actually plays.</span></div>
  <div class="err" id="e1"></div>
</section>

<section id="t-xt" class="card" hidden>
  <div class="row">
    <div style="grid-column:span 2"><label>Server (http://host:port) — or paste a full get.php link</label><input id="xs" placeholder="http://example.com:8080"></div>
    <div><label>Username</label><input id="xu" autocomplete="off"></div>
    <div><label>Password</label><input id="xp" type="password" autocomplete="off"></div>
  </div>
  <div class="actions"><button class="btn" id="xinfo">Check account</button><span class="hint">Your password stays on this PC and is hidden in results and exports.</span></div>
  <div class="err" id="e2"></div>
  <div id="xres" hidden style="margin-top:16px">
    <div class="row" style="grid-template-columns:1fr 1fr">
      <div><h3>Account</h3><div class="kv" id="xacc"></div></div>
      <div><h3>Server</h3><div class="kv" id="xsrv"></div></div>
    </div>
    <h3 style="margin-top:16px">Content</h3><div class="kv" id="xcnt"></div>
    <h3 style="margin-top:16px">Links</h3><div class="kv" id="xlnk"></div>
    <div class="row" style="margin-top:16px">
      <div><label>Test live channels</label><select id="xlim"><option value="50">First 50</option><option value="200">First 200</option><option value="0">All</option></select></div>
      <div><label>Format</label><select id="xfmt"><option value="m3u8">HLS (.m3u8)</option><option value="ts">MPEG-TS (.ts)</option></select></div>
      <div><label>Parallel checks</label><input id="w2" type="number" value="10" min="1" max="32"></div>
      <div><label>Timeout (s)</label><input id="to2" type="number" value="12" min="2" max="60"></div>
    </div>
    <div class="actions"><button class="btn" id="xgo">Test live channels</button><span class="hint">Keep parallel checks below the account's max connections if the server is strict.</span></div>
  </div>
</section>

<section id="t-st" class="card" hidden>
  <div class="row">
    <div style="grid-column:span 2"><label>Portal URL (e.g. http://host:port/c/)</label><input id="sp" placeholder="http://example.com:8080/c/"></div>
    <div><label>MAC address</label><input id="sm" placeholder="00:1A:79:XX:XX:XX" autocomplete="off"></div>
  </div>
  <div class="actions"><button class="btn" id="sinfo">Check portal</button><span class="hint">Logs in like a MAG box with your MAC. The MAC stays on this PC and is hidden in results.</span></div>
  <div class="err" id="e3"></div>
  <div id="sres" hidden style="margin-top:16px">
    <div class="row" style="grid-template-columns:1fr 1fr">
      <div><h3>Account</h3><div class="kv" id="sacc"></div></div>
      <div><h3>Portal</h3><div class="kv" id="ssrv"></div></div>
    </div>
    <h3 style="margin-top:16px">Content</h3><div class="kv" id="scnt"></div>
    <div class="row" style="margin-top:16px">
      <div><label>Test live channels</label><select id="slim"><option value="50">First 50</option><option value="200">First 200</option><option value="0">All</option></select></div>
      <div><label>Parallel checks</label><input id="w3" type="number" value="5" min="1" max="16"></div>
      <div><label>Timeout (s)</label><input id="to3" type="number" value="12" min="2" max="60"></div>
    </div>
    <div class="actions"><button class="btn" id="sgo">Test live channels</button><span class="hint">Each channel needs a fresh link from the portal, so this is slower than M3U. Keep parallel checks low.</span></div>
  </div>
</section>

<section id="res" class="card" hidden>
  <div class="actions" style="justify-content:space-between">
    <div><b id="prog">0 / 0</b> <span class="hint" id="meta"></span></div>
    <div class="actions">
      <button class="btn ghost" id="stop">Stop</button>
      <button class="btn ghost" data-x="m3u&which=ok">Export working .m3u</button>
      <button class="btn ghost" data-x="m3u&which=playable">Export working + blocked .m3u</button>
      <button class="btn ghost" data-x="csv&which=all">Export all as CSV</button>
    </div>
  </div>
  <div class="bar"><i id="barf"></i></div>
  <div class="chips" id="chips"></div>
  <div class="row" style="grid-template-columns:2fr 1fr"><input id="q" placeholder="Filter by name, group, reason…"><select id="grp"><option value="">All groups</option></select></div>
  <div class="wrap"><table><thead><tr>
    <th data-k="status">Status</th><th></th><th data-k="name">Channel</th><th data-k="group">Group</th><th data-k="ms">Time</th>
    <th data-k="resolution">Quality</th><th data-k="type">Type</th><th data-k="code">HTTP</th><th>Details</th>
  </tr></thead><tbody id="tb"></tbody></table></div>
</section>
</main>
<script>
const $=s=>document.querySelector(s), esc=s=>String(s??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const LABEL={ok:'Working',blocked:'Blocked (403)',broken:'No video',dead:'Dead',unknown:'Error / timeout'};
let job=null, rows=[], shown=new Set(Object.keys(LABEL)), sortK='i', sortD=1, timer=null;
document.querySelectorAll('.tabs button').forEach(b=>b.onclick=()=>{document.querySelectorAll('.tabs button').forEach(x=>x.classList.toggle('on',x===b));
  $('#t-m3u').hidden=b.dataset.t!=='m3u'; $('#t-xt').hidden=b.dataset.t!=='xt'; $('#t-st').hidden=b.dataset.t!=='st';});
$('#file').onchange=e=>{const f=e.target.files[0]; if(f){const r=new FileReader(); r.onload=()=>$('#src').value=r.result; r.readAsText(f);}};
async function post(u,b){const r=await fetch(u,{method:'POST',body:JSON.stringify(b)}); return r.json();}
function begin(d,err){ if(d.error){err.textContent=d.error;return;} err.textContent=''; job=d.job; rows=[];
  $('#res').hidden=false; $('#meta').textContent=`${d.groups??''} groups${d.epg?' · EPG: '+d.epg:''}`; poll(); }
$('#go1').onclick=async()=>{const src=$('#src').value.trim(); if(!src){$('#e1').textContent='Paste a URL or playlist first.';return;}
  $('#go1').disabled=true; $('#e1').textContent='Loading playlist…';
  try{begin(await post('/api/m3u',{source:src,workers:+$('#w1').value,timeout:+$('#to1').value}),$('#e1'));}finally{$('#go1').disabled=false;}};
const xcred=()=>({server:$('#xs').value,user:$('#xu').value,pass:$('#xp').value});
$('#xs').onchange=()=>{try{const u=new URL($('#xs').value); const p=u.searchParams; if(p.get('username')){$('#xu').value=p.get('username'); $('#xp').value=p.get('password')||''; $('#xs').value=u.origin;}}catch(e){}};
const kv=(el,o)=>{el.innerHTML=Object.entries(o).filter(([k,v])=>v!==''&&v!=null).map(([k,v])=>`<div><span>${esc(k)}</span><b>${esc(v)}</b></div>`).join('');};
$('#xinfo').onclick=async()=>{$('#xinfo').disabled=true; $('#e2').textContent='Contacting server…'; $('#xres').hidden=true;
  try{const d=await post('/api/xtream/info',xcred()); if(d.error){$('#e2').textContent=d.error;return;} $('#e2').textContent='';
    const st=(d.account.Status||'').toLowerCase(); d.account.Status=(st==='active'?'✅ ':'⚠️ ')+d.account.Status;
    kv($('#xacc'),d.account); kv($('#xsrv'),{...d.server,'Response time':d.response_ms+' ms'}); kv($('#xcnt'),d.counts); kv($('#xlnk'),d.links); $('#xres').hidden=false;
  }finally{$('#xinfo').disabled=false;}};
$('#xgo').onclick=async()=>{$('#xgo').disabled=true; $('#e2').textContent='Loading channel list…';
  try{begin(await post('/api/xtream/check',{...xcred(),limit:+$('#xlim').value,fmt:$('#xfmt').value,workers:+$('#w2').value,timeout:+$('#to2').value}),$('#e2'));}finally{$('#xgo').disabled=false;}};
const scred=()=>({portal:$('#sp').value,mac:$('#sm').value});
$('#sinfo').onclick=async()=>{$('#sinfo').disabled=true; $('#e3').textContent='Logging in to the portal…'; $('#sres').hidden=true;
  try{const d=await post('/api/stalker/info',scred()); if(d.error){$('#e3').textContent=d.error;return;} $('#e3').textContent='';
    kv($('#sacc'),d.account); kv($('#ssrv'),d.server); kv($('#scnt'),d.counts); $('#sres').hidden=false;
  }finally{$('#sinfo').disabled=false;}};
$('#sgo').onclick=async()=>{$('#sgo').disabled=true; $('#e3').textContent='Loading channel list…';
  try{begin(await post('/api/stalker/check',{...scred(),limit:+$('#slim').value,workers:+$('#w3').value,timeout:+$('#to3').value}),$('#e3'));}finally{$('#sgo').disabled=false;}};
$('#stop').onclick=()=>job&&post('/api/stop',{job});
document.querySelectorAll('[data-x]').forEach(b=>b.onclick=()=>job&&(location.href=`/api/export/${job}?fmt=${b.dataset.x}`));
async function poll(){clearTimeout(timer); const d=await (await fetch(`/api/job/${job}?since=0`)).json();
  rows=d.rows; $('#prog').textContent=`${d.done} / ${d.total} checked`+(d.running?'':' · done')+` · ${d.seconds}s`;
  $('#barf').style.width=(100*d.done/Math.max(1,d.total))+'%'; render(); if(d.running) timer=setTimeout(poll,1000);}
function render(){const c={}; rows.forEach(r=>c[r.status]=(c[r.status]||0)+1);
  $('#chips').innerHTML=Object.keys(LABEL).map(s=>`<span class="chip ${shown.has(s)?'on':''}" data-s="${s}"><span class="dot ${s}"></span>${LABEL[s]}<b>${c[s]||0}</b></span>`).join('');
  document.querySelectorAll('.chip').forEach(ch=>ch.onclick=()=>{const s=ch.dataset.s; shown.has(s)?shown.delete(s):shown.add(s); render();});
  const gs=[...new Set(rows.map(r=>r.group))].sort(), cur=$('#grp').value;
  if($('#grp').options.length!==gs.length+1) $('#grp').innerHTML='<option value="">All groups</option>'+gs.map(g=>`<option ${g===cur?'selected':''}>${esc(g)}</option>`).join('');
  const q=$('#q').value.toLowerCase(), g=$('#grp').value;
  let list=rows.filter(r=>shown.has(r.status)&&(!g||r.group===g)&&(!q||(r.name+' '+r.group+' '+r.reason).toLowerCase().includes(q)));
  const num=k=>['ms','code','i'].includes(k); list.sort((a,b)=>{const x=a[sortK],y=b[sortK]; return (num(sortK)?((+x||1e9)-(+y||1e9)):String(x).localeCompare(String(y)))*sortD;});
  $('#tb').innerHTML=list.slice(0,3000).map(r=>`<tr><td class="n"><span class="dot ${r.status}"></span>${LABEL[r.status]}</td>
    <td>${r.logo?`<img loading="lazy" src="${esc(r.logo)}" onerror="this.remove()">`:''}</td>
    <td><b>${esc(r.name)}</b><div class="url copy" title="Click to copy" data-u="${esc(r.url)}">${esc(r.url)}</div></td>
    <td>${esc(r.group)}</td><td class="n">${r.ms!==''?esc(r.ms)+' ms':''}</td>
    <td>${esc(r.resolution)}${r.bitrate?'<div class="reason">'+esc(r.bitrate)+(r.fps?' · '+esc(r.fps)+' fps':'')+'</div>':''}</td>
    <td>${esc(r.type)}${r.variants?'<div class="reason">'+r.variants+' variants</div>':''}</td><td>${esc(r.code)}</td>
    <td><div class="reason">${esc(r.reason)}</div>${r.codecs?'<div class="reason">'+esc(r.codecs)+'</div>':''}${r.server?'<div class="reason">server: '+esc(r.server)+'</div>':''}${r.final_url?'<div class="url">→ '+esc(r.final_url)+'</div>':''}</td></tr>`).join('');
  document.querySelectorAll('.copy').forEach(el=>el.onclick=()=>navigator.clipboard.writeText(el.dataset.u));}
$('#q').oninput=render; $('#grp').onchange=render;
document.querySelectorAll('th[data-k]').forEach(th=>th.onclick=()=>{const k=th.dataset.k; sortD=sortK===k?-sortD:1; sortK=k; render();});
</script></body></html>"""


def main():
    ap = argparse.ArgumentParser(description="IPTV Checker - local web UI for M3U and Xtream Codes")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args()
    server = ThreadingHTTPServer(("127.0.0.1", a.port), Handler)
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
