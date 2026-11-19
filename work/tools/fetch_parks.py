"""
Real park OUTLINES from OpenStreetMap, for nests.

The fort packs only keep a stop's name, so the server used to guess parks from
names ("... Park") -- Central Park came out as ONE park stop, because its stops
are called "Bethesda Fountain" and "Belvedere Castle". This reads the actual
park polygons (leisure=park, garden, nature_reserve, recreation_ground, ...)
from a Geofabrik .osm.pbf and rasterises each one onto S2 cells, so the server
can ask "which park is (lat, lng) in?" with an indexed lookup.

Cells are stored at a level that fits the park: level 17 (~75 m) for normal
parks, 15 for big ones, 13 for huge reserves; the server checks 17, then 15,
then 13, so a city park inside a national park still wins. At the SAME level
the SMALLEST real park wins a cell -- umbrella relations ("National Mall and
Memorial Parks") must not swallow the parks they group -- but gardens, dog
parks and anything under MINOR_M2 only fill cells no real park claimed: a
garden inside a park is part of that park's nest, not a nest of its own.

Output: a parks pack (SQLite), one per region, for server/data/parks/:
  park_cells(cell, park, rank)   -- cell = signed S2 id at level 17/15/13;
                                    the lowest rank owns the cell
  parks(id, name, lat, lng, area_m2, level)
  meta: region, name, built, park_count, cell_count, bbox (JSON list of boxes)

Usage:
  python3 fetch_parks.py region.osm.pbf out.sqlite [--region slug] [--name Name]
"""
import json
import math
import os
import sqlite3
import sys
import time

import numpy as np
import osmium
import s2sphere
from osmium.filter import KeyFilter

MIN_AREA_M2 = 5_000          # smaller than this is a pocket lawn, not a park
MINOR_M2 = 20_000            # below this a park never takes a cell from a bigger one
MINOR_KINDS = {"garden", "dog_park"}
LEVELS = ((17, 30e6), (15, 500e6), (13, 8000e6))   # (level, max park area m2)
EDGE_M = {17: 70.0, 15: 280.0, 13: 1100.0}          # rough cell edge at that level

LEISURE = {"park", "garden", "nature_reserve", "recreation_ground", "common",
           "dog_park"}
LANDUSE = {"recreation_ground", "village_green"}
PRIVATE = {"private", "no", "customers"}


def is_park(tags):
    if tags.get("access") in PRIVATE:
        return False
    le = tags.get("leisure")
    if le in LEISURE:
        if le == "garden" and (tags.get("garden:type") in ("residential", "private")
                               or tags.get("access") == "permissive" and not tags.get("name")):
            return False
        return True
    if tags.get("landuse") in LANDUSE:
        return True
    return tags.get("boundary") == "national_park"


def s64(cell_id):
    cell_id = int(cell_id)
    return cell_id - (1 << 64) if cell_id >= (1 << 63) else cell_id


def _cell(lat, lng, level):
    return s2sphere.CellId.from_lat_lng(
        s2sphere.LatLng.from_degrees(lat, lng)).parent(level).id()


def _bbox(path):
    box = osmium.io.Reader(path, osmium.osm.osm_entity_bits.NOTHING).header().box()
    if box.valid():
        return [box.bottom_left.lat, box.bottom_left.lon,
                box.top_right.lat, box.top_right.lon]
    return None


def _rings(a):
    """(ys, xs, signs): every ring's lats/lngs, +1 for outer rings, -1 holes."""
    ys, xs, signs = [], [], []
    for outer in a.outer_rings():
        for i, ring in enumerate([outer] + list(a.inner_rings(outer))):
            pts = [(nd.lat, nd.lon) for nd in ring if nd.location.valid()]
            if len(pts) >= 3:
                ys.append(np.array([p[0] for p in pts]))
                xs.append(np.array([p[1] for p in pts]))
                signs.append(1 if i == 0 else -1)
    return ys, xs, signs


def _area_m2(ys, xs, signs, coslat):
    total = 0.0
    for y, x, sg in zip(ys, xs, signs):
        X = x * 111_320.0 * coslat
        Y = y * 111_320.0
        total += sg * abs(np.sum(X * np.roll(Y, -1) - np.roll(X, -1) * Y)) / 2
    return max(0.0, total)


def _raster(ys, xs, level, coslat):
    """S2 cells (at `level`) whose grid points fall inside the polygon."""
    step_m = EDGE_M[level] / 2.0
    dlat = step_m / 111_320.0
    dlng = step_m / (111_320.0 * coslat)
    y1 = np.concatenate(ys); x1 = np.concatenate(xs)
    y2 = np.concatenate([np.roll(r, -1) for r in ys])
    x2 = np.concatenate([np.roll(r, -1) for r in xs])
    s, w = y1.min(), x1.min()
    ok = y1 != y2
    y1, y2, x1, x2 = y1[ok], y2[ok], x1[ok], x2[ok]
    lo, hi = np.minimum(y1, y2), np.maximum(y1, y2)
    out = set()
    rows = int((hi.max() - s) / dlat) + 1 if len(hi) else 0
    for r in range(rows + 1):
        ry = s + (r + 0.5) * dlat
        m = (ry >= lo) & (ry < hi)
        if not m.any():
            continue
        xi = x1[m] + (ry - y1[m]) * (x2[m] - x1[m]) / (y2[m] - y1[m])
        xi.sort()
        for k in range(0, len(xi) - 1, 2):
            a0 = int(math.ceil((xi[k] - w) / dlng - 0.5))
            a1 = int(math.floor((xi[k + 1] - w) / dlng - 0.5))
            for c in range(a0, a1 + 1):
                out.add(_cell(ry, w + (c + 0.5) * dlng, level))
    return out


def compute(path, log=print, storage="flex_mem"):
    """[(osm_area_id, name, clat, clng, area_m2, level, {cells})] for one extract."""
    keys = ("leisure", "landuse", "boundary")
    fp = (osmium.FileProcessor(path)
          .with_locations(storage)
          .with_areas(KeyFilter(*keys))
          .with_filter(osmium.filter.EntityFilter(osmium.osm.AREA)))
    t0 = time.time()
    seen = 0
    parks = []
    for a in fp:
        seen += 1
        if seen % 200_000 == 0:
            log(f"    {seen:,} areas, {len(parks):,} parks  {time.time() - t0:.0f}s")
        tags = dict(a.tags)
        if not is_park(tags):
            continue
        try:
            ys, xs, signs = _rings(a)
        except Exception:
            continue
        if not ys:
            continue
        # the biggest outer ring's middle stands for the park
        big = max((i for i, sg in enumerate(signs) if sg > 0), key=lambda i: len(ys[i]))
        clat = float(np.mean(ys[big])); clng = float(np.mean(xs[big]))
        coslat = max(0.2, math.cos(math.radians(clat)))
        area = _area_m2(ys, xs, signs, coslat)
        if area < MIN_AREA_M2:
            continue
        level = next((lv for lv, cap in LEVELS if area <= cap), None)
        if level is None:
            continue                       # wilderness the size of a country
        cells = _raster(ys, xs, level, coslat)
        cells.add(_cell(clat, clng, level))
        name = (tags.get("name") or tags.get("name:en") or "")[:60]
        minor = area < MINOR_M2 or tags.get("leisure") in MINOR_KINDS
        rank = int(area) + (10 ** 12 if minor else 0)
        parks.append((int(a.id), name, round(clat, 6), round(clng, 6),
                      int(area), level, cells, rank))
    log(f"  {seen:,} areas read in {time.time() - t0:.0f}s, {len(parks):,} parks")
    return parks


def open_pack(out):
    db = sqlite3.connect(out)
    db.executescript("""
        PRAGMA journal_mode = OFF;
        PRAGMA synchronous = OFF;
        CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
        CREATE TABLE IF NOT EXISTS park_cells (cell INTEGER PRIMARY KEY, park INTEGER,
                                               rank INTEGER) WITHOUT ROWID;
        CREATE TABLE IF NOT EXISTS parks (id INTEGER PRIMARY KEY, name TEXT, lat REAL,
                                          lng REAL, area_m2 INTEGER, level INTEGER);
    """)
    return db


def add(db, parks, bbox=None):
    """Merge one extract's parks into the pack. A contested cell goes to the
    lowest rank, also across extracts (they overlap at borders)."""
    db.executemany("INSERT OR REPLACE INTO parks VALUES (?,?,?,?,?,?)",
                   [p[:6] for p in parks])
    for p in parks:
        db.executemany(
            "INSERT INTO park_cells VALUES (?,?,?) ON CONFLICT(cell) DO UPDATE SET "
            "park = excluded.park, rank = excluded.rank WHERE excluded.rank < rank",
            [(s64(c), p[0], p[7]) for c in p[6]])
    if bbox:
        row = db.execute("SELECT value FROM meta WHERE key='bbox'").fetchone()
        boxes = json.loads(row[0]) if row else []
        boxes.append([round(v, 4) for v in bbox])
        db.execute("INSERT OR REPLACE INTO meta VALUES ('bbox', ?)", (json.dumps(boxes),))
    db.commit()


def finish(db, region="", name=""):
    # umbrella relations whose every cell went to the parks they group
    db.execute("DELETE FROM parks WHERE id NOT IN (SELECT DISTINCT park FROM park_cells)")
    db.execute("CREATE INDEX IF NOT EXISTS parks_lat ON parks(lat)")
    n_p = db.execute("SELECT COUNT(*) FROM parks").fetchone()[0]
    n_c = db.execute("SELECT COUNT(*) FROM park_cells").fetchone()[0]
    for k, v in (("region", region), ("name", name), ("park_count", n_p),
                 ("cell_count", n_c), ("built", time.strftime("%Y-%m-%d %H:%M")),
                 ("format", 1)):
        db.execute("INSERT OR REPLACE INTO meta VALUES (?, ?)", (k, str(v)))
    db.commit()
    db.execute("VACUUM")
    db.close()
    return n_p, n_c


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if len(args) < 2:
        print(__doc__)
        return
    def opt(k, d=""):
        return sys.argv[sys.argv.index(k) + 1] if k in sys.argv else d
    pbf, out = args[0], args[1]
    tmp = out + ".tmp"
    if os.path.exists(tmp):
        os.remove(tmp)
    db = open_pack(tmp)
    add(db, compute(pbf, log=lambda m: print(m, flush=True)), _bbox(pbf))
    n_p, n_c = finish(db, opt("--region"), opt("--name"))
    os.replace(tmp, out)
    print(f"{out}: {n_p:,} parks, {n_c:,} cells, {os.path.getsize(out) / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
