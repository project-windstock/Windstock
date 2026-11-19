"""
Build park-outline packs (fetch_parks.py) for every region the VPS serves.

Downloads each Geofabrik extract with the Region app's downloader (big
countries one sub-region at a time), rasterises its parks, deletes the .pbf and
moves on. Resumable: finished parts are recorded in the pack-in-progress, and
a finished region's pack is skipped.

Output: tools/_packs/parks/parks_<region>.sqlite -> server data/parks/ on the VPS.

Usage:  python3 build_parks.py [slug ...]      (default: every live region)
"""
import json
import os
import sys
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import region_app as ra        # noqa: E402  (downloader + sub-region split)
import fetch_parks as fp       # noqa: E402

OUT = os.path.join(ra.PACKS, "parks")
REGIONS = ["europe/austria", "europe/bulgaria",
           "europe/poland", "asia/south-korea", "asia/malaysia-singapore-brunei",
           "asia/japan", "asia/india", "north-america/us"]
NAMES = {"north-america/us": "United States", "europe/austria": "Austria",
         "europe/bulgaria": "Bulgaria", "north-america/us/district-of-columbia": "DC"}


def log(m):
    print(time.strftime("%H:%M:%S ") + m, flush=True)


def download(part):
    """The extract via curl: resumes (-C -), retries, and gives up on a stall
    (<10 KB/s for 2 min) instead of hanging forever like a dead urllib thread.
    Checked against Geofabrik's md5."""
    import subprocess
    os.makedirs(ra.CACHE, exist_ok=True)
    path = os.path.join(ra.CACHE, part.replace("/", "_") + ".osm.pbf")
    url, size = ra._head(part)
    want = subprocess.run(["curl", "-sSfL", "--max-time", "60", url + ".md5"],
                          capture_output=True, text=True, check=True).stdout.split()[0]
    log(f"{part}: downloading {size / 1e6:,.0f} MB")
    for attempt in range(30):
        if os.path.exists(path) and os.path.getsize(path) >= size:
            break
        subprocess.run(["curl", "-sSfL", "-C", "-", "--retry", "5", "--retry-delay", "10",
                        "--speed-limit", "10000", "--speed-time", "120",
                        "--connect-timeout", "30", "-o", path, url])
        if not (os.path.exists(path) and os.path.getsize(path) >= size):
            time.sleep(min(300, 15 * (attempt + 1)))
    if ra._md5(path) != want:
        os.remove(path)
        raise RuntimeError(f"{part}: md5 mismatch")
    return path


def _parts_for(slug):
    """Like ra._parts, but the US is split by its 52 states/territories from
    poidownload.US_STATES -- Geofabrik's index has no "us" parent entry, so
    ra._children("north-america/us") returns [] and ra._parts falls back to
    ONE 12 GB extract (disk on this Mac has only ~13-18 GB free)."""
    if slug == "north-america/us":
        import poidownload as pd
        out = []
        for s in sorted(set(pd.US_STATES.values())):
            out.extend(ra._parts(s))
        return out
    return ra._parts(slug)


def build(slug):
    os.makedirs(OUT, exist_ok=True)
    out = os.path.join(OUT, "parks_" + ra.pack_name(slug))
    if os.path.exists(out):
        log(f"{slug}: done already ({out})")
        return out
    tmp = out + ".partial"
    db = fp.open_pack(tmp)
    row = db.execute("SELECT value FROM meta WHERE key = 'parts_done'").fetchone()
    done = set(json.loads(row[0])) if row else set()
    parts = _parts_for(slug)
    log(f"{slug}: {len(parts)} part(s), {len(done)} done before")
    for i, part in enumerate(parts, 1):
        if part in done:
            continue
        t0 = time.time()
        pbf = download(part)
        try:
            got = fp.compute(pbf, log=lambda m: print(m, flush=True))
            fp.add(db, got, fp._bbox(pbf))
        finally:
            os.remove(pbf)
        done.add(part)
        db.execute("INSERT OR REPLACE INTO meta VALUES ('parts_done', ?)",
                   (json.dumps(sorted(done)),))
        db.commit()
        log(f"{part}: {len(got):,} parks ({i}/{len(parts)}, {time.time() - t0:.0f}s)")
    db.execute("DELETE FROM meta WHERE key = 'parts_done'")
    n_p, n_c = fp.finish(db, slug, NAMES.get(slug) or ra.NAMES.get(slug, slug))
    os.replace(tmp, out)
    log(f"{slug}: PACK {n_p:,} parks, {n_c:,} cells, {os.path.getsize(out) / 1e6:.1f} MB")
    return out


def main():
    slugs = sys.argv[1:] or REGIONS
    for slug in slugs:
        # Network drops (Wi-Fi, sleep) are the usual failure: keep retrying for
        # a couple of hours -- finished parts are kept, so a retry resumes.
        for attempt in range(40):
            try:
                build(slug)
                break
            except Exception:
                log(f"{slug}: FAILED (attempt {attempt + 1})\n" + traceback.format_exc())
                time.sleep(min(600, 30 * (attempt + 1)))
    log("ALL DONE")


if __name__ == "__main__":
    main()
