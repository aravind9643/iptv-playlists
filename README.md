# IPTV Playlists

A personal collection of M3U playlists and the tools that build them, organized by source.

```
favorites.txt            channels you actually watch -> my-favorites.m3u
playlists/<source>/      ready-to-use .m3u files
tools/common/            tools that work on any playlist (stream checker, favourites, helpers)
tools/<source>/          tools specific to one source
```

Every playlist starts with a `# Built <date> · N channels · N streams` line and, where available:

- **Two TV guides** in `url-tvg` (iptv-epg.org + epgshare01) plus `tvg-id` tags, so TiviMate / Kodi show what's on now
- **Channel logos**, best source first: [tv-logo/tv-logos](https://github.com/tv-logo/tv-logos) (transparent PNGs), the TV guides' own channel icons, [iptv-org](https://github.com/iptv-org/database); local channels none of those know get a square icon cut from the middle of the site's poster (stored in [`logos/bhoomtv/`](logos/bhoomtv/), needs `pip install pillow`). Force a logo with `logos.urls` in `rules.json`
- **Each channel once** — of a channel's streams only the best one is kept: HD (720p+) when it starts within 4 s, otherwise the fastest working one
- **Fixed channel numbers** (`tvg-chno`): every channel keeps its number for good (Telugu 1001+, then 1000 per language), stored in `tools/bhoomtv/channel-numbers.json`
- **`hide.txt`**: channels you never want to see — one name per line, removed from every playlist
- **Channel numbers** (`tvg-chno`) in `my-favorites.m3u`, in the order of `favorites.txt`

The playlists are **refreshed automatically every day** — and whenever a new raw download, `favorites.txt` or `rules.json` is pushed — by a GitHub Action (dead streams removed, stats updated);
every push is checked by CI (unit tests + playlist validation).

> **Disclaimer:** this repository hosts no video. The playlists only contain links to streams that are already
> publicly available on the internet, collected for personal use. All channel names, logos and content belong to
> their owners. If you own a stream and want it removed, open an issue.
>
> The code is MIT-licensed — see [LICENSE](LICENSE).

## Sources

### bhoomtv (+ iptv-org)

Channels come from bhoomtv.org, topped up with the public [iptv-org](https://github.com/iptv-org/iptv) streams for each
Indian language (`extra_sources` in `rules.json`): channels bhoomtv doesn't have are added, and channels it has get
iptv-org's streams as extra backups — the checker keeps whichever plays best. Channels listed in `favorites.txt` are
put at the top of their language group.

<!-- STATS:bhoomtv -->
| Playlist | Channels | Streams | Groups | Built | Link for IPTV apps |
|---|---:|---:|---:|---|---|
| [`all-channels-by-language.m3u`](https://aravind9643.github.io/iptv-playlists/all.m3u) | 1545 | 1545 | 17 | 2026-12-16 | `https://aravind9643.github.io/iptv-playlists/all.m3u` |
| [`my-favorites.m3u`](https://aravind9643.github.io/iptv-playlists/favorites.m3u) | 31 | 31 | 6 | 2026-12-16 | `https://aravind9643.github.io/iptv-playlists/favorites.m3u` |
| [`new-channels.m3u`](https://aravind9643.github.io/iptv-playlists/new.m3u) | 317 | 317 | 12 | 2026-12-16 | `https://aravind9643.github.io/iptv-playlists/new.m3u` |
<!-- /STATS:bhoomtv -->

| Playlist | What's in it |
|---|---|
| `all-channels-by-language.m3u` | **Main playlist.** Every channel once, grouped by language (Telugu first, `Other` for channels with no language) |
| `my-favorites.m3u` | Only the channels listed in `favorites.txt` |
| `new-channels.m3u` (short link `new.m3u`) | Channels added in the last 7 days, newest first |
| `languages/<language>.m3u` | One playlist per language (languages with 10+ channels), table below |
| `languages/telugu-news.m3u`, `telugu-movies.m3u` | Just the Telugu news / movie channels |

**One playlist per language**

<!-- LANGUAGES:bhoomtv -->
| Language | Channels | Streams | Link for IPTV apps |
|---|---:|---:|---|
| Bengali | 38 | 38 | `https://aravind9643.github.io/iptv-playlists/bengali.m3u` |
| Bhojpuri | 12 | 12 | `https://aravind9643.github.io/iptv-playlists/bhojpuri.m3u` |
| English | 376 | 376 | `https://aravind9643.github.io/iptv-playlists/english.m3u` |
| Gujarati | 27 | 27 | `https://aravind9643.github.io/iptv-playlists/gujarati.m3u` |
| Hindi | 402 | 402 | `https://aravind9643.github.io/iptv-playlists/hindi.m3u` |
| Kannada | 48 | 48 | `https://aravind9643.github.io/iptv-playlists/kannada.m3u` |
| Malayalam | 103 | 103 | `https://aravind9643.github.io/iptv-playlists/malayalam.m3u` |
| Marathi | 24 | 24 | `https://aravind9643.github.io/iptv-playlists/marathi.m3u` |
| Nepali | 25 | 25 | `https://aravind9643.github.io/iptv-playlists/nepali.m3u` |
| Odia | 24 | 24 | `https://aravind9643.github.io/iptv-playlists/odia.m3u` |
| Punjabi | 95 | 95 | `https://aravind9643.github.io/iptv-playlists/punjabi.m3u` |
| Sinhala | 10 | 10 | `https://aravind9643.github.io/iptv-playlists/sinhala.m3u` |
| Tamil | 214 | 214 | `https://aravind9643.github.io/iptv-playlists/tamil.m3u` |
| Telugu-Movies | 10 | 10 | `https://aravind9643.github.io/iptv-playlists/telugu-movies.m3u` |
| Telugu-News | 32 | 32 | `https://aravind9643.github.io/iptv-playlists/telugu-news.m3u` |
| Telugu | 141 | 141 | `https://aravind9643.github.io/iptv-playlists/telugu.m3u` |
<!-- /LANGUAGES:bhoomtv -->

**Reports** (updated by every rebuild, in [`reports/bhoomtv/`](reports/bhoomtv/))

| Report | Shows |
|---|---|
| [`history.md`](reports/bhoomtv/history.md) | Channels, streams and dead streams removed per daily check — is the source getting worse? |
| [`changes.md`](reports/bhoomtv/changes.md) | Channels added / removed by the last rebuild (also the text of each GitHub release) |
| [`renamed-channels.md`](reports/bhoomtv/renamed-channels.md) | Channels whose stream looks like another channel (e.g. "Tollywood Plus" = Gemini TV) — add confirmed ones to `renames` in `rules.json` |
| [`possible-duplicates.md`](reports/bhoomtv/possible-duplicates.md) | Channels that may be one channel under two names — merge with `renames` |
| [`logo-check.md`](reports/bhoomtv/logo-check.md) | Logos found through a shortened name, with thumbnails — glance through for wrong ones |
| [`epg-coverage.md`](reports/bhoomtv/epg-coverage.md) | Channels still missing a TV guide or logo — fix them in `rules.json` |
| [`hidden-channels.txt`](reports/bhoomtv/hidden-channels.txt) | Channels hidden because no stream played in the last check (they return automatically) |
| `missing-favorites.txt` | Favourites with no stream left; the daily Action opens a GitHub issue for them |

**Refreshing the playlists**

1. Install `tools/bhoomtv/playlist-builder.user.js` in Tampermonkey, open the site, tick all categories,
   choose *Group by: Site category*, click **Build playlist**, then **Download .m3u**.
   Save `all-channels-by-language.m3u` (Language mode) or `all-channels-by-category.m3u` (Site category mode) in `sources/bhoomtv/` (raw input, not a playlist to watch). The newer file is used. Category mode keeps a little more genre detail (News/Movies playlists); language mode works too.
2. Rebuild everything else:
   ```
   python tools/bhoomtv/update-playlists.py --check
   ```
   (`--check` also removes dead streams; leave it out for a quick rebuild.)
3. Commit and push. (Or skip step 2: just push the new raw file and the GitHub Action rebuilds the rest.)

**Tools**

| Tool | Does |
|---|---|
| `tools/bhoomtv/playlist-builder.user.js` | Tampermonkey panel on the site: pick categories, build and download a playlist |
| `tools/bhoomtv/update-playlists.py` | Runs every step below in order and refreshes the stats table above |
| `tools/bhoomtv/organize-playlist.py` | Regroups a playlist into one group per language, cleans names, removes duplicates, adds TV-guide ids |
| `tools/bhoomtv/rules.json` | **All grouping rules in one place**: languages, keywords, manual fixes (`overrides`) and TV-guide id fixes |
| `tools/bhoomtv/sync-builder-rules.py` | Copies `rules.json` into the userscript and bumps its version — after you push, Tampermonkey updates the script by itself (it checks the repo via `@updateURL`) |
| `tools/bhoomtv/reports.py` | Writes the reports above |
| `tools/build-site.py` | Builds the GitHub Pages short links (run by the Pages workflow) |

### Fixing a channel's group or TV guide

Edit `tools/bhoomtv/rules.json`:

```json
"overrides": { "Some Channel": {"language": "Telugu", "genre": "Music"} },
"epg": { "ids": { "TV9 Telugu": "TV9.Telugu.News.in" } }
```

then run `python tools/bhoomtv/update-playlists.py` (and `sync-builder-rules.py` if you use the builder).

## Common tools

**Stream checker** — `tools/common/check-streams.py`

```
python tools/common/check-streams.py playlists/bhoomtv/all-channels-by-language.m3u          # report only
python tools/common/check-streams.py playlists/bhoomtv/all-channels-by-language.m3u --fix    # remove dead streams
```

Each stream is followed down to its first video segment and reported as **ok**, **dead** (404 / server gone),
**broken** (the playlist answers but its video is gone), **unknown** (timeout, TLS error, 5xx) or **blocked** (403 —
the server refuses scripts, but players usually still play it). `--fix` removes dead, broken and unknown streams and
keeps blocked ones (`--strict` removes those too). A channel with no playable stream left is **hidden**: it's listed in
[`reports/bhoomtv/hidden-channels.txt`](reports/bhoomtv/hidden-channels.txt) and comes back by itself as soon as a later
check finds it working again (every rebuild starts from the full raw download). A full per-stream report goes to `tools/.cache/`.

**Favourites** — edit `favorites.txt` (one channel per line, `## Section` for groups), then:

```
python tools/common/make-favorites.py
```

## IPTV Checker (M3U, Xtream Codes, Stalker)

A local web page for testing any playlist or IPTV account. You only need Python 3.9+; no packages to install.

```
python tools/checker/iptv-checker.py
```

This opens http://127.0.0.1:8765. Everything runs on your own PC, and passwords and MAC addresses are hidden in results and exports.

There is one box, and the checker works out what each link is: an M3U playlist, an Xtream account (a `get.php` link or even a single `/live/user/pass/123.ts` channel link), or a Stalker portal (put the portal URL on one line and its MAC addresses on the lines below it, and each MAC is checked against that portal; `http://host/c/ 00:1A:79:12:34:56` on one line works too). Paste **several links, one per line**, and each one gets its own card with type, status and summary: Xtream and Stalker show the account; M3U shows channel and group counts and tests 10 streams spread across the list. **Open in detail** runs the full check for one link. With a single link: Xtream shows the account summary and **Test live streams** checks the first 500 live channels; M3U checks every stream. **Options** sets parallel checks, timeout, a limit and live-TV-only. Click a stream to see all of its details.

- **M3U playlist**: paste a URL or the playlist text, or open a file. Each stream is followed down to real video, and you get its status, response time, HTTP code, type, resolutions, bitrate, codecs, fps, server and redirects. You can filter, sort and search the results, then export the working streams as a new `.m3u`, or everything as CSV.
- **Xtream Codes**: enter the server, username and password, or paste a `get.php` link. You get a short summary that is ready to copy: host, port, time zone, number of live channels, VOD and series, status, created and expiry dates, and max and active connections. Channels are not tested.
- **Stalker portal**: enter the portal URL and MAC address. You get the same kind of summary: portal, port, time zone, counts, status, expiry, tariff and max connections.

Statuses: **Working** (video downloaded), **Blocked** (401/403, may still play in an app), **No video** (manifest without video), **Dead** (404 or unknown host), **Error / timeout**.

## Using a playlist

In TiviMate, Kodi (PVR IPTV Simple Client), OTT Navigator, VLC or any IPTV player, add a playlist **by URL**.
Short links (easy to type on a TV remote) are listed at **https://aravind9643.github.io/iptv-playlists/**, e.g.

```
https://aravind9643.github.io/iptv-playlists/telugu.m3u
https://aravind9643.github.io/iptv-playlists/favorites.m3u
https://aravind9643.github.io/iptv-playlists/all.m3u
```

The playlists are built by the daily GitHub Action and published only there (they are not committed to this
repo, which keeps it small). Run `python tools/bhoomtv/update-playlists.py --check` to build them locally into `playlists/`.

The app picks up every update pushed to this repo. The TV guide is linked inside each playlist (`url-tvg`); if your
app doesn't read it, add these EPG URLs manually:

```
https://iptv-epg.org/files/epg-in.xml.gz
https://epgshare01.online/epgshare01/epg_ripper_IN1.xml.gz
```

## Development

```
python -m unittest discover tests      # run the tests
```

`.github/workflows/ci.yml` runs them on every push; `.github/workflows/update-playlists.yml` rebuilds the playlists
daily (or on demand from the Actions tab).

## Adding a new source

1. Put playlists in `playlists/<source>/` and source-specific scripts in `tools/<source>/`.
2. Reuse `tools/common/` (`m3u.py`, `check-streams.py`, `make-favorites.py --source ... --out ...`).
3. Add a section for it above.
