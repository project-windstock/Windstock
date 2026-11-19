"""
research_buttons.py -- the map's Research (binoculars) and Windstock Hub ("W") buttons as
real Unity UI, built into sharedassets0 next to the Nearby box (2026-10-09).

They used to be UIKit views drawn over the Unity view (tweak Research.inc.mm, v66-v176),
which meant the tweak had to guess every frame where Nearby was and whether a menu covered
it. Now they are children of the Nearby box itself:

    NearbyPokemonPreviewGui/ClickTarget/WSResearchButton      Image + Button
    NearbyPokemonPreviewGui/ClickTarget/WSResearchButton/Dot  Image (claimable badge)
    NearbyPokemonPreviewGui/ClickTarget/WSHubButton           Image + Button

so they slide, hide and layer with Nearby by themselves (the Poke Ball menu, profile and
shop canvases cover them like they cover Nearby). All three ship INACTIVE: the tweak turns
the buttons on at level 5 and the dot on when something can be claimed, and catches the
taps with a Button.OnPointerClick table redirect (their onClick lists are empty). Without
the tweak (Android) nothing shows.

MonoBehaviours in 0.35 (Unity 5.3.5) have no type tree, so the Image and Button bodies
are cloned from the box's own ClickTarget components and patched at fixed offsets:
  Image  : GO@0 enabled@12 script@16 name@28 | material@32 color@44 raycast@60
           cull event@64 (calls, type name) | sprite, type, preserveAspect, fill...
  Button : ... navigation@32 transition@84 colors@88 spriteState@160 triggers@196
           interactable@248 targetGraphic@252 | onClick (calls, type name)@264
"""
import os
import struct

from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
GLYPH = os.path.join(HERE, "..", "server", "research_art", "QuestSymbolMap.png")
FONT = "/System/Library/Fonts/SFNSRounded.ttf"

CELL = 192                       # one sprite per cell
TEX_NAME = "WindstockHudAtlas"
INK = (0x2E, 0x6B, 0x78)         # glyph colour (UIKit button: rs_rgb(0x2E6B78))
RING = (0xF0, 0x92, 0x2F)        # research's orange ring
RED = (0xF0, 0x52, 0x4A)         # claimable dot

# The UIKit button was a 38 pt circle; on the 720x1280 "expand" canvas a phone point is
# ~1.85 units, so the circle is ~70 units. The circle fills CIRCLE/CELL of its sprite.
CIRCLE = 140
BTN_UNITS = 96.0                 # rect size; the circle inside it is ~70 units
DOT_UNITS = 28.0                 # a touch bigger than the UIKit 12 pt so it reads on the ring
# ClickTarget is 218x120 with its pivot at the bottom-right (= the screen's right edge);
# the box's white background reaches y=84 in it. Centres, in ClickTarget's local space:
RESEARCH_AT = (-62.0, 134.0)     # 8 pt above the box
HUB_AT = (-62.0, 223.0)          # 48 pt above that, like the UIKit pair
DOT_AT = (30.0, 30.0)            # on the circle's top-right edge, poking out past the ring

NAMES = ("WSResearchButton", "WSHubButton", "Dot")


# ------------------------------------------------------------------ art
def _button_base(ring):
    """White circle with the UIKit shadow (25% black, 4 pt blur, 2 pt down), 4x supersampled."""
    s = 4
    big = CELL * s
    pt = CIRCLE / 38.0 * s                         # pixels per UIKit point, supersampled
    c = big / 2
    r = CIRCLE * s / 2
    shadow = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).ellipse((c - r, c - r + 2 * pt, c + r, c + r + 2 * pt), fill=(0, 0, 0, 64))
    shadow = shadow.filter(ImageFilter.GaussianBlur(2 * pt))
    im = shadow
    d = ImageDraw.Draw(im)
    d.ellipse((c - r, c - r, c + r, c + r), fill=(255, 255, 255, 255))
    if ring:
        w = 2.5 * pt
        d.ellipse((c - r, c - r, c + r, c + r), outline=RING + (255,), width=int(round(w)))
    return im, s, pt


def render_research():
    im, s, pt = _button_base(ring=True)
    g = Image.open(GLYPH).convert("RGBA")
    side = int(round(23 * pt))
    g = g.resize((side, side), Image.LANCZOS)
    tint = Image.new("RGBA", g.size, INK + (255,))
    tint.putalpha(g.getchannel("A"))
    im.alpha_composite(tint, ((im.width - side) // 2, (im.height - side) // 2))
    return im.resize((CELL, CELL), Image.LANCZOS)


def render_hub():
    im, s, pt = _button_base(ring=False)
    font = ImageFont.truetype(FONT, int(round(21 * pt)))
    try:
        font.set_variation_by_name("Heavy")
    except Exception:                               # older PIL / static font: bold enough
        pass
    d = ImageDraw.Draw(im)
    d.text((im.width / 2, im.height / 2), "W", font=font, fill=INK + (255,), anchor="mm")
    return im.resize((CELL, CELL), Image.LANCZOS)


def render_dot():
    s = 4
    big = CELL * s
    im = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    m = 6 * s
    d.ellipse((m, m, big - m, big - m), fill=(255, 255, 255, 255))
    b = m + (big - 2 * m) * 2 / 12                  # 2 pt white rim on a 12 pt dot
    d.ellipse((b, b, big - b, big - b), fill=RED + (255,))
    return im.resize((CELL, CELL), Image.LANCZOS)


def atlas():
    """(RGBA image, {name: (x, y)} cell origins, Unity bottom-up)."""
    cells = [("research", render_research()), ("hub", render_hub()), ("dot", render_dot())]
    im = Image.new("RGBA", (CELL * len(cells), CELL))
    at = {}
    for i, (name, cell) in enumerate(cells):
        im.paste(cell, (i * CELL, 0))
        at[name] = (i * CELL, 0)
    return im, at


# ------------------------------------------------------------------ raw MonoBehaviour bits
def _pptr(pid):
    return struct.pack("<iq", 0, pid)


def _pack_str(s):
    b = s.encode("utf-8")
    return struct.pack("<i", len(b)) + b + b"\0" * (-len(b) & 3)


def _image_raw(template_raw, go, sprite, raycast):
    """A UI Image on go showing sprite (Simple, white, preserve aspect)."""
    raw = bytearray(template_raw)
    if b"MaskableGraphic+CullStateChangedEvent" not in raw[64:200]:
        raise SystemExit("Image template doesn't look like a 5.3 UI Image")
    raw[0:12] = _pptr(go)
    raw[44:60] = struct.pack("<4f", 1, 1, 1, 1)
    raw[60:64] = struct.pack("<I", 1 if raycast else 0)
    n = struct.unpack_from("<i", raw, 68)[0]
    at = 72 + ((n + 3) & ~3)                        # after the cull event's type name
    if len(raw) - at != 40:
        raise SystemExit(f"Image template: {len(raw) - at} bytes after the cull event, want 40")
    raw[at:at + 12] = _pptr(sprite)
    raw[at + 12:at + 40] = struct.pack("<iIIifIi", 0, 1, 1, 4, 1.0, 1, 0)   # Simple, aspect
    return bytes(raw)


def _button_raw(template_raw, go, image):
    """A UI Button on go, tinting image when pressed, with NO onClick listeners."""
    raw = template_raw
    if raw[200:206] != b"Normal" or b"Button+ButtonClickedEvent" not in raw:
        raise SystemExit("Button template doesn't look like a 5.3 UI Button")
    tname = raw.index(b"UnityEngine.UI.Button+ButtonClickedEvent")
    type_name = raw[tname:tname + struct.unpack_from("<i", raw, tname - 4)[0]].decode()
    head = bytearray(raw[:264])
    head[0:12] = _pptr(go)
    head[32:36] = struct.pack("<i", 0)              # navigation: None (never steals selection)
    head[252:264] = _pptr(image)
    return bytes(head) + struct.pack("<i", 0) + _pack_str(type_name)


# ------------------------------------------------------------------ the patch
def patch(sa, new_object, new_raw, make_sprite):
    """Add the buttons to sharedassets0 (sa). The callbacks come from patch_badges:
    new_object(template, typetree) / new_raw(template, bytes) -> new ObjectReader;
    make_sprite(name, x, y, size, texture_pid) -> sprite path id."""
    objs = sa.objects
    gos = {o.path_id: o for o in objs.values() if o.type.name == "GameObject"}
    gname = {pid: o.read_typetree()["m_Name"] for pid, o in gos.items()}
    rts = {o.path_id: o for o in objs.values() if o.type.name == "RectTransform"}

    # ClickTarget under NearbyPokemonPreviewGui
    target = None
    for pid, o in rts.items():
        t = o.read_typetree()
        if gname.get(t["m_GameObject"]["m_PathID"]) != "ClickTarget":
            continue
        father = rts.get(t["m_Father"]["m_PathID"])
        if father and gname.get(father.read_typetree()["m_GameObject"]["m_PathID"]) == "NearbyPokemonPreviewGui":
            target = o
    if target is None:
        raise SystemExit("NearbyPokemonPreviewGui/ClickTarget not in sharedassets0.assets")
    tt = target.read_typetree()
    if any(gname.get(rts[c["m_PathID"]].read_typetree()["m_GameObject"]["m_PathID"]) in NAMES
           for c in tt["m_Children"] if c["m_PathID"] in rts):
        raise SystemExit("research buttons are already in this sharedassets0 (patch the pristine copy)")
    ct_go = gos[tt["m_GameObject"]["m_PathID"]]
    comps = ct_go.read_typetree()["m_Component"]
    cr_t = img_t = btn_t = None
    for cls, p in comps:
        o = objs[p["m_PathID"]]
        if cls == 222:
            cr_t = o
        elif cls == 114:
            raw = o.get_raw_data()
            if b"MaskableGraphic+CullStateChangedEvent" in raw:
                img_t = o
            elif b"Button+ButtonClickedEvent" in raw:
                btn_t = o
    if not (cr_t and img_t and btn_t):
        raise SystemExit("ClickTarget's CanvasRenderer/Image/Button not found")

    # the art: one small texture, cloned from the badge atlas' texture object by the caller
    sprites = make_sprite_set(make_sprite)

    # UnityPy's read_typetree()/get_raw_data() read the SOURCE file, not what save_typetree()
    # stored, so every tree is kept here and each object is written exactly once at the end
    trees = {target.path_id: (target, tt)}

    def add(name, parent_id, at, size, sprite, button):
        go = new_object(ct_go, {"m_Component": [], "m_Layer": 5, "m_Name": name,
                                "m_Tag": 0, "m_IsActive": False})
        anchor = {"x": 1.0, "y": 0.0} if button else {"x": 0.5, "y": 0.5}
        rt_tree = {
            "m_GameObject": _ref(go.path_id),
            "m_LocalRotation": {"x": 0.0, "y": 0.0, "z": 0.0, "w": 1.0},
            "m_LocalPosition": {"x": at[0], "y": at[1], "z": 0.0},
            "m_LocalScale": {"x": 1.0, "y": 1.0, "z": 1.0},
            "m_Children": [],
            "m_Father": _ref(parent_id),
            "m_AnchorMin": dict(anchor), "m_AnchorMax": dict(anchor),
            "m_AnchoredPosition": {"x": at[0], "y": at[1]},
            "m_SizeDelta": {"x": size, "y": size},
            "m_Pivot": {"x": 0.5, "y": 0.5},
        }
        rt = new_object(target, rt_tree)
        trees[rt.path_id] = (rt, rt_tree)
        cr = new_object(cr_t, {"m_GameObject": _ref(go.path_id)})
        img = new_raw(img_t, _image_raw(img_t.get_raw_data(), go.path_id, sprite, raycast=button))
        comp = [(224, _ref(rt.path_id)), (222, _ref(cr.path_id)), (114, _ref(img.path_id))]
        if button:
            btn = new_raw(btn_t, _button_raw(btn_t.get_raw_data(), go.path_id, img.path_id))
            comp.append((114, _ref(btn.path_id)))
        go.save_typetree({"m_Component": comp, "m_Layer": 5, "m_Name": name,
                          "m_Tag": 0, "m_IsActive": False})
        trees[parent_id][1]["m_Children"].append(_ref(rt.path_id))
        return rt.path_id

    research = add("WSResearchButton", target.path_id, RESEARCH_AT, BTN_UNITS, sprites["research"], True)
    add("WSHubButton", target.path_id, HUB_AT, BTN_UNITS, sprites["hub"], True)
    add("Dot", research, DOT_AT, DOT_UNITS, sprites["dot"], False)
    for obj, tree in trees.values():
        obj.save_typetree(tree)
    return target.path_id


def _ref(pid):
    return {"m_FileID": 0, "m_PathID": pid}


def make_sprite_set(make_sprite):
    im, at = atlas()
    return make_sprite(im, at, CELL)


if __name__ == "__main__":                          # preview the art
    import sys
    out = sys.argv[1] if len(sys.argv) > 1 else "research_buttons_preview.png"
    im, _ = atlas()
    bg = Image.new("RGBA", im.size, (120, 170, 120, 255))
    bg.alpha_composite(im)
    bg.save(out)
    print(out)
