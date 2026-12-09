"""Square channel icons cut from a source's poster images.

Some sources only have tall "title card" posters (logo in the middle, decorative gradient around it). For channels
with no clean logo anywhere else, the poster's centre square is cut out and saved as a JPEG in logos/<source>/,
served from the repo. Files are made once and reused; files no channel uses any more are deleted by prune().
Needs Pillow (pip install pillow); without it, make() returns None and the caller falls back to the poster.
"""
import hashlib
import io
import os
import re
import urllib.request

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
RAW = "https://raw.githubusercontent.com/aravind9643/iptv-playlists/main/"
SIZE = 256

try:
    from PIL import Image
except ImportError:          # optional dependency
    Image = None


def _file_name(name, poster_url):
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "channel"
    return f"{slug}-{hashlib.sha1(poster_url.encode()).hexdigest()[:8]}.jpg"   # new poster -> new file


def make(source, name, poster_url, used):
    """Return the repo URL of the square icon for this poster (creating it if needed), or None."""
    if Image is None or not poster_url:
        return None
    folder = os.path.join(ROOT, "logos", source)
    fn = _file_name(name, poster_url)
    path = os.path.join(folder, fn)
    if not os.path.exists(path):
        try:
            req = urllib.request.Request(poster_url, headers={"User-Agent": "iptv-playlists/1.0"})
            with urllib.request.urlopen(req, timeout=20) as r:
                img = Image.open(io.BytesIO(r.read())).convert("RGB")
        except Exception:
            return None
        w, h = img.size
        side = min(w, h)
        left, top = (w - side) // 2, (h - side) // 2
        img = img.crop((left, top, left + side, top + side)).resize((SIZE, SIZE), Image.LANCZOS)
        os.makedirs(folder, exist_ok=True)
        img.save(path, "JPEG", quality=85, optimize=True, progressive=True)
    used.add(fn)
    return f"{RAW}logos/{source}/{fn}"


def prune(source, used):
    """Delete icons in logos/<source>/ that no channel uses any more."""
    folder = os.path.join(ROOT, "logos", source)
    if Image is None or not os.path.isdir(folder):
        return 0
    gone = [f for f in os.listdir(folder) if f.endswith((".png", ".jpg")) and f not in used]
    for f in gone:
        os.remove(os.path.join(folder, f))
    return len(gone)
