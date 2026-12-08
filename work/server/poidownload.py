"""
Country / US-state PokeStop+Gym downloads for the World Manager.

Each entry is a Geofabrik region (https://download.geofabrik.de/). Downloading one
pulls that region's `.osm.pbf`, parses real POIs with osmium, and writes them as
their own SQLite world pack, `data/world/<region with / -> _>.sqlite` (worlddb.py)
-- so a region goes playable on the next map request, no restart, and the server
never holds the forts in RAM. Removing a region deletes its pack. The seeded US
import lives in the legacy `desktop-osm.sqlite` (converted from the old
osm_forts.json by worldbuild.migrate_legacy); removing "north-america/us" rebuilds
that pack without the US ids.

The actual download+parse lives in fetch_pois_pbf (osmium); it is imported lazily so
this module loads even where osmium is missing (the page still renders; a download
then reports the error instead of crashing the server).
"""
import json
import os
import threading

import datadir
import worlddb
import worldbuild

DATA = datadir.ensure()
FORTS_FILE = os.path.join(DATA, "osm_forts.json")   # legacy; see worldbuild
LEDGER = os.path.join(DATA, "populated_regions.json")

# Country -> Geofabrik region. Add more from https://download.geofabrik.de/ anytime.
COUNTRIES = {
    "United States": "north-america/us",   # -> its own states sub-page
    "Canada": "north-america/canada", "Mexico": "north-america/mexico",
    "Great Britain": "europe/great-britain", "Ireland": "europe/ireland",
    "Germany": "europe/germany", "France": "europe/france", "Spain": "europe/spain",
    "Portugal": "europe/portugal", "Italy": "europe/italy",
    "Netherlands": "europe/netherlands", "Belgium": "europe/belgium",
    "Luxembourg": "europe/luxembourg", "Switzerland": "europe/switzerland",
    "Austria": "europe/austria", "Denmark": "europe/denmark",
    "Norway": "europe/norway", "Sweden": "europe/sweden", "Finland": "europe/finland",
    "Iceland": "europe/iceland", "Poland": "europe/poland",
    "Czechia": "europe/czech-republic", "Slovakia": "europe/slovakia",
    "Hungary": "europe/hungary", "Slovenia": "europe/slovenia",
    "Croatia": "europe/croatia", "Romania": "europe/romania",
    "Bulgaria": "europe/bulgaria", "Greece": "europe/greece",
    "Ukraine": "europe/ukraine", "Estonia": "europe/estonia",
    "Latvia": "europe/latvia", "Lithuania": "europe/lithuania",
    "Brazil": "south-america/brazil", "Argentina": "south-america/argentina",
    "Japan": "asia/japan", "South Korea": "asia/south-korea", "India": "asia/india",
    "Malaysia, Singapore & Brunei": "asia/malaysia-singapore-brunei",
    "Australia": "australia-oceania/australia",
    "New Zealand": "australia-oceania/new-zealand",
    "South Africa": "africa/south-africa",
}

# The US is offered per-state (the whole-country extract is enormous). Slugs are the
# Geofabrik ones under north-america/us/.
_US = [
    "Alabama", "Alaska", "Arizona", "Arkansas", "California", "Colorado",
    "Connecticut", "Delaware", "District of Columbia", "Florida", "Georgia",
    "Hawaii", "Idaho", "Illinois", "Indiana", "Iowa", "Kansas", "Kentucky",
    "Louisiana", "Maine", "Maryland", "Massachusetts", "Michigan", "Minnesota",
    "Mississippi", "Missouri", "Montana", "Nebraska", "Nevada", "New Hampshire",
    "New Jersey", "New Mexico", "New York", "North Carolina", "North Dakota",
    "Ohio", "Oklahoma", "Oregon", "Pennsylvania", "Puerto Rico", "Rhode Island",
    "South Carolina", "South Dakota", "Tennessee", "Texas", "Utah", "Vermont",
    "Virginia", "Washington", "West Virginia", "Wisconsin", "Wyoming",
]
US_STATES = {name: "north-america/us/" + name.lower().replace(" ", "-")
             for name in _US}

# Same URL fetch_pois_pbf pulls (kept here so the pages don't import osmium).
PBF_URL = "https://download.geofabrik.de/{}-latest.osm.pbf"


def pbf_url(region):
    """Direct link to a region's raw OpenStreetMap extract."""
    return PBF_URL.format(region)

_lock = threading.Lock()
BUSY = {}                 # region -> status string while a populate runs
ERRORS = {}               # region -> last error message


def _legacy_pack():
    return os.path.join(worldbuild.world_dir(), worldbuild.LEGACY_NAME)


def _count_forts():
    """Forts across every installed pack (cheap: pack meta is cached by mtime).
    Packs can overlap at borders, so this is an upper bound of distinct forts."""
    try:
        return sum(p["forts"] for p in worlddb.packs())
    except Exception:
        return 0


def _load_ledger():
    try:
        with open(LEDGER, encoding="utf-8") as fh:
            return set(json.load(fh).get("done", []))
    except (OSError, ValueError):
        # A big legacy import (the converted osm_forts.json, or the JSON itself
        # if conversion has not happened yet) is the seeded US import.
        seed = ["north-america/us"] if _legacy_forts() > 100000 else []
        _save_ledger(set(seed))
        return set(seed)


def _legacy_forts():
    for p in worlddb.packs():
        if os.path.basename(p["path"]) == worldbuild.LEGACY_NAME:
            return p["forts"]
    try:                       # not converted yet: ~150 bytes per fort in the file
        return os.path.getsize(FORTS_FILE) // 150
    except OSError:
        return 0


def _save_ledger(done):
    os.makedirs(DATA, exist_ok=True)
    tmp = LEDGER + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump({"done": sorted(done)}, fh, indent=1)
    os.replace(tmp, LEDGER)


def _do_populate(name, region):
    """Download + parse a region and write its forts as its own world pack."""
    try:
        import fetch_pois_pbf as pf   # lazy: pulls in osmium only when used
        with _lock:
            BUSY[region] = "downloading extract…"
        path = pf._download(region)
        with _lock:
            BUSY[region] = "parsing POIs (a few minutes)…"
        forts, scanned = pf._extract(path)
        with _lock:
            BUSY[region] = "writing world pack…"
        _write_region(name, region, forts, scanned)
    except Exception as e:
        with _lock:
            BUSY.pop(region, None)
            ERRORS[region] = f"{type(e).__name__}: {e}"
        print(f"[downloads] {name} FAILED: {e}", flush=True)


def _write_region(name, region, forts, scanned=0):
    """Pack the region's forts (tmp + os.replace inside worldbuild.build) and
    record it in the ledger. Split out of _do_populate so it can be tested
    without osmium or a download."""
    worldbuild.migrate_legacy()      # no-op unless an old JSON is still around
    out = worldbuild.pack_path(region)
    res = worldbuild.build(out, name=name, region=region, forts=forts)
    with _lock:
        done = _load_ledger()
        done.add(region)
        _save_ledger(done)
        BUSY.pop(region, None)
        ERRORS.pop(region, None)
    # worlddb.paths() re-scans the folder and pois keys its view on the pack
    # mtimes, so the live server serves the new pack on the next map request.
    print(f"[downloads] {name}: {res['forts']:,} forts ({scanned:,} scanned) -> "
          f"{os.path.basename(out)}, {_count_forts():,} total", flush=True)
    return res


def start(name, region):
    """Kick off a download in the background. No-op if it's already running."""
    with _lock:
        if region in BUSY:
            return False
        BUSY[region] = "starting…"
    threading.Thread(target=_do_populate, args=(name, region), daemon=True).start()
    return True


def _do_remove(name, region):
    """Undo a region: delete its pack.

    A region downloaded here has its own pack, so removing it is just deleting
    that file -- no re-parse. A region whose forts live in the legacy
    desktop-osm.sqlite (the seeded US import) is re-parsed from the cached
    extract to get its fort ids, which are subtracted by rebuilding that pack into
    a new file. Fort ids are deterministic from OSM, so a neighbour's forts stay
    even where extracts overlap at a border.
    """
    try:
        removed = _remove_region(name, region)
        print(f"[downloads] {name}: -{removed:,} forts -> {_count_forts():,} total",
              flush=True)
    except Exception as e:
        with _lock:
            BUSY.pop(region, None)
            ERRORS[region] = f"{type(e).__name__}: {e}"
        print(f"[downloads] remove {name} FAILED: {e}", flush=True)


def _remove_region(name, region, forts_for_ids=None):
    """Returns the number of forts removed. `forts_for_ids` (a callable giving the
    region's fort list) replaces the download+parse, for tests."""
    worldbuild.migrate_legacy()
    own = worldbuild.pack_path(region)
    removed = 0
    if os.path.exists(own):
        with _lock:
            BUSY[region] = "deleting world pack…"
        removed = next((p["forts"] for p in worlddb.packs()
                        if os.path.realpath(p["path"]) == os.path.realpath(own)), 0)
        worldbuild.remove_file(own)
    else:
        legacy = _legacy_pack()
        if os.path.exists(legacy):
            with _lock:
                BUSY[region] = "finding this region's forts…"
            if forts_for_ids is not None:
                forts = forts_for_ids()
            else:
                import fetch_pois_pbf as pf
                forts, _ = pf._extract(pf._download(region))   # cached
            with _lock:
                BUSY[region] = "rewriting the desktop pack…"
            removed = worldbuild.rebuild_without(legacy, {f["id"] for f in forts})
    with _lock:
        done = _load_ledger()
        done.discard(region)
        _save_ledger(done)
        BUSY.pop(region, None)
        ERRORS.pop(region, None)
    return removed


def remove(name, region):
    """Kick off a region removal in the background. No-op if busy."""
    with _lock:
        if region in BUSY:
            return False
        BUSY[region] = "starting…"
    threading.Thread(target=_do_remove, args=(name, region), daemon=True).start()
    return True


def status():
    with _lock:
        return {
            "done": sorted(_load_ledger()),
            "busy": dict(BUSY),
            "errors": dict(ERRORS),
            "forts": _count_forts(),
        }
