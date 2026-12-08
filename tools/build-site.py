"""Build the GitHub Pages site (_site/) with short playlist links:

  https://aravind9643.github.io/iptv-playlists/telugu.m3u
  https://aravind9643.github.io/iptv-playlists/favorites.m3u   ...

Every playlist in playlists/<source>/ is copied to the site root under a short name; index.html lists them.
Run by .github/workflows/pages.yml - you don't need to run it yourself.
"""
import html
import os
import shutil

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
SITE = os.path.join(ROOT, "_site")
BASE = "https://aravind9643.github.io/iptv-playlists/"

# long file name -> short name (anything not listed keeps its own name)
SHORT = {
    "all-channels-by-language.m3u": "all.m3u",
    "all-channels-by-category.m3u": "all-by-category.m3u",
    "my-favorites.m3u": "favorites.m3u",
    "telugu-tv-and-news.m3u": "telugu-tv-and-news.m3u",
    "telugu-tv-only.m3u": "telugu-tv.m3u",
}


def collect():
    """[(short name, source path)], bhoomtv first; a later source's names get a '<source>-' prefix on clashes."""
    out, used = [], set()
    pl = os.path.join(ROOT, "playlists")
    for source in sorted(os.listdir(pl), key=lambda s: s != "bhoomtv"):
        for dirpath, _, files in sorted(os.walk(os.path.join(pl, source))):
            for f in sorted(files):
                if f.endswith(".m3u"):
                    short = SHORT.get(f, f)
                    if short in used:
                        short = f"{source}-{short}"
                    used.add(short)
                    out.append((short, os.path.join(dirpath, f)))
    return out


def main():
    shutil.rmtree(SITE, ignore_errors=True)
    os.makedirs(SITE)
    rows = []
    for short, src in collect():
        shutil.copyfile(src, os.path.join(SITE, short))
        n = sum(1 for line in open(src, encoding="utf-8") if line.startswith("#EXTINF"))
        rows.append(f"<tr><td><a href='{short}'>{html.escape(short)}</a></td><td>{n}</td>"
                    f"<td><code>{BASE}{html.escape(short)}</code></td></tr>")
    open(os.path.join(SITE, "index.html"), "w", encoding="utf-8").write(
        "<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width'>"
        "<title>IPTV playlists</title><style>body{font:16px system-ui;margin:2em;max-width:60em}"
        "td{padding:.3em 1em .3em 0}code{user-select:all}</style>"
        "<h1>IPTV playlists</h1><p>Add a link to your IPTV app as a playlist <b>by URL</b>. "
        "Links to publicly available streams only; nothing is hosted here. "
        "<a href='https://github.com/aravind9643/iptv-playlists'>Source &amp; details</a>.</p>"
        "<table><tr><th align=left>Playlist</th><th>Streams</th><th align=left>Link</th></tr>"
        + "".join(rows) + "</table>")
    open(os.path.join(SITE, ".nojekyll"), "w").close()
    print(f"_site/: {len(rows)} playlists")


if __name__ == "__main__":
    main()
