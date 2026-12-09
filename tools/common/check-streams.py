"""Test every stream in a playlist and optionally drop the dead ones.

Usage:
  python tools/common/check-streams.py PLAYLIST.m3u                 # report only
  python tools/common/check-streams.py PLAYLIST.m3u --fix           # drop dead streams, fastest working backup first
  python tools/common/check-streams.py PLAYLIST.m3u --fix --out clean.m3u
Options: --workers 32  --timeout 10

Each stream is reported as:
  ok      - answered 200 with an HLS (#EXTM3U) / DASH (<MPD) manifest or video data
  dead    - 404/410 or the server no longer exists           -> removed by --fix
  broken  - manifest answers but its variant/segments fail    -> removed by --fix
  blocked - 401/403: the server refuses scripts, players usually still work -> kept, unless --strict
  unknown - timeout, TLS error, 5xx, not a stream            -> removed (hidden until it works again)
Only the stream servers are contacted. Results depend on your network: geo-locked streams may look dead from
outside their region, so a channel tagged [Geo] is kept unless every stream of it fails.
"""
import argparse
import gzip
import zlib
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import m3u  # noqa: E402

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) VLC/3.0"


def _get(url, timeout, size):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Range": f"bytes=0-{size - 1}"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = r.read(size)
            if body[:2] == b"\x1f\x8b":                    # some CDNs gzip playlists even unasked
                try:
                    body = gzip.decompress(body)
                except Exception:
                    body = zlib.decompressobj(31).decompress(body)
            return body, r.headers.get("Content-Type", ""), r.geturl()
    except urllib.error.HTTPError as e:
        if e.code == 416:                                  # segment exists, it just refuses our byte range
            return b"", "", url
        raise


def _first_uri(text, base):
    for line in text.splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            return urllib.parse.urljoin(base, line)
    return None


HEIGHT = {}       # stream url -> best picture height its HLS manifest offers (1080, 720...)


def _hls_plays(text, base, timeout, base_url=None):
    """Follow an HLS manifest down to its first video segment: a manifest that answers but whose
    variant or segments are gone (very common) is reported as broken instead of ok."""
    for _ in range(3):                                   # master -> media playlist (-> nested master)
        if "#EXT-X-STREAM-INF" not in text:
            break
        heights = [int(h) for h in re.findall(r"RESOLUTION=\d+x(\d+)", text)]
        if heights:
            HEIGHT[base_url[0]] = max(HEIGHT.get(base_url[0], 0), max(heights))
        uri = _first_uri(text, base)
        if not uri:
            return "no variant"
        body, _, base = _get(uri, timeout, 65536)
        text = body.decode("utf-8", "ignore")
        if not text.lstrip("﻿ \r\n").startswith("#EXTM3U"):
            return "variant is not a playlist"
    if "#EXTINF" not in text:
        return "no segments"
    seg = _first_uri(text, base)
    if not seg:
        return "no segments"
    _get(seg, timeout, 2048)                             # raises on 403/404/timeout
    return None


def probe(url, timeout, deep=True):
    t0 = time.time()
    try:
        head, ctype, final = _get(url, timeout, 65536)
        text = head.decode("utf-8", "ignore").lstrip("﻿ \r\n")
        is_hls = text.startswith("#EXTM3U")
        if not (is_hls or "<MPD" in text[:600] or "video" in ctype or "mp2t" in ctype or head[:1] == b"G"):
            return "unknown", "not a stream (" + (ctype or "unknown type") + ")"
        if is_hls and deep:
            try:
                problem = _hls_plays(text, final, timeout, [url])
            except urllib.error.HTTPError as e:
                problem = f"segment HTTP {e.code}"
            except Exception as e:
                problem = "segment " + type(e).__name__
            if problem:
                return "broken", problem
        return "ok", f"{(time.time() - t0) * 1000:.0f}ms"
    except urllib.error.HTTPError as e:
        # 404/410 = gone. 401/403/429/5xx often mean "this server refuses scripts or your region", not dead.
        return ("dead" if e.code in (404, 410) else "blocked" if e.code in (401, 403) else "unknown"), f"HTTP {e.code}"
    except urllib.error.URLError as e:
        reason = str(e.reason)
        gone = "getaddrinfo" in reason or "Name or service not known" in reason or "No address" in reason
        return ("dead" if gone else "unknown"), "URLError: " + reason[:80]
    except Exception as e:  # timeouts, TLS hiccups: could be temporary
        return "unknown", type(e).__name__


def renumber(entries):
    """Recompute '(1)', '(2)' backup numbers per channel after removals."""
    base = lambda t: re.sub(r"\s*\(\d+\)(?=\s*(\[Geo\])?\s*$)", "", t)
    counts = defaultdict(int)
    for e in entries:
        counts[(e.group, e.name)] += 1
    idx = defaultdict(int)
    for e in entries:
        k = (e.group, e.name)
        idx[k] += 1
        t = base(e.title)
        geo = " [Geo]" if t.endswith("[Geo]") else ""
        t = t[: -len(geo)].rstrip() if geo else t
        e.title = t + (f" ({idx[k]})" if counts[k] > 1 else "") + geo


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("playlist")
    ap.add_argument("--fix", action="store_true", help="remove dead streams and put each channel's fastest working stream first")
    ap.add_argument("--out", help="write the cleaned playlist here instead of overwriting")
    ap.add_argument("--prefer", help="JSON {\"group|name\": url} of yesterday's picks: kept while they still play "
                                     "and aren't much slower, so channels don't flip between streams")
    ap.add_argument("--best-only", action="store_true", help="with --fix: keep only each channel's best stream (fastest working)")
    ap.add_argument("--strict", action="store_true", help="also remove 'blocked' (403) streams - only streams this script could play are kept")
    ap.add_argument("--hidden-report", help="with --fix: write the names of channels that lost every stream here")
    ap.add_argument("--workers", type=int, default=32)
    ap.add_argument("--timeout", type=float, default=10)
    a = ap.parse_args()

    header, entries = m3u.read(a.playlist)
    urls = list(dict.fromkeys(e.url for e in entries))
    results, done = {}, 0
    with ThreadPoolExecutor(a.workers) as pool:
        futs = {pool.submit(probe, u, a.timeout): u for u in urls}
        for f in as_completed(futs):
            results[futs[f]] = f.result()
            done += 1
            if done % 100 == 0 or done == len(urls):
                print(f"  checked {done}/{len(urls)}", file=sys.stderr)

    by_channel = defaultdict(list)
    for e in entries:
        by_channel[(e.group, e.name)].append(e)
    drop = {"dead", "broken", "unknown", "blocked"} if a.strict else {"dead", "broken", "unknown"}
    keep, dead_channels = [], []
    for (group, name), es in by_channel.items():
        alive = [e for e in es if results[e.url][0] not in drop]
        if not alive and not a.strict and any("[Geo]" in e.title and results[e.url][0] in ("unknown", "blocked") for e in es):
            alive = es                                   # can't judge geo-locked from here: keep
        if not alive:
            dead_channels.append(f"{group} / {name}")
        keep.extend(alive)
    # Channels keep their place in the playlist; inside a channel the best stream goes first:
    # working ones fastest-first, then 'blocked', then anything else.
    first_pos = {}
    for i, e in enumerate(entries):
        first_pos.setdefault((e.group, e.name), i)
    def ms_of(e):
        status, why = results[e.url]
        return int(why[:-2]) if status == "ok" and why.endswith("ms") else 10**9

    prefer = {}
    if a.prefer and os.path.exists(a.prefer):
        import json
        prefer = json.load(open(a.prefer, encoding="utf-8"))
    fastest = defaultdict(lambda: 10**9)
    for e in keep:
        fastest[(e.group, e.name)] = min(fastest[(e.group, e.name)], ms_of(e))

    def best_first(e):
        status, why = results[e.url]
        ms = ms_of(e)
        k = (e.group, e.name)
        if prefer.get(f"{e.group}|{e.name}") == e.url and status == "ok" and ms <= fastest[k] * 1.5 + 500:
            return (first_pos[k], -1, False, 0)          # yesterday's stream still plays fine: keep it
        # HD (720p+) first when it starts reasonably fast; otherwise the fastest stream
        hd = HEIGHT.get(e.url, 0) >= 720 and ms <= 4000
        return (first_pos[(e.group, e.name)], {"ok": 0, "blocked": 1}.get(status, 2), not hd, ms)
    keep.sort(key=best_first)

    tally = defaultdict(int)
    for s, _ in results.values():
        tally[s] += 1
    print(f"\nStreams: {tally['ok']} ok · {tally['dead']} dead · {tally['broken']} broken (manifest ok, no video) · {tally['unknown']} unknown (timeout/TLS/5xx) · {tally['blocked']} blocked (403, kept{'' if not a.strict else ' unless --strict'})")
    print(f"Channels with nothing left after removing {'all non-playing' if a.strict else 'dead/broken/unknown'} streams: {len(dead_channels)}/{len(by_channel)}")
    for c in sorted(dead_channels)[:200]:
        print("  -", c)
    report = os.path.splitext(a.playlist)[0] + ".check.txt"
    os.makedirs(os.path.join(os.path.dirname(__file__), "..", ".cache"), exist_ok=True)
    report = os.path.join(os.path.dirname(__file__), "..", ".cache", os.path.basename(report))
    with open(report, "w", encoding="utf-8") as f:
        for e in entries:
            s, why = results[e.url]
            f.write(f"{s}\t{why}\t{e.group}\t{e.title}\t{e.url}\n")
    print("Full report:", os.path.normpath(report))

    if a.fix:
        if a.best_only:                                  # keep sorted first = fastest ok, else first blocked
            seen = set()
            keep = [e for e in keep if not ((e.group, e.name) in seen or seen.add((e.group, e.name)))]
        renumber(keep)
        if a.hidden_report:
            with open(a.hidden_report, "w", encoding="utf-8", newline="\n") as f:
                f.writelines(c + "\n" for c in sorted(dead_channels))
        comments = [m3u.stamp(keep, f" · checked {time.strftime('%Y-%m-%d')}: {len(entries) - len(keep)} dead streams removed, fastest stream first")]
        m3u.write(a.out or a.playlist, keep, header, comments)
        print(f"Wrote {len(keep)} streams ({len(entries) - len(keep)} removed) ->", a.out or a.playlist)


if __name__ == "__main__":
    main()
