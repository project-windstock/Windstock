"""
splash_screen.py -- the Windstock splash instead of the white Niantic one (2026-10-31).

Game: pokemon_splash in globalgamemanagers (576x1024 RGBA32, stored bottom-up; iOS in the
.assets.resS, Android inside the .assets), Android's assets/bin/Data/splash.png and the iOS
guest's LaunchImage / LaunchScreen PNGs. All are overwritten at their own size, so no asset
file is re-saved by UnityPy and running twice is harmless.

Launcher: `python3 splash_screen.py launcher` writes the iOS asset catalog images and the
Android logo. THEME switches every picture (blue = the app icon; plum = the Gengar loading screen,
loading_screen.PLUM). Changing it also needs the launcher's own colours changed:
LaunchScreen.storyboard, SceneDelegate.swift and Android's drawable/splash.xml.
"""
import glob
import json
import os
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.join(HERE, "..", "..")
LOGO = os.path.join(HERE, "..", "mods", "loading-screen", "windstock_logo_clean.png")

THEMES = {"plum": ((20, 8, 34), (58, 24, 92)), "blue": ((1, 48, 130), (16, 92, 200))}
THEME = "blue"
TEX_W, TEX_H = 576, 1024
CREDIT = ("Unofficial fan project.", "Not affiliated with Niantic or The Pokémon Company.")


def background(w, h):
    edge, glow = THEMES[THEME]
    y, x = np.mgrid[0:h, 0:w]
    d = np.clip(np.hypot((x - w / 2) / w, (y - h * .44) / h) / .62, 0, 1)[..., None] ** 1.4
    return Image.fromarray((np.array(glow) * (1 - d) + np.array(edge) * d).astype("uint8")).convert("RGBA")


def render(w, h, credit=True):
    """The splash at any size: the logo keeps its shape and is sized off the short side."""
    im = background(w, h)
    if min(w, h) < 64:                # the stock 1x1 LaunchScreen-iPhoneLandscape.png placeholder
        return im
    logo = Image.open(LOGO).convert("RGBA")
    lw = int(min(w, h * .6) * .62)
    logo = logo.resize((lw, lw * logo.height // logo.width), Image.LANCZOS)
    im.alpha_composite(logo, ((w - lw) // 2, int(h * .44) - logo.height // 2))
    if credit:
        d = ImageDraw.Draw(im)
        f = ImageFont.truetype("/System/Library/Fonts/Avenir Next.ttc", max(10, int(min(w, h * .6) * .026)), index=5)
        for i, line in enumerate(CREDIT):
            d.text((w / 2, h * .93 + i * f.size * 1.5), line, font=f, fill=(255, 255, 255, 150), anchor="mm")
    return im


def texture_bytes():
    return render(TEX_W, TEX_H).transpose(Image.FLIP_TOP_BOTTOM).tobytes()


def patch_app(app):
    """iOS: the texture's .resS is exactly its raw pixels, and the launch PNGs."""
    res = os.path.join(app, "Data", "globalgamemanagers.assets.resS")
    raw = texture_bytes()
    assert os.path.getsize(res) == len(raw), "pokemon_splash isn't the only thing in the .resS"
    with open(res, "wb") as fh:
        fh.write(raw)
    pngs = glob.glob(os.path.join(app, "LaunchImage*.png")) + glob.glob(os.path.join(app, "LaunchScreen-*.png"))
    for p in pngs:
        with Image.open(p) as old:
            size = old.size
        render(*size).convert("RGB").save(p)
    print(f"splash: texture + {len(pngs)} launch images")


def patch_gg(gg_path, stock_raw):
    """Android: same-size swap of the raw pixels inside the joined globalgamemanagers.assets."""
    data = open(gg_path, "rb").read()
    at = data.find(stock_raw)
    assert at >= 0 and data.find(stock_raw, at + 1) < 0, "pokemon_splash pixels not found exactly once"
    return data[:at] + texture_bytes() + data[at + len(stock_raw):]


def stock_pixels(gg_path):
    import unitypy_fix  # noqa: F401
    import UnityPy
    for o in UnityPy.load(gg_path).objects:
        if o.type.name == "Texture2D" and o.read().m_Name == "pokemon_splash":
            return bytes(o.read().image_data)
    raise SystemExit("no pokemon_splash in " + gg_path)


def splash_png():
    import io
    out = io.BytesIO()
    render(TEX_W, TEX_H).convert("RGB").save(out, "PNG")
    return out.getvalue()


def _imageset(name, im):
    d = os.path.join(REPO, "ios-launcher", "WindstockLauncher", "Resources", "Assets.xcassets", name + ".imageset")
    os.makedirs(d, exist_ok=True)
    im.save(os.path.join(d, name + ".png"), optimize=True)
    json.dump({"images": [{"filename": name + ".png", "idiom": "universal", "scale": "3x"}],
               "info": {"author": "xcode", "version": 1}}, open(os.path.join(d, "Contents.json"), "w"), indent=2)


def write_launcher():
    logo = Image.open(LOGO).convert("RGBA")
    _imageset("SplashLogo", logo.resize((780, 780 * logo.height // logo.width), Image.LANCZOS))
    _imageset("SplashBackground", background(1170, 2532).convert("RGB"))
    d = os.path.join(REPO, "android-launcher", "app", "src", "main", "res", "drawable-xxhdpi")
    os.makedirs(d, exist_ok=True)
    logo.resize((720, 720 * logo.height // logo.width), Image.LANCZOS).save(os.path.join(d, "splash_logo.png"), optimize=True)
    print("launcher splash images written")


if __name__ == "__main__":
    if sys.argv[1:] == ["launcher"]:
        write_launcher()
    else:
        raise SystemExit(__doc__)
