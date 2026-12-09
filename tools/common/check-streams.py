"""Test every stream in a playlist and optionally drop the dead ones.

Usage:
  python tools/common/check-streams.py PLAYLIST.m3u                 # report only
  python tools/common/check-streams.py PLAYLIST.m3u --fix           # drop dead streams, fastest working backup first
  python tools/common/check-streams.py PLAYLIST.m3u --fix --out clean.m3u
Options: --workers 32  --timeout 10

Each stream is reported as:
  ok      - answered 200 with an HLS (#EXTM3U) / DASH (<MPD) manifest or video data
  dead    - 404/410 or the server no longer exists           -> removed by --fix
  unknown - 403, timeout, TLS error (often "refuses scripts")  -> kept, unless --strict
Only the stream servers are contacted. Results depend on your network: geo-locked streams may look dead from
outside their region, so a channel tagged [Geo] is kept unless every stream of it fails.
"""
import argparse
import os
import re
import sys
import time
import urllib.error
import urllib.request
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import m3u  # noqa: E402

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) VLC/3.0"


def probe(url, timeout):
    t0 = time.time()
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Range": "bytes=0-4095"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            head = r.read(4096)
            ctype = r.headers.get("Content-Type", "")
        text = head.decode("utf-8", "ignore").lstrip("﻿ \r\n")
        if text.startswith("#EXTM3U") or "<MPD" in text[:600] or "video" in ctype or "mp2t" in ctype or head[:1] == b"G":
            return "ok", f"{(time.time() - t0) * 1000:.0f}ms"
        return "unknown", "not a stream (" + (ctype or "unknown type") + ")"
    except urllib.error.HTTPError as e:
        # 404/410 = gone. 401/403/429/5xx often mean "this server refuses scripts or your region", not dead.
        return ("dead" if e.code in (404, 410) else "unknown"), f"HTTP {e.code}"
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
    ap.add_argument("--best-only", action="store_true", help="with --fix: keep only each channel's best stream (fastest working)")
    ap.add_argument("--strict", action="store_true", help="also remove 'unknown' streams (403, timeouts)")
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
    drop = {"dead", "unknown"} if a.strict else {"dead"}
    keep, dead_channels = [], []
    for (group, name), es in by_channel.items():
        alive = [e for e in es if results[e.url][0] not in drop]
        if not alive and any("[Geo]" in e.title for e in es):
            alive = es                                   # can't judge geo-locked from here: keep
        if not alive:
            dead_channels.append(f"{group} / {name}")
        keep.extend(alive)
    # Channels keep their place in the playlist; inside a channel the best stream goes first:
    # working ones fastest-first, then 'unknown', then anything else.
    first_pos = {}
    for i, e in enumerate(entries):
        first_pos.setdefault((e.group, e.name), i)
    def best_first(e):
        status, why = results[e.url]
        ms = int(why[:-2]) if status == "ok" and why.endswith("ms") else 10**9
        return (first_pos[(e.group, e.name)], {"ok": 0, "unknown": 1}.get(status, 2), ms)
    keep.sort(key=best_first)

    tally = defaultdict(int)
    for s, _ in results.values():
        tally[s] += 1
    print(f"\nStreams: {tally['ok']} ok · {tally['dead']} dead · {tally['unknown']} unknown (blocked/timeout - kept{'' if not a.strict else ' unless --strict'})")
    print(f"Channels with nothing left after removing {'dead+unknown' if a.strict else 'dead'} streams: {len(dead_channels)}/{len(by_channel)}")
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
        if a.best_only:                                  # keep sorted first = fastest ok, else first unknown
            seen = set()
            keep = [e for e in keep if not ((e.group, e.name) in seen or seen.add((e.group, e.name)))]
        renumber(keep)
        comments = [m3u.stamp(keep, f" · checked {time.strftime('%Y-%m-%d')}: {len(entries) - len(keep)} dead streams removed, fastest stream first")]
        m3u.write(a.out or a.playlist, keep, header, comments)
        print(f"Wrote {len(keep)} streams ({len(entries) - len(keep)} removed) ->", a.out or a.playlist)


if __name__ == "__main__":
    main()
