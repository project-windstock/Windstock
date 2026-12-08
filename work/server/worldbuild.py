"""
World pack builder -- the server's own copy of ios-launcher/tools/build_world_db,
so a running server can write SQLite packs (see worlddb.py) without the tools
folder:

  * build()            one pack from a list of fort dicts and/or JSON files;
  * rebuild_without()  a copy of a pack minus some fort ids (poidownload remove);
  * migrate_legacy()   turn an old data/osm_forts.json / osm_biomes.json into
                       data/world/desktop-osm.sqlite so the server no longer
                       holds ~1.7 GB of JSON in RAM.

Packs are opened immutable=1 by worlddb, so one is never rewritten in place:
everything here writes a temp file and swaps it in with replace_file().
"""
import json
import os
import sqlite3
import threading
import time
from urllib.request import pathname2url

import datadir
import worlddb

LEGACY_NAME = "desktop-osm.sqlite"
_mig_lock = threading.Lock()
_STALE_LOCK_S = 2 * 3600


def _log(msg):
    print(f"[worldbuild] {msg}", flush=True)


def s64(cell_id):
    cell_id = int(cell_id)
    return cell_id - (1 << 64) if cell_id >= (1 << 63) else cell_id


def replace_file(tmp, dst):
    """os.replace that copes with Windows: an open SQLite connection (ours, from
    worlddb) blocks replacing or removing the file, so close them first and retry
    briefly. On POSIX the first attempt just works."""
    worlddb.release(dst)
    for i in range(8):
        try:
            os.replace(tmp, dst)
            return
        except PermissionError:
            if i == 7:
                raise
            worlddb.release(dst)
            time.sleep(0.25)


def remove_file(path):
    """os.remove with the same Windows handling as replace_file()."""
    worlddb.release(path)
    for i in range(8):
        try:
            os.remove(path)
            return
        except FileNotFoundError:
            return
        except PermissionError:
            if i == 7:
                raise
            worlddb.release(path)
            time.sleep(0.25)


def world_dir():
    d = os.path.join(datadir.ensure(), "world")
    os.makedirs(d, exist_ok=True)
    return d


def pack_path(region):
    """data/world/<region with / -> _>.sqlite  ("europe/poland" -> europe_poland)."""
    safe = "".join(c if (c.isalnum() or c in "-_.") else "_"
                   for c in region.replace("/", "_"))
    return os.path.join(world_dir(), safe + ".sqlite")


def _fresh_tmp(out):
    tmp = out + f".{os.getpid()}.tmp"
    if os.path.exists(tmp):
        os.remove(tmp)
    return tmp


_SCHEMA = """
    PRAGMA journal_mode = OFF;
    PRAGMA synchronous = OFF;
    CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT);
    CREATE TABLE forts (cell INTEGER NOT NULL, id TEXT, lat REAL, lng REAL,
                        kind INTEGER, name TEXT, image TEXT);
    CREATE TABLE biome_cells (cell INTEGER PRIMARY KEY, biome TEXT) WITHOUT ROWID;
"""


def build(out, forts_path=None, biomes_path=None, name="", region="", forts=None):
    """Write one pack to `out` (tmp file + replace). `forts` is a list of fort
    dicts (as fetch_pois_pbf._extract returns); or `forts_path` a JSON file
    {"forts": [...]}. Returns {"forts", "gyms", "biome_cells", "bbox"}."""
    import s2sphere

    t0 = time.time()
    tmp = _fresh_tmp(out)
    db = sqlite3.connect(tmp)
    try:
        db.executescript(_SCHEMA)
        n_forts = n_gyms = 0
        bbox = None
        if forts is None and forts_path and os.path.isfile(forts_path):
            with open(forts_path, encoding="utf-8") as fh:
                forts = json.load(fh).get("forts") or []
        if forts:
            rows = []
            for f in forts:
                try:
                    lat, lng = float(f["lat"]), float(f["lng"])
                    cell = f.get("cell")
                    cell = int(cell) if cell else s2sphere.CellId.from_lat_lng(
                        s2sphere.LatLng.from_degrees(lat, lng)).parent(15).id()
                    rows.append((s64(cell), str(f["id"]), lat, lng,
                                 1 if f.get("kind") == "gym" else 0,
                                 str(f.get("name", ""))[:40] or None,
                                 str(f.get("image", ""))[:300] or None))
                except (KeyError, TypeError, ValueError):
                    continue
            forts = None
            db.executemany("INSERT INTO forts VALUES (?,?,?,?,?,?,?)", rows)
            n_forts = len(rows)
            n_gyms = sum(1 for r in rows if r[4])
            if rows:
                bbox = [min(r[2] for r in rows), min(r[3] for r in rows),
                        max(r[2] for r in rows), max(r[3] for r in rows)]
            rows = None
            db.execute("CREATE INDEX forts_cell ON forts(cell)")
        else:
            db.execute("CREATE INDEX forts_cell ON forts(cell)")

        n_cells, level, points = 0, 12, []
        if biomes_path and os.path.isfile(biomes_path):
            with open(biomes_path, encoding="utf-8") as fh:
                d = json.load(fh)
            level = int(d.get("cell_level", 12))
            db.executemany("INSERT INTO biome_cells VALUES (?,?)",
                           ((s64(k), str(v)) for k, v in (d.get("cells") or {}).items()))
            n_cells = db.execute("SELECT COUNT(*) FROM biome_cells").fetchone()[0]
            points = [[float(p["lat"]), float(p["lng"]), str(p["biome"])]
                      for p in (d.get("points") or [])]
            d = None

        db.executemany("INSERT INTO meta VALUES (?,?)", [
            ("name", name), ("region", region),
            ("fort_count", str(n_forts)), ("biome_count", str(n_cells)),
            ("biome_level", str(level)), ("terrain_points", json.dumps(points)),
            ("built", time.strftime("%Y-%m-%d %H:%M:%S")),
        ])
        db.commit()
        db.execute("VACUUM")
        db.close()
    except BaseException:
        try:
            db.close()
        except sqlite3.Error:
            pass
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise
    replace_file(tmp, out)
    _log(f"{os.path.basename(out)}: {n_forts:,} forts ({n_gyms:,} gyms), "
         f"{n_cells:,} biome cells, {os.path.getsize(out) / 1e6:.1f} MB "
         f"in {time.time() - t0:.0f}s")
    return {"forts": n_forts, "gyms": n_gyms, "biome_cells": n_cells, "bbox": bbox}


def rebuild_without(src, ids):
    """Replace pack `src` with a copy lacking the forts whose id is in `ids`
    (new tmp file + replace; the old file is never touched in place). Biome data
    and meta are carried over. Returns how many forts were dropped."""
    ids = {str(i) for i in ids}
    tmp = _fresh_tmp(src)
    db = sqlite3.connect(tmp, uri=True)       # uri=True so ATTACH accepts the URI
    try:
        db.executescript(_SCHEMA)
        db.execute("ATTACH DATABASE ? AS old",
                   (f"file:{pathname2url(src)}?mode=ro&immutable=1",))
        db.execute("CREATE TEMP TABLE drop_ids (id TEXT PRIMARY KEY)")
        db.executemany("INSERT OR IGNORE INTO drop_ids VALUES (?)", ((i,) for i in ids))
        db.execute("INSERT INTO forts SELECT * FROM old.forts "
                   "WHERE id NOT IN (SELECT id FROM drop_ids)")
        db.execute("CREATE INDEX forts_cell ON forts(cell)")
        db.execute("INSERT INTO biome_cells SELECT * FROM old.biome_cells")
        before = db.execute("SELECT COUNT(*) FROM old.forts").fetchone()[0]
        after = db.execute("SELECT COUNT(*) FROM forts").fetchone()[0]
        db.execute("INSERT INTO meta SELECT * FROM old.meta")
        db.execute("UPDATE meta SET value = ? WHERE key = 'fort_count'",
                   (str(after),))
        db.execute("UPDATE meta SET value = ? WHERE key = 'built'",
                   (time.strftime("%Y-%m-%d %H:%M:%S"),))
        db.commit()
        db.execute("DETACH DATABASE old")
        db.close()
    except BaseException:
        try:
            db.close()
        except sqlite3.Error:
            pass
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise
    replace_file(tmp, src)
    return before - after


def _trim_memory():
    """Hand freed JSON-sized heap back to the OS where the platform can."""
    import gc
    gc.collect()
    try:
        import ctypes
        ctypes.CDLL("libc.so.6").malloc_trim(0)
    except Exception:
        pass


def _drop_server_caches():
    for mod, fn in (("pois", "_drop_json_cache"), ("biomes", "_drop_json_cache")):
        try:
            m = __import__(mod)
            getattr(m, fn)()
        except Exception:
            pass
    _trim_memory()


def _check(pack, n_forts, n_cells):
    db = sqlite3.connect(f"file:{pack}?mode=ro&immutable=1", uri=True)
    try:
        f = db.execute("SELECT COUNT(*) FROM forts").fetchone()[0]
        c = db.execute("SELECT COUNT(*) FROM biome_cells").fetchone()[0]
    finally:
        db.close()
    if f != n_forts or c != n_cells:
        raise RuntimeError(f"pack check failed: {f}/{n_forts} forts, {c}/{n_cells} cells")


def _file_lock(wdir):
    """Cross-process guard (the server and a hand-run script). Returns the lock
    path if taken, None if another live migration holds it."""
    lp = os.path.join(wdir, ".migrate.lock")
    for _ in range(2):
        try:
            fd = os.open(lp, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, str(os.getpid()).encode())
            os.close(fd)
            return lp
        except FileExistsError:
            try:
                if time.time() - os.path.getmtime(lp) > _STALE_LOCK_S:
                    os.remove(lp)
                    continue
            except OSError:
                pass
            return None
    return None


def migrate_legacy():
    """Convert data/osm_forts.json and data/osm_biomes.json (whichever exist)
    into data/world/desktop-osm.sqlite, then rename them to *.json.converted.

    Safe to call any number of times and from several threads: a second caller
    waits for the first, then finds nothing left to do. Never raises -- on any
    failure the JSON files are left untouched, so the old JSON path in pois.py /
    biomes.py keeps working. Returns True if it converted something."""
    data = datadir.ensure()
    fj = os.path.join(data, "osm_forts.json")
    bj = os.path.join(data, "osm_biomes.json")
    with _mig_lock:
        have_f, have_b = os.path.isfile(fj), os.path.isfile(bj)
        if not (have_f or have_b):
            return False
        wdir = world_dir()
        lp = _file_lock(wdir)
        if lp is None:
            _log("another process is already converting the old OSM data")
            return False
        try:
            out = os.path.join(wdir, LEGACY_NAME)
            if os.path.exists(out):
                # an earlier migration already made the main pack (e.g. forts
                # only); this run's leftovers go into a pack of their own
                out = os.path.join(wdir, "desktop-osm-" +
                                   ("forts" if have_f else "biomes") + ".sqlite")
            _log(f"converting old OSM JSON ({'forts ' if have_f else ''}"
                 f"{'biomes' if have_b else ''}) -> {os.path.basename(out)}")
            res = build(out, fj if have_f else None, bj if have_b else None,
                        name="Desktop OSM data", region="desktop")
            try:
                _check(out, res["forts"], res["biome_cells"])
            except Exception:
                remove_file(out)
                raise
            for p in (fj, bj):
                if os.path.isfile(p):
                    os.replace(p, p + ".converted")
            _log("done; old JSON renamed to *.json.converted")
            ok = True
        except Exception as e:
            _log(f"conversion FAILED, keeping the JSON files: {type(e).__name__}: {e}")
            ok = False
        finally:
            try:
                os.remove(lp)
            except OSError:
                pass
        if ok:
            _drop_server_caches()
        return ok
