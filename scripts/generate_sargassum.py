"""
Renders the sargassum map overlays (current + 26-week animation) from NOAA/AOML's
7-day cumulative Alternative Floating Algae Index (AFAI, University of South
Florida method) via ERDDAP's griddap data API -- the real per-pixel values, not
the rendered WMS tiles. Values are upsampled with cubic interpolation and lightly
blurred for legibility (native resolution is ~1.7 km), then drawn only where the
index exceeds a detection threshold; everything else is fully transparent.

Output is stored in the sargassum_frames table (the web service serves it), so a
weekly Railway cron keeps both the "current" layer and the animation rolling
forward. Not a reproduction of USF's own animated imagery.

Run: python scripts/generate_sargassum.py
Requires DATABASE_URL (falls back to local sqlite for dev). Needs numpy, scipy, Pillow, requests.
"""
import io
import os
import sys
import time
from datetime import date, datetime, timedelta

import numpy as np
import requests
from PIL import Image
from scipy.ndimage import gaussian_filter, zoom
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from models import Base, SargassumFrame  # noqa: E402

DATABASE_URL = os.environ.get("DATABASE_URL", "sqlite:///plentyfish_dev.db")
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql://", 1)

ERDDAP = "https://cwcgom.aoml.noaa.gov/erddap/griddap/noaa_aoml_atlantic_oceanwatch_AFAI_7D"
BBOX = (16.5, 20.5, -64.5, -61.5)       # south, north, west, east (matches the Leaflet overlay bounds)
OUT_W, OUT_H = 1206, 1602
WEEKS = 26
THRESH = 0.001                          # AFAI above this is drawn (calibrated against the original renders)
FULL = 0.004                            # AFAI at/above this is drawn at full intensity
RAMP = [(0.0, (255, 253, 221)), (0.5, (254, 226, 144)), (1.0, (254, 167, 53))]
UA = {"User-Agent": "plentyfish.ai sargassum overlay (contact: noel@plentyfish.ai)"}


def _get(url, tries=4):
    for i in range(tries):
        try:
            r = requests.get(url, timeout=90, headers=UA)
            if r.status_code == 200:
                return r.text
            err = f"HTTP {r.status_code}"
        except requests.RequestException as e:
            err = str(e)
        time.sleep(3 * (i + 1))
    raise RuntimeError(f"ERDDAP request failed: {err} :: {url}")


def latest_time():
    t = _get(f"{ERDDAP}.csv?time%5B(last)%5D").strip().splitlines()[-1]
    return datetime.strptime(t, "%Y-%m-%dT%H:%M:%SZ")


def fetch_grid(when):
    s, n, w, e = BBOX
    q = f"AFAI%5B({when:%Y-%m-%dT%H:%M:%SZ})%5D%5B({s}):({n})%5D%5B({w}):({e})%5D"
    rows = _get(f"{ERDDAP}.csv?{q}").strip().splitlines()[2:]
    lats, lons, vals = [], [], []
    for line in rows:
        _, la, lo, v = line.split(",")
        lats.append(float(la)); lons.append(float(lo)); vals.append(float(v) if v not in ("", "NaN") else np.nan)
    ulat = np.unique(lats)[::-1]; ulon = np.unique(lons)
    li = {v: i for i, v in enumerate(ulat)}; oi = {v: i for i, v in enumerate(ulon)}
    g = np.full((len(ulat), len(ulon)), np.nan, dtype=np.float32)
    for la, lo, v in zip(lats, lons, vals):
        g[li[la], oi[lo]] = v
    return g


def render(grid):
    """Float grid (north-up) -> RGBA PNG bytes, or None if there's no usable data."""
    valid = ~np.isnan(grid)
    if valid.mean() < 0.05:          # nearly all cloud / no coverage
        return None
    g = np.nan_to_num(grid, nan=-0.002)
    up = zoom(g, (OUT_H / g.shape[0], OUT_W / g.shape[1]), order=3)
    up = gaussian_filter(up, 3)
    t = np.clip((up - THRESH) / (FULL - THRESH), 0, 1)
    rgba = np.zeros((OUT_H, OUT_W, 4), dtype=np.uint8)
    on = up > THRESH
    xs = [p for p, _ in RAMP]
    for c in range(3):
        rgba[..., c] = np.interp(t, xs, [col[c] for _, col in RAMP]).astype(np.uint8)
    rgba[..., 3] = np.where(on, (63 + 147 * t).astype(np.uint8), 0)
    buf = io.BytesIO()
    Image.fromarray(rgba, "RGBA").save(buf, "PNG", optimize=True)
    return buf.getvalue()


def run():
    engine = create_engine(DATABASE_URL)
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    end = latest_time()
    print("latest NOAA composite:", end)
    saved = 0
    for k in range(WEEKS):                       # idx 0 = oldest ... WEEKS-1 = newest
        when = end - timedelta(days=7 * (WEEKS - 1 - k))
        try:
            png = render(fetch_grid(when))
        except Exception as e:                   # one bad week shouldn't sink the run
            print(f"  week {k} {when.date()}: skipped ({e})")
            continue
        if png is None:
            print(f"  week {k} {when.date()}: no coverage, skipped")
            continue
        for name, idx in ((f"week_{k}", k),) + ((("current", None),) if k == WEEKS - 1 else ()):
            row = session.query(SargassumFrame).filter_by(name=name).first() or SargassumFrame(name=name)
            row.idx, row.frame_date, row.png, row.updated_at = idx, when.date(), png, datetime.utcnow()
            session.add(row)
        session.commit()
        saved += 1
        print(f"  week {k} {when.date()}: {len(png)//1024} KB")
    session.close()
    if saved == 0:
        raise SystemExit("no frames rendered")
    print(f"done: {saved}/{WEEKS} frames")


if __name__ == "__main__":
    run()
