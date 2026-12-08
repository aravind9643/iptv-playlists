# IPTV Playlists

A personal collection of M3U playlists and the tools that build them, organized by source.

```
playlists/<source>/   ready-to-use .m3u files
tools/<source>/       scripts that build or clean up those playlists
```

## Sources

### bhoomtv

| File | Contents |
|---|---|
| `playlists/bhoomtv/all-channels-by-language.m3u` | All channels, grouped as **Language \| Genre** (Telugu first), duplicates removed |
| `playlists/bhoomtv/all-channels-by-category.m3u` | All channels, raw output grouped by site category |
| `playlists/bhoomtv/telugu-tv-and-news.m3u` | Telugu TV + Telugu News |
| `playlists/bhoomtv/telugu-tv-only.m3u` | Telugu TV only (no news), direct streams |

**Tools**

- `tools/bhoomtv/playlist-builder.user.js` — Tampermonkey userscript. Adds a panel on the source site to pick categories and download an organized playlist. Install it in Tampermonkey, open the site, choose categories, click **Build playlist**, then **Download .m3u**.
- `tools/bhoomtv/organize-playlist.py` — regroups an existing playlist into Language | Genre groups:
  ```
  python tools/bhoomtv/organize-playlist.py playlists/bhoomtv/all-channels-by-category.m3u playlists/bhoomtv/all-channels-by-language.m3u
  ```

## Using a playlist

Open the `.m3u` in VLC, Kodi, TiviMate or any IPTV player. Stream links change over time; rebuild with the tools to refresh them.

## Adding a new source

1. Put playlists in `playlists/<source>/`.
2. Put any build scripts in `tools/<source>/`.
3. Add a section for it above.
