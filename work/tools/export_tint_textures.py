"""
Export the game's ground / sky / catch-backdrop pictures for the weather tint (tweak v200).

The tweak repaints these per weather and swaps them onto the game's materials. The originals
are not readable on the GPU, so the tweak starts from these copies, shipped in the app as
windstock_tint_*.png (embed_guest.sh copies work/mods/ios-tweak-035/night/windstock_tint_*).

Run:  python3 export_tint_textures.py [<game Data dir>]
      (default: ios-launcher/Staging/Guest/game/Data, the staged 0.35 game)
"""
import os
import sys

import UnityPy

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
DATA = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "ios-launcher", "Staging", "Guest", "game", "Data")
OUT = os.path.join(ROOT, "work", "mods", "ios-tweak-035", "night")

# game texture -> (our name, size the tweak paints it at)
WANT = {
    "GroundRamp":                 ("windstock_tint_ground_ramp", (256, 4)),
    "GroundTexture":              ("windstock_tint_ground_tex", (256, 256)),
    "ParkRamp":                   ("windstock_tint_park_ramp", (256, 4)),
    "ParkTexture":                ("windstock_tint_park_tex", (128, 128)),
    "SkyDay":                     ("windstock_tint_sky_day", (1024, 1024)),
    "Parkscene_Background":       ("windstock_tint_catch_day", (1024, 1024)),
    "Parkscene_Background_Night": ("windstock_tint_catch_night", (1024, 1024)),
}


def main():
    env = UnityPy.load(os.path.join(DATA, "sharedassets0.assets"))
    done = set()
    for o in env.objects:
        if o.type.name != "Texture2D":
            continue
        t = o.read()
        if t.m_Name not in WANT or t.m_Name in done:
            continue
        name, size = WANT[t.m_Name]
        img = t.image.convert("RGBA")
        if img.size != size:
            img = img.resize(size, 1)          # LANCZOS
        path = os.path.join(OUT, name + ".png")
        img.save(path, optimize=True)
        done.add(t.m_Name)
        print(f"{t.m_Name} {t.m_Width}x{t.m_Height} -> {os.path.relpath(path, ROOT)} {size[0]}x{size[1]}")
    missing = set(WANT) - done
    if missing:
        raise SystemExit("not found: " + ", ".join(sorted(missing)))


if __name__ == "__main__":
    main()
