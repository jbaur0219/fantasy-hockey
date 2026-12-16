#!/usr/bin/env python3
"""
Team color from the team's logo: the hue (0-359) of the most colorful thing in the picture.

Grays, blacks and whites are ignored, so a red-and-black logo gives red and a gray circle with a blue surfboard gives blue.
The app tints every matchup card (Today, the matchup sheet, League > Matchups) with this one number per team, so the same
team is the same color everywhere. Returns None when the picture can't be read (no Pillow, no network, a gray logo);
the app then falls back to a steady color of its own.
"""
import colorsys
import math
import io
import json
import os
from pathlib import Path

import requests

try:
    from PIL import Image
except Exception:  # Pillow missing: every team just gets the app's fallback color
    Image = None


def _bins(img):
    img = img.convert("RGBA")
    img.thumbnail((64, 64))
    w, h = img.size
    px = img.load()
    bins = [0.0] * 36                                   # 10-degree bins, weight = how vivid and bright the pixel is
    for y in range(h):
        for x in range(w):
            r, g, b, a = px[x, y]
            if a < 128:
                continue
            hh, s, v = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)
            if s < 0.30 or v < 0.25:
                continue
            bins[int(hh * 36) % 36] += s * v
    return bins


def _peak_hue(bins):
    """Circular mean of the bins around the strongest (smoothed) bin, or None when nothing is colorful."""
    if max(bins) <= 0:
        return None, None
    # smooth over neighbours (wrapping) so one hue split across two bins still wins
    sm = [bins[(i - 1) % 36] * 0.5 + bins[i] + bins[(i + 1) % 36] * 0.5 for i in range(36)]
    peak = max(range(36), key=lambda i: sm[i])
    sx = sy = 0.0
    for d in range(-2, 3):
        i = (peak + d) % 36
        ang = math.radians(i * 10 + 5)
        sx += bins[i] * math.cos(ang)
        sy += bins[i] * math.sin(ang)
    return int(round(math.degrees(math.atan2(sy, sx)))) % 360, (peak, sm[peak])


def hue_of_image(img):
    """Dominant hue of a PIL image, ignoring transparent, gray, near-black and near-white pixels."""
    return _peak_hue(_bins(img))[0]


def second_hue_of_image(img):
    """The logo's next color: the strongest hue at least 60 degrees away from the main one, if it covers a real part
    of the logo (Appearance uses it when the main color is red or green, which mean bad/good in the app)."""
    bins = _bins(img)
    hue, pk = _peak_hue(bins)
    if hue is None:
        return None
    rest = [0.0 if min((i - pk[0]) % 36, (pk[0] - i) % 36) <= 6 else b for i, b in enumerate(bins)]
    h2, pk2 = _peak_hue(rest)
    if h2 is None or pk2[1] < pk[1] * 0.08:
        return None
    return h2


_cache = {}


def _file():
    base = Path(os.environ.get("DATA_DIR") or Path(__file__).with_name("data"))
    return base / "logo_hues.json"


def _load():
    if not _cache:
        try:
            _cache.update(json.loads(_file().read_text(encoding="utf-8")))
        except Exception:
            pass
    return _cache


def _save():
    try:
        f = _file()
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_suffix(".tmp")
        tmp.write_text(json.dumps(_cache), encoding="utf-8")
        os.replace(tmp, f)
    except Exception:
        pass


def hue_for_logo(url):
    """Hue for a logo URL, remembered on the volume so each picture is downloaded once (a failed download is retried next build)."""
    if not url or Image is None:
        return None
    c = _load()
    if url in c:
        return c[url]
    try:
        r = requests.get(url, timeout=6)
        if r.status_code >= 400:
            return None
        hue = hue_of_image(Image.open(io.BytesIO(r.content)))
    except Exception:
        return None
    c[url] = hue            # None is remembered too: a gray logo stays gray
    _save()
    return hue


def hue2_for_logo(url):
    """Second color of a logo URL (see second_hue_of_image), remembered like hue_for_logo under its own key."""
    if not url or Image is None:
        return None
    c, k = _load(), "2|" + url
    if k in c:
        return c[k]
    try:
        r = requests.get(url, timeout=6)
        if r.status_code >= 400:
            return None
        hue = second_hue_of_image(Image.open(io.BytesIO(r.content)))
    except Exception:
        return None
    c[k] = hue
    _save()
    return hue
