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
- **Square channel logos** from the [iptv-org](https://github.com/iptv-org/database) database
- **Fastest working stream first** for channels with several streams (after a `--check` run)
- **Channel numbers** (`tvg-chno`) in `my-favorites.m3u`, in the order of `favorites.txt`

The playlists are **refreshed automatically every Monday** — and whenever a new raw download, `favorites.txt` or `rules.json` is pushed — by a GitHub Action (dead streams removed, stats updated);
every push is checked by CI (unit tests + playlist validation).

> **Disclaimer:** this repository hosts no video. The playlists only contain links to streams that are already
> publicly available on the internet, collected for personal use. All channel names, logos and content belong to
> their owners. If you own a stream and want it removed, open an issue.
>
> The code is MIT-licensed — see [LICENSE](LICENSE).

## Sources

### bhoomtv

<!-- STATS:bhoomtv -->
| Playlist | Channels | Streams | Groups | Built | Link for IPTV apps |
|---|---:|---:|---:|---|---|
| [`all-channels-by-category.m3u`](playlists/bhoomtv/all-channels-by-category.m3u) | 1440 | 2247 | 29 | - | `https://raw.githubusercontent.com/aravind9643/iptv-playlists/main/playlists/bhoomtv/all-channels-by-category.m3u` |
| [`all-channels-by-language.m3u`](playlists/bhoomtv/all-channels-by-language.m3u) | 1394 | 2073 | 49 | 2026-12-08 | `https://raw.githubusercontent.com/aravind9643/iptv-playlists/main/playlists/bhoomtv/all-channels-by-language.m3u` |
| [`my-favorites.m3u`](playlists/bhoomtv/my-favorites.m3u) | 30 | 78 | 5 | 2026-12-08 | `https://raw.githubusercontent.com/aravind9643/iptv-playlists/main/playlists/bhoomtv/my-favorites.m3u` |
| [`telugu-tv-and-news.m3u`](playlists/bhoomtv/telugu-tv-and-news.m3u) | 138 | 210 | 5 | 2026-12-08 | `https://raw.githubusercontent.com/aravind9643/iptv-playlists/main/playlists/bhoomtv/telugu-tv-and-news.m3u` |
| [`telugu-tv-only.m3u`](playlists/bhoomtv/telugu-tv-only.m3u) | 96 | 138 | 4 | 2026-12-08 | `https://raw.githubusercontent.com/aravind9643/iptv-playlists/main/playlists/bhoomtv/telugu-tv-only.m3u` |
<!-- /STATS:bhoomtv -->

| Playlist | What's in it |
|---|---|
| `all-channels-by-language.m3u` | **Main playlist.** Every channel, grouped `Telugu \| News`, `Telugu \| Movies`, … (Telugu first) |
| `all-channels-by-category.m3u` | Raw download from the builder, grouped by the site's own categories. Input for the tools |
| `telugu-tv-and-news.m3u` | All Telugu groups |
| `telugu-tv-only.m3u` | Telugu groups without news |
| `my-favorites.m3u` | Only the channels listed in `favorites.txt` |
| `languages/<language>.m3u` | One playlist per language (languages with 10+ channels), table below |

**One playlist per language**

<!-- LANGUAGES:bhoomtv -->
| Language | Channels | Streams | Link for IPTV apps |
|---|---:|---:|---|
| Bengali | 41 | 58 | `https://raw.githubusercontent.com/aravind9643/iptv-playlists/main/playlists/bhoomtv/languages/bengali.m3u` |
| Bhojpuri | 10 | 22 | `https://raw.githubusercontent.com/aravind9643/iptv-playlists/main/playlists/bhoomtv/languages/bhojpuri.m3u` |
| English | 210 | 301 | `https://raw.githubusercontent.com/aravind9643/iptv-playlists/main/playlists/bhoomtv/languages/english.m3u` |
| Gujarati | 14 | 21 | `https://raw.githubusercontent.com/aravind9643/iptv-playlists/main/playlists/bhoomtv/languages/gujarati.m3u` |
| Hindi | 205 | 402 | `https://raw.githubusercontent.com/aravind9643/iptv-playlists/main/playlists/bhoomtv/languages/hindi.m3u` |
| Kannada | 48 | 63 | `https://raw.githubusercontent.com/aravind9643/iptv-playlists/main/playlists/bhoomtv/languages/kannada.m3u` |
| Malayalam | 91 | 137 | `https://raw.githubusercontent.com/aravind9643/iptv-playlists/main/playlists/bhoomtv/languages/malayalam.m3u` |
| Marathi | 17 | 29 | `https://raw.githubusercontent.com/aravind9643/iptv-playlists/main/playlists/bhoomtv/languages/marathi.m3u` |
| Nepali | 17 | 17 | `https://raw.githubusercontent.com/aravind9643/iptv-playlists/main/playlists/bhoomtv/languages/nepali.m3u` |
| Odia | 21 | 22 | `https://raw.githubusercontent.com/aravind9643/iptv-playlists/main/playlists/bhoomtv/languages/odia.m3u` |
| Punjabi | 57 | 82 | `https://raw.githubusercontent.com/aravind9643/iptv-playlists/main/playlists/bhoomtv/languages/punjabi.m3u` |
| Sinhala | 22 | 23 | `https://raw.githubusercontent.com/aravind9643/iptv-playlists/main/playlists/bhoomtv/languages/sinhala.m3u` |
| Tamil | 226 | 265 | `https://raw.githubusercontent.com/aravind9643/iptv-playlists/main/playlists/bhoomtv/languages/tamil.m3u` |
| Telugu | 138 | 210 | `https://raw.githubusercontent.com/aravind9643/iptv-playlists/main/playlists/bhoomtv/languages/telugu.m3u` |
<!-- /LANGUAGES:bhoomtv -->

**Reports** (updated by every rebuild, in [`reports/bhoomtv/`](reports/bhoomtv/))

| Report | Shows |
|---|---|
| [`history.md`](reports/bhoomtv/history.md) | Channels, streams and dead streams removed per weekly check — is the source getting worse? |
| [`changes.md`](reports/bhoomtv/changes.md) | Channels added / removed by the last rebuild (also the text of each GitHub release) |
| [`epg-coverage.md`](reports/bhoomtv/epg-coverage.md) | Channels still missing a TV guide or logo — fix them in `rules.json` |
| `missing-favorites.txt` | Favourites with no stream left; the weekly Action opens a GitHub issue for them |

**Refreshing the playlists**

1. Install `tools/bhoomtv/playlist-builder.user.js` in Tampermonkey, open the site, tick all categories,
   choose *Group by: Site category*, click **Build playlist**, then **Download .m3u**.
   It saves `all-channels-by-category.m3u` — put it in `playlists/bhoomtv/`.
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
| `tools/bhoomtv/organize-playlist.py` | Regroups a playlist into `Language \| Genre`, cleans names, removes duplicates, adds TV-guide ids |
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

Each stream is **ok**, **dead** (404 / server gone — removed by `--fix`) or **unknown** (403, timeout — kept, because
many servers simply refuse scripts; add `--strict` to remove these too). A full per-stream report goes to `tools/.cache/`.

**Favourites** — edit `favorites.txt` (one channel per line, `## Section` for groups), then:

```
python tools/common/make-favorites.py
```

## Using a playlist

In TiviMate, Kodi (PVR IPTV Simple Client), OTT Navigator, VLC or any IPTV player, add a playlist **by URL**.
Short links (easy to type on a TV remote) are listed at **https://aravind9643.github.io/iptv-playlists/**, e.g.

```
https://aravind9643.github.io/iptv-playlists/telugu.m3u
https://aravind9643.github.io/iptv-playlists/favorites.m3u
https://aravind9643.github.io/iptv-playlists/all.m3u
```

The long `raw.githubusercontent.com` links in the tables above work too.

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
weekly (or on demand from the Actions tab).

## Adding a new source

1. Put playlists in `playlists/<source>/` and source-specific scripts in `tools/<source>/`.
2. Reuse `tools/common/` (`m3u.py`, `check-streams.py`, `make-favorites.py --source ... --out ...`).
3. Add a section for it above.
