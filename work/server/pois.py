"""
OSM-sourced PokeStops / Gyms.

Reads the OSM forts from the SQLite world packs in data/world (worlddb.py), one
indexed lookup per level-15 cell. A legacy data/osm_forts.json, if one is still
there, is converted into a pack on start (worldbuild.migrate_legacy) and only
read directly while that conversion has not happened. Hands the map builder real businesses/parks/churches/etc. as forts. Because
they sit on actual buildings they are off the road and close enough to spin --
unlike the procedural cell-centre forts, which can land in the middle of a road.

Same shape as places.forts: {id, lat, lng, kind: "stop"|"gym", name, image},
plus "park": True on the ones that are parks (see is_park).

Which forts are gyms is decided HERE, per level-15 cell, not by the importer:
each cell gets one gym per gyms.stops_per_gym stops, parks first -- the real game
puts its gyms in parks. Doing it at read time means the packs follow the setting without being rebuilt.
A pack added, replaced or removed (poidownload) is picked up on the next map
request, no restart.
"""
import hashlib
import json
import os
import re
import threading

import datadir

POIS_FILE = os.path.join(datadir.ensure(), "osm_forts.json")

_lock = threading.RLock()
_cache = {"mtime": None, "forts": [], "by_cell": None, "view": None}

# ---- parks -------------------------------------------------------------------
# The fort files keep a name but not the OSM tags, so a park is recognised by its
# name. Tuned on the 1.1M-fort US file: ~20k parks, campgrounds, trails and
# nature areas, without catching "Park Ave Dental", "Olive Garden" or
# "The Park at Riverside" apartments.
_PARK_END = re.compile(
    r"\b(park|parque|parc|playground|arboretum|preserve|reserve|green|commons?|"
    r"meadows?|woods|forest|greenway|trailhead|trail|campground|"
    r"recreation (?:area|ground)|picnic area|wildlife area|nature (?:center|centre)|"
    r"(?:community|botanical|public|rose|memorial|japanese|sculpture) gardens?)\s*$",
    re.I)
_PARK_ANY = re.compile(
    r"\b(?:state|county|city|national|regional|memorial|community|neighbou?rhood|"
    r"municipal|dog|skate|water|linear) park\b|"
    r"\b(?:park|playground)\b.*\b(?:entrance|pavilion|shelter|playground|pond|lake|"
    r"trailhead|picnic|boat (?:launch|ramp)|overlook|trail|loop|fields?|courts?|"
    r"splash pad|bandstand|gazebo|campground)\b", re.I)
_NOT_PARK = re.compile(
    r"\b(?:apartments?|apts|apartment|dental|dentist|pharmacy|clinic|hotel|motel|inn|"
    r"bank|salon|school|elementary|academy|market|grocery|liquor|auto|motors|plaza|"
    r"mall|office|offices|realty|insurance|condos?|villas?|townhomes|senior|"
    r"hospital|medical|restaurant|cafe|bar|pizza|grill|diner|deli|shop|store|tire|"
    r"garage|storage|homes|estates|lodge|suites|mobile|r\.?v\.?|golf|cemetery|"
    r"funeral|industrial|business|corporate|tech|research|trailer|residences?|"
    r"living|the park at|on the park|at the park)\b", re.I)


def is_park(name):
    """True if a fort's name reads as a park / green space."""
    if not name or _NOT_PARK.search(name):
        return False
    return bool(_PARK_END.search(name) or _PARK_ANY.search(name))


def _in_park(f):
    """Inside a real park outline where park packs cover the map (parks.py),
    else the guess from the name."""
    try:
        import parks
        lat, lng = float(f["lat"]), float(f["lng"])
        if parks.covered(lat, lng):
            return parks.park_at(lat, lng) is not None
    except Exception:
        pass
    return is_park(f.get("name", ""))


def _parks_key():
    """Changes when a park pack is added or replaced: the park flags (and the
    gyms that follow them) are re-worked out cell by cell."""
    try:
        import parks
        return tuple((p, os.path.getmtime(p)) for p in parks.paths())
    except Exception:
        return ()


def _h(s):
    return int(hashlib.md5(str(s).encode()).hexdigest()[:12], 16)


def _stops_per_gym():
    try:
        import settings as _cfg
        return max(1, int(_cfg.get("gyms", "stops_per_gym", cast=int)))
    except Exception:
        return 5


def _density():
    """(max forts per level-15 cell, at most one per level-17 cell?).

    Defaults are hard-coded too, so a settings.py without these keys still works."""
    cap, one = 10, True
    try:
        import settings as _cfg
        cap = int(_cfg.get("pokestops", "osm_max_per_cell", cast=int))
        one = bool(_cfg.get("pokestops", "osm_one_per_l17", cast=bool))
    except Exception:
        pass
    return cap, one


def _thin(out, cap, one_per_l17):
    """Drop forts until the cell is as dense as the real game, keeping the best.

    OSM in a European city centre tags every shop, office and doctor: Vienna has
    up to 228 named places in one ~300m cell (the whole US file peaks at 47), so
    a map refresh shipped 1,800 forts and the 2016 client froze on the catch
    screen. The real game allowed one fort per level-17 cell (~70m). Parks and
    landmarks win, then a stable hash, so the same places stay from day to day."""
    rank = sorted(out, key=lambda g: (not g["park"], g.get("kind") != "gym",
                                      _h(("keep", g["id"]))))
    if one_per_l17:
        try:
            import s2sphere
            seen, kept = set(), []
            for g in rank:
                c = s2sphere.CellId.from_lat_lng(
                    s2sphere.LatLng.from_degrees(g["lat"], g["lng"])).parent(17).id()
                if c not in seen:
                    seen.add(c)
                    kept.append(g)
            rank = kept
        except ImportError:
            pass
    if cap > 0:
        rank = rank[:cap]
    keep = {g["id"] for g in rank}
    return [g for g in out if g["id"] in keep]


def rebalance(cell_id, bucket, stops_per_gym=None, density=None):
    """The forts of ONE level-15 cell as copies with "kind" and "park" set.

    First thinned to the real game's density (_thin). Then one fort in every
    (stops_per_gym + 1) is a gym; the fractional remainder is
    a stable per-cell coin flip, so a 3-fort cell has a gym half the time and the
    whole map lands on the ratio. Parks get the gym first, then forts the
    importer already made gyms (landmarks), then a stable hash -- so the same
    places stay gyms from one day to the next."""
    if not bucket:
        return bucket
    per = stops_per_gym or _stops_per_gym()
    cap, one = density or _density()
    out = []
    for f in sorted(bucket, key=lambda x: x["id"]):
        g = dict(f)
        g["park"] = is_park(g.get("name", ""))
        out.append(g)
    out = _thin(out, cap, one)
    whole, rem = divmod(len(out), per + 1)
    want = whole + (1 if (_h(("gymcell", cell_id)) % (per + 1)) < rem else 0)
    rank = sorted(out, key=lambda g: (not g["park"], g.get("kind") != "gym",
                                      _h(("gym", g["id"]))))
    gyms = {g["id"] for g in rank[:want]}
    for g in out:
        g["kind"] = "gym" if g["id"] in gyms else "stop"
        # Which stops exist and which are gyms stay on the NAME rule above, so
        # park outlines never move a live gym (and its defenders). The flag
        # itself -- park spawn points, nest list -- follows the real outline.
        g["park"] = _in_park(g)
    return out


class _Balanced:
    """A {cell_id: [forts]} view that rebalances each cell the first time it is
    asked for. Doing all 1.1M forts up front cost ~15 s; a map request only
    ever touches a handful of cells."""

    def __init__(self, inner, per, density=None):
        self._inner, self._per, self._memo = inner, per, {}
        self._density = density or _density()

    def get(self, cell_id, default=None):
        hit = self._memo.get(cell_id)
        if hit is None:
            hit = rebalance(cell_id, self._inner.get(cell_id) or [], self._per,
                            self._density)
            if len(self._memo) > 20000:
                self._memo.clear()
            self._memo[cell_id] = hit
        return hit if hit else default

    def __bool__(self):
        return bool(self._inner)


_db_view = {"key": None, "view": None}


def _use_db():
    """A legacy JSON file still wins while it exists (migrate_legacy converts it
    into a pack and renames it, so this is a short-lived state). Otherwise the
    cell-indexed world packs answer per cell instead of holding 1.1M forts in
    RAM -- and the moment the JSON is gone its in-memory copy is dropped."""
    if os.path.exists(POIS_FILE):
        return False
    _drop_json_cache()
    import worlddb
    return worlddb.path() is not None


def _drop_json_cache():
    """Free the JSON-sourced forts / by_cell index / balanced view once the file
    has been converted away, so the RAM really goes back (the cache is otherwise
    kept until the next _refresh, which never comes without a file)."""
    if _cache["mtime"] is None and _cache["by_cell"] is None and not _cache["forts"]:
        return
    with _lock:
        _cache["mtime"], _cache["forts"] = None, []
        _cache["by_cell"], _cache["view"] = None, None
    import gc
    gc.collect()


def forts():
    """Every OSM fort, or [] if there's no data yet. With a legacy JSON: cheap,
    only re-reads the file when its mtime changes.

    With packs this materialises the whole table -- ~1 GB -- so
    nothing on a hot path may call it. Use forts_by_cell() or near()."""
    if _use_db():
        import worlddb
        return worlddb.all_forts()
    with _lock:
        return list(_refresh())


def _refresh():
    """Re-read POIS_FILE if its mtime changed; the cached list itself (caller
    holds _lock, must not modify it). forts() copies it for outside callers --
    forts_by_cell used to go through forts() too, copying a 1.2M-item list on
    every map request (~10 ms of a ~20 ms GET_MAP_OBJECTS)."""
    try:
        m = os.path.getmtime(POIS_FILE)
    except OSError:
        if _cache["mtime"] is not None:
            _cache["mtime"], _cache["forts"], _cache["by_cell"] = None, [], None
        return _cache["forts"]
    if _cache["mtime"] != m:
        out = []
        try:
            with open(POIS_FILE, "r", encoding="utf-8") as fh:
                d = json.load(fh)
            for f in (d.get("forts") or []):
                try:
                    out.append({
                        "id": str(f["id"]),
                        "lat": float(f["lat"]), "lng": float(f["lng"]),
                        "kind": "gym" if f.get("kind") == "gym" else "stop",
                        "name": str(f.get("name", ""))[:40],
                        "image": str(f.get("image", ""))[:300],
                        # level-15 S2 cell, precomputed by the grab tools; "" if an
                        # older file didn't store it (forts_by_cell fills it in then).
                        "cell": str(f.get("cell", "")),
                    })
                except (KeyError, TypeError, ValueError):
                    continue
        except (OSError, ValueError):
            out = []
        _cache["mtime"], _cache["forts"], _cache["by_cell"] = m, out, None
    return _cache["forts"]


def _freeze():
    """Move everything alive now out of the cyclic GC's reach. 1.2M fort dicts
    are ~1M tracked objects; every full collection walked all of them with the
    GIL held -- 130-500 ms in which no player's request moved. They never form
    cycles, so refcounting still frees them when the file is reloaded."""
    import gc
    gc.collect()
    gc.freeze()


def forts_by_cell():
    """Every OSM fort grouped by its level-15 S2 cell id (int), built once per file
    change and cached. Lets the map builder pull just the cells it needs with a dict
    lookup instead of walking every fort on each request -- the difference between
    a few thousand and several million forts staying instant.

    Uses the "cell" precomputed by the grab tools; for an older file without it, the
    ids are computed here once and cached (still O(N) once, not per request).

    With world packs instead of the JSON, returns a lazy stand-in whose .get()
    is one indexed query -- the only way callers use this."""
    if _use_db():
        import worlddb
        key = (tuple((p, worlddb._mtime(p)) for p in worlddb.paths()),
               _stops_per_gym(), _density(), _parks_key())
        with _lock:
            if _db_view["key"] != key:
                _db_view["key"] = key
                _db_view["view"] = _Balanced(worlddb.CellIndex(), key[1], key[2])
            return _db_view["view"]
    with _lock:
        _refresh()                                  # re-read if the file changed (no copy)
        per, dens = _stops_per_gym(), _density()
        if _cache["by_cell"] is None:
            idx = {}
            need_s2 = [f for f in _cache["forts"] if not f.get("cell")]
            if need_s2:
                try:
                    import s2sphere
                    for f in need_s2:
                        try:
                            f["cell"] = str(s2sphere.CellId.from_lat_lng(
                                s2sphere.LatLng.from_degrees(
                                    f["lat"], f["lng"])).parent(15).id())
                        except Exception:
                            f["cell"] = ""
                except ImportError:
                    pass
            for f in _cache["forts"]:
                c = f.get("cell")
                if not c:
                    continue
                try:
                    idx.setdefault(int(c), []).append(f)
                except ValueError:
                    continue
            _cache["by_cell"] = idx
            _freeze()
        pk = _parks_key()
        if _cache["view"] is None or _cache["view"]._inner is not _cache["by_cell"] \
                or _cache["view"]._per != per or _cache["view"]._density != dens \
                or getattr(_cache["view"], "_parks", None) != pk:
            _cache["view"] = _Balanced(_cache["by_cell"], per, dens)
            _cache["view"]._parks = pk
        return _cache["view"]


def fort_count_under(cell_id):
    """Raw (unthinned) fort count inside an S2 cell above level 15 -- how built-up
    a place is. biomes.py uses it to tell a downtown from a park."""
    if _use_db():
        import worlddb
        return worlddb.fort_count_under(cell_id)
    import s2sphere
    forts_by_cell()                                 # build the raw index once
    with _lock:
        idx = _cache["by_cell"] or {}
        c = s2sphere.CellId(int(cell_id))
        it, end, n = c.child_begin(15), c.child_end(15), 0
        while it != end:
            n += len(idx.get(it.id()) or ())
            it = it.next()
        return n


def near(lat, lng):
    """Forts in the level-15 cell containing (lat, lng) and its eight
    neighbours -- a ~1.5 km square, plenty for "the closest place within
    250 m". Replaces walking every fort in the file, which was a 1.1M-item
    linear scan on the desktop and a 1 GB load on the phone."""
    try:
        import s2sphere
        cell = s2sphere.CellId.from_lat_lng(
            s2sphere.LatLng.from_degrees(lat, lng)).parent(15)
        ids = [cell.id()] + [n.id() for n in cell.get_all_neighbors(15)]
    except Exception:
        return []
    idx = forts_by_cell()
    out = []
    for cid in ids:
        out.extend(idx.get(cid) or [])
    return out
