"""Windstock look for the 0.67 iOS game's Unity data (sharedassets0 + resources.assets "general").

    python3 work/tools/patch_branding067.py <game067 dir (the one holding Data/)>

1. Lure icon: the PokeStop screen's disk pill (PokestopSpinnerInteractionGui/.../DiskIcon1) is a
   tinted box_round_64px with a WHITE glyph (Texture2D "TroyKeyVector", 128x128). When the pill is
   white the icon vanishes, so the glyph gets a dark-pink outline + soft shadow (white stays white
   on the pink pill, and shows on a white one).
2. Login: LoginChoiceGui/.../PtcButton's Image is recoloured Windstock blue and its label keys
   (ptc_login_button / ptc_login_title / ptc_auth_failed, table "general") read Windstock.
3. Loading screen: BootSequenceGui/Panel's Image gets a new Windstock sprite (blue gradient + the
   logo, new Texture2D "Windstock_LoadingArt") and its AspectRatioFitter becomes EnvelopeParent so
   it fills every screen.
4. Launch images: LaunchImage*.png / LaunchScreen-*.png next to Data/ are rewritten at their own
   size with the Windstock splash (splash_screen.render). They are Apple CgBI PNGs; plain PNGs are
   written back (iOS reads both).

Android (0.71 APK): python3 work/tools/patch_branding067.py --android <assets/bin/Data>  (run AFTER
patch_remote_pass067.py --android on the same dir). Items 1-3 on the split sharedassets0, plus
the "general" text table; the loading art replaces the texture of the Resources asset
default_loading_screen (own hash-named file, loaded at runtime into BootSequenceGui/Panel -- whose
Image has no sprite in the 0.71 scene) and the Panel's fitter becomes EnvelopeParent. Prints
"FILES ..." for patch_apk.sh. Launch images are iOS-only.

Runs again safely. Needs UnityPy 1.25, Pillow, numpy, pycryptodome (work/server071/.venv).
"""
import copy
import glob
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import unitypy_fix  # noqa: E402,F401
import UnityPy  # noqa: E402
from PIL import Image, ImageFilter  # noqa: E402

import patch_remote_pass067 as rp  # noqa: E402  (text-table + object-clone helpers)
import splash_screen  # noqa: E402

LOGO = os.path.join(HERE, "..", "server071", "brand", "project_windstock_logo.webp")
LOGIN_BLUE = (0x02 / 255.0, 0x5A / 255.0, 0xE5 / 255.0, 1.0)
LOGIN_TEXT = {"ptc_login_button": "Windstock", "ptc_login_title": "Windstock",
              "ptc_auth_failed": "Couldn't sign in. Use your game username (not your email) and "
                                 "password -- not registered yet? Tap Register at windstock.org."}
ART_NAME = "Windstock_LoadingArt"
LOADING_ART = os.path.join(HERE, "..", "server071", "brand", "loading_holiday.webp")   # used as-is when present
ART_W, ART_H = 896, 1940          # ~9:19.5 like loading_screen.py; the fitter crops to the screen


def _by_name(sf, typ, name):
    return [o for o in sf.objects.values() if o.type.name == typ and o.peek_name() == name]


def _clean_logo():
    """The user's logo has a light-grey backdrop; use the existing cut-out if it is there, else
    knock the backdrop out of the corner colour."""
    clean = os.path.join(HERE, "..", "mods", "loading-screen", "windstock_logo_clean.png")
    if os.path.exists(clean):
        return Image.open(clean).convert("RGBA")
    im = Image.open(LOGO).convert("RGBA")
    bg = im.getpixel((2, 2))
    px = im.load()
    for y in range(im.height):
        for x in range(im.width):
            p = px[x, y]
            if max(abs(p[i] - bg[i]) for i in range(3)) < 14:
                px[x, y] = (0, 0, 0, 0)
    return im


# ---------------------------------------------------------------- 1. lure icon
def lure_icon(sf):
    objs = _by_name(sf, "Texture2D", "TroyKeyVector")
    if len(objs) != 1:
        raise SystemExit(f"TroyKeyVector textures: {len(objs)}")
    tex = objs[0].read()
    im = tex.image.convert("RGBA")
    r, g, b, a = im.split()
    white = r.point(lambda v: 255 if v >= 250 else 0)
    glyph_a = Image.composite(a, Image.new("L", im.size, 0), white)        # only the white glyph
    outline_a = glyph_a.filter(ImageFilter.MaxFilter(7)).filter(ImageFilter.GaussianBlur(1.2))
    shadow_a = glyph_a.filter(ImageFilter.MaxFilter(5)).filter(ImageFilter.GaussianBlur(3)).point(lambda v: v * 6 // 10)
    out = Image.new("RGBA", im.size, (0, 0, 0, 0))
    shadow = Image.new("RGBA", im.size, (110, 20, 70, 0))
    shadow.putalpha(shadow_a)
    out.alpha_composite(shadow)
    ring = Image.new("RGBA", im.size, (190, 45, 120, 0))
    ring.putalpha(outline_a)
    out.alpha_composite(ring)
    glyph = Image.new("RGBA", im.size, (255, 255, 255, 0))
    glyph.putalpha(glyph_a)
    out.alpha_composite(glyph)
    tex.image = out
    tex.save()


LURE_PINK = (0.98, 0.44, 0.72, 1.0)       # DiskIcon1's own background tint (PokestopDiskSlotController.fullColor)


def lure_empty_hint(sf):
    """An empty lure slot is a plain white pill: SetDisk(null) blanks slotImage + playerName and
    whitens the background. Add 'WSLureHint' -- a pink copy of the slot's lure glyph, behind the
    rest, that SetDisk never touches: visible on the white empty pill, pink-on-pink (gone) and
    covered by the lure picture once the stop is lured."""
    objs = sf.objects
    gos = [o for o in objs.values() if o.type.name == "GameObject" and o.peek_name() == "DiskIcon1"]
    if len(gos) != 1:
        raise SystemExit(f"DiskIcon1 GameObjects: {len(gos)}")

    def comps(go_tree):
        return [objs[c["component"]["m_PathID"]] for c in go_tree["m_Component"]]

    disk = gos[0].read_typetree()
    disk_rt = next(c for c in comps(disk) if c.type.name == "RectTransform")
    disk_rt_t = disk_rt.read_typetree()
    kids = [objs[k["m_PathID"]] for k in disk_rt_t["m_Children"]]
    names = {objs[k.read_typetree()["m_GameObject"]["m_PathID"]].peek_name(): k for k in kids}
    if "WSLureHint" in names:
        return
    src_rt = names["Sprite"]
    src_go = objs[src_rt.read_typetree()["m_GameObject"]["m_PathID"]]
    src_go_t = src_go.read_typetree()
    new_go = rp._new_object(sf, src_go, dict(src_go_t, m_Name="WSLureHint", m_Component=[]))
    go_ref = {"m_FileID": 0, "m_PathID": new_go.path_id}
    new_comps = []
    for c in comps(src_go_t):
        if c.type.name == "RectTransform":
            t = c.read_typetree()
            t.update(m_GameObject=go_ref, m_Father={"m_FileID": 0, "m_PathID": disk_rt.path_id}, m_Children=[])
            n = rp._new_object(sf, c, t)
            rt_id = n.path_id
        elif c.type.name == "MonoBehaviour":
            raw = c.get_raw_data()
            body = 32 + ((struct.unpack_from("<i", raw, 28)[0] + 3) & ~3)
            raw = struct.pack("<iq", 0, new_go.path_id) + raw[12:body + 12] + struct.pack("<4f", *LURE_PINK) + raw[body + 28:]
            n = copy.copy(c)
            n.path_id = max(objs) + 1
            n.data = None
            objs[n.path_id] = n
            unitypy_fix.inherit(n, c)
            n.set_raw_data(raw)
        else:
            t = c.read_typetree()
            t["m_GameObject"] = go_ref
            n = rp._new_object(sf, c, t)
        new_comps.append({"component": {"m_FileID": 0, "m_PathID": n.path_id}})
    new_go.save_typetree(dict(src_go_t, m_Name="WSLureHint", m_Component=new_comps))
    disk_rt_t["m_Children"].insert(0, {"m_FileID": 0, "m_PathID": rt_id})   # drawn first = behind
    disk_rt.save_typetree(disk_rt_t)


# ---------------------------------------------------------------- 2. login button
def login_button(sf):
    go = [o for o in sf.objects.values() if o.type.name == "GameObject" and o.peek_name() == "PtcButton"]
    if len(go) != 1:
        raise SystemExit(f"PtcButton GameObjects: {len(go)}")
    hit = 0
    for c in go[0].read_typetree()["m_Component"]:
        o = sf.objects[c["component"]["m_PathID"]]
        if o.type.name != "MonoBehaviour":
            continue
        raw = o.get_raw_data()
        body = 32 + ((struct.unpack_from("<i", raw, 28)[0] + 3) & ~3)
        if b"MaskableGraphic+CullStateChangedEvent" not in raw[body + 32:body + 96]:
            continue
        o.set_raw_data(raw[:body + 12] + struct.pack("<4f", *LOGIN_BLUE) + raw[body + 28:])
        hit += 1
    if hit != 1:
        raise SystemExit(f"PtcButton Image: {hit}")


# ---------------------------------------------------------------- 3. loading screen
def render_art():
    if os.path.exists(LOADING_ART):
        return Image.open(LOADING_ART).convert("RGB")
    from PIL import ImageDraw
    import numpy as np
    w, h = ART_W, ART_H
    edge, glow = splash_screen.THEMES["blue"]
    y, x = np.mgrid[0:h, 0:w]
    d = np.clip(np.hypot((x - w / 2) / w, (y - h * .36) / h) / .62, 0, 1)[..., None] ** 1.4
    im = Image.fromarray((np.array(glow) * (1 - d) + np.array(edge) * d).astype("uint8")).convert("RGBA")
    logo = _clean_logo()
    lw = int(w * .72)
    logo = logo.resize((lw, lw * logo.height // logo.width), Image.LANCZOS)
    im.alpha_composite(logo, ((w - lw) // 2, int(h * .34) - logo.height // 2))
    return im.convert("RGB")


def loading_art(sf):
    boot = [o for o in sf.objects.values() if o.type.name == "GameObject" and o.peek_name() == "BootSequenceGui"]
    if len(boot) != 1:
        raise SystemExit("BootSequenceGui not found")
    rt = [sf.objects[c["component"]["m_PathID"]] for c in boot[0].read_typetree()["m_Component"]
          if sf.objects[c["component"]["m_PathID"]].type.name == "RectTransform"][0].read_typetree()
    panel = None
    for ch in rt["m_Children"]:
        gid = sf.objects[ch["m_PathID"]].read_typetree()["m_GameObject"]["m_PathID"]
        if sf.objects[gid].peek_name() == "Panel":
            panel = sf.objects[gid]
    if panel is None:
        raise SystemExit("BootSequenceGui/Panel not found")
    mbs = [sf.objects[c["component"]["m_PathID"]] for c in panel.read_typetree()["m_Component"]
           if sf.objects[c["component"]["m_PathID"]].type.name == "MonoBehaviour"]
    image = next(o for o in mbs if b"MaskableGraphic+CullStateChangedEvent" in o.get_raw_data())
    fitter = next(o for o in mbs if len(o.get_raw_data()) == 40)
    tex_tpl = _by_name(sf, "Texture2D", "raids_loading_screen")[0]
    spr_tpl = _by_name(sf, "Sprite", "raids_loading_screen")[0]
    art = render_art()
    data = art.transpose(Image.FLIP_TOP_BOTTOM).convert("RGB").tobytes()
    tt = tex_tpl.read_typetree()
    tt.update({"m_Name": ART_NAME, "m_Width": art.width, "m_Height": art.height,
               "m_CompleteImageSize": len(data), "m_TextureFormat": 3, "m_MipCount": 1,
               "m_IsReadable": False, "m_ImageCount": 1, "image data": data,
               "m_StreamData": {"offset": 0, "size": 0, "path": ""}})
    t_old = _by_name(sf, "Texture2D", ART_NAME)
    if t_old:
        t_old[0].save_typetree(tt)
        tex_pid = t_old[0].path_id
    else:
        tex_pid = rp._new_object(sf, tex_tpl, tt).path_id
    sp = spr_tpl.read_typetree()
    ppu, w, h = 100.0, art.width, art.height
    sp["m_Name"] = "Windstock_LoadingArt"
    sp["m_PixelsToUnits"] = ppu
    sp["m_Rect"] = {"x": 0.0, "y": 0.0, "width": float(w), "height": float(h)}
    sp["m_Offset"] = {"x": 0.0, "y": 0.0}
    if "m_Border" in sp:
        sp["m_Border"] = {"x": 0.0, "y": 0.0, "z": 0.0, "w": 0.0}
    rd = sp["m_RD"]
    rd["texture"] = {"m_FileID": 0, "m_PathID": tex_pid}
    rd["textureRect"] = dict(sp["m_Rect"])
    rd["textureRectOffset"] = {"x": 0.0, "y": 0.0}
    rd["settingsRaw"] = 2
    rd["uvTransform"] = {"x": ppu, "y": w / 2, "z": ppu, "w": h / 2}
    hx, hy = w / ppu / 2, h / ppu / 2
    rd["vertices"] = [{"pos": {"x": vx, "y": vy, "z": 0.0}} for vx, vy in ((-hx, hy), (hx, hy), (-hx, -hy), (hx, -hy))]
    rd["indices"] = [0, 1, 2, 2, 1, 3]
    s_old = _by_name(sf, "Sprite", "Windstock_LoadingArt")
    if s_old:
        s_old[0].save_typetree(sp)
        spr_pid = s_old[0].path_id
    else:
        spr_pid = rp._new_object(sf, spr_tpl, sp).path_id
    raw = image.get_raw_data()
    off = 32 + 12 + 16 + 4 + 4
    n = struct.unpack_from("<i", raw, off)[0]
    at = off + 4 + ((n + 3) & ~3)                           # Image.m_Sprite
    image.set_raw_data(raw[:at] + struct.pack("<iq", 0, spr_pid) + raw[at + 12:])
    fr = fitter.get_raw_data()
    fitter.set_raw_data(fr[:32] + struct.pack("<if", 4, w / h) + fr[40:])     # EnvelopeParent


def _panel_fitter(sf):
    """BootSequenceGui/Panel's AspectRatioFitter (a 40-byte MonoBehaviour), or None."""
    boot = _by_name(sf, "GameObject", "BootSequenceGui")
    if len(boot) != 1:
        return None
    rt = [sf.objects[c["component"]["m_PathID"]] for c in boot[0].read_typetree()["m_Component"]
          if sf.objects[c["component"]["m_PathID"]].type.name == "RectTransform"][0].read_typetree()
    for ch in rt["m_Children"]:
        gid = sf.objects[ch["m_PathID"]].read_typetree()["m_GameObject"]["m_PathID"]
        if sf.objects[gid].peek_name() == "Panel":
            for c in sf.objects[gid].read_typetree()["m_Component"]:
                o = sf.objects[c["component"]["m_PathID"]]
                if o.type.name == "MonoBehaviour" and len(o.get_raw_data()) == 40:
                    return o
    return None


def loading_art_android(sf, data_dir):
    """0.71 Android: the Panel's Image has no sprite in the scene; the loading controller loads
    Resources 'UI/Loading/default_loading_screen' (own hash-named file: Texture2D + Sprite) into
    it. Replace that texture/sprite in place and make the Panel's fitter EnvelopeParent."""
    hit = None
    for f in sorted(os.listdir(data_dir)):
        p = os.path.join(data_dir, f)
        if len(f) != 32 or not os.path.isfile(p) or os.path.getsize(p) > 8 << 20:
            continue
        with open(p, "rb") as fh:
            if b"default_loading_screen" not in fh.read():
                continue
        env = UnityPy.load(p)
        tex = [o for o in env.objects if o.type.name == "Texture2D" and o.peek_name() == "default_loading_screen"]
        spr = [o for o in env.objects if o.type.name == "Sprite" and o.peek_name() == "default_loading_screen"]
        if len(tex) == 1 and len(spr) == 1:
            hit = (p, env, tex[0], spr[0])
            break
    if hit is None:
        raise SystemExit("default_loading_screen asset not found in " + data_dir)
    p, env, tex, spr = hit
    art = render_art()
    w, h = art.size
    data = art.transpose(Image.FLIP_TOP_BOTTOM).convert("RGB").tobytes()
    tt = tex.read_typetree()
    tt.update({"m_Width": w, "m_Height": h, "m_CompleteImageSize": len(data), "m_TextureFormat": 3,
               "m_MipCount": 1, "m_IsReadable": False, "m_ImageCount": 1, "image data": data,
               "m_StreamData": {"offset": 0, "size": 0, "path": ""}})
    tex.save_typetree(tt)
    sp = spr.read_typetree()
    ppu = sp["m_PixelsToUnits"]
    sp["m_Rect"] = {"x": 0.0, "y": 0.0, "width": float(w), "height": float(h)}
    sp["m_Offset"] = {"x": 0.0, "y": 0.0}
    if "m_Border" in sp:
        sp["m_Border"] = {"x": 0.0, "y": 0.0, "z": 0.0, "w": 0.0}
    rd = sp["m_RD"]
    rd["textureRect"] = dict(sp["m_Rect"])
    rd["textureRectOffset"] = {"x": 0.0, "y": 0.0}
    rd["uvTransform"] = {"x": ppu, "y": w / 2, "z": ppu, "w": h / 2}
    hx, hy = w / ppu / 2, h / ppu / 2
    rd["vertices"] = [{"pos": {"x": vx, "y": vy, "z": 0.0}} for vx, vy in ((-hx, hy), (hx, hy), (-hx, -hy), (hx, -hy))]
    rd["indices"] = [0, 1, 2, 2, 1, 3]
    spr.save_typetree(sp)
    rp._write(p, env.file.save())
    fit = _panel_fitter(sf)
    if fit is None:
        print("  note: Panel AspectRatioFitter not found; art keeps the stock fit")
    else:
        fr = fit.get_raw_data()
        fit.set_raw_data(fr[:32] + struct.pack("<if", 4, w / h) + fr[40:])
    return os.path.basename(p)


# ---------------------------------------------------------------- 4. launch images
def _png_size(path):
    with open(path, "rb") as fh:
        head = fh.read(40)
    i = head.find(b"IHDR")
    return struct.unpack(">II", head[i + 4:i + 12])


def launch_images(guest):
    n = 0
    for p in glob.glob(os.path.join(guest, "LaunchImage*.png")) + glob.glob(os.path.join(guest, "LaunchScreen-*.png")):
        w, h = _png_size(p)
        splash_screen.render(w, h).convert("RGB").save(p)
        n += 1
    return n


def main_android(data):
    base = os.path.join(data, "sharedassets0.assets.split")
    if not os.path.exists(base + "0"):
        raise SystemExit(f"{base}0 not found")
    env = UnityPy.load(base + "0")
    sf = env.file
    changed, done = [], []

    def step(name, fn):
        try:
            r = fn()
            done.append(name)
            return r
        except SystemExit as e:                     # target missing in this build: skip, keep going
            print(f"  SKIP {name}: {e}")

    step("lure icon", lambda: lure_icon(sf))
    step("lure empty hint", lambda: lure_empty_hint(sf))
    step("login button", lambda: login_button(sf))
    art = step("loading art", lambda: loading_art_android(sf, data))
    if art:
        changed.append(art)
    out = sf.save()
    old = 0
    while os.path.exists(base + str(old)):
        old += 1
    parts = [out[i:i + rp.SPLIT] for i in range(0, len(out), rp.SPLIT)]
    for i, chunk in enumerate(parts):
        rp._write(base + str(i), chunk)
    for i in range(len(parts), old):
        os.remove(base + str(i))
    changed = [os.path.basename(base + str(i)) for i in range(max(old, len(parts)))] + changed
    tab = rp._table_file(data, "general")
    tenv = UnityPy.load(tab)
    rp._patch_table(tenv, "general", LOGIN_TEXT)
    rp._write(tab, tenv.file.save())
    changed.append(os.path.basename(tab))
    print("branding067 (android): " + ", ".join(done + ["login text"]))
    print("FILES " + " ".join(changed))


def main(argv):
    if "--android" in argv:
        argv = [a for a in argv if a != "--android"]
        if len(argv) < 2:
            raise SystemExit(__doc__)
        return main_android(argv[1].rstrip("/"))
    if len(argv) < 2:
        raise SystemExit(__doc__)
    guest = argv[1].rstrip("/")
    data = os.path.join(guest, "Data")
    path = os.path.join(data, "sharedassets0.assets")
    env = UnityPy.load(path)
    sf = env.file
    lure_icon(sf)
    lure_empty_hint(sf)
    login_button(sf)
    loading_art(sf)
    rp._write(path, sf.save() if hasattr(sf, "save") else env.file.save())
    gen = os.path.join(data, "resources.assets")
    env = UnityPy.load(gen)
    rp._patch_table(env, "general", LOGIN_TEXT)
    rp._write(gen, env.file.save())
    print(f"branding067: lure icon, login button, loading art patched; {launch_images(guest)} launch images")


if __name__ == "__main__":
    main(sys.argv)
