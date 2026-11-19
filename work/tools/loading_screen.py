"""
loading_screen.py -- the game's loading screen (BootSequenceGui, sharedassets0) gets the
user's Gengar art and an orange loading bar (2026-10-13).

Stock 0.35 BootSequenceGui (canvas 720x1280, "expand"):
    Panel         Image (sprite WarningScreen_BackgroundPlate, the 1024^2 Gyarados art)
                  + AspectRatioFitter (WidthControlsHeight, 0.5: the square art drawn 1:2)
    LoadingText   Text, black            512x64 at y=398 from the bottom
    ProgressBar   ProgressBar -> fills Background/Progress (Image, Filled, white_sprite, blue)
      Background  Image (circle_32px sliced, light cyan) + Mask -> rounds the fill's ends
    TextWarning   Image (circle_32px sliced, white 70%) / Text, black   650x200 at y=170

Here: a new texture + sprite for the art (see render_background), the fitter switched to
EnvelopeParent at the art's own aspect (fills every screen, crops the extended edges on
16:9), the bar's track dark plum and its fill an orange gradient sprite, the texts white on a
dark box. MonoBehaviours have no type tree in 0.35 (Unity 5.3.5): every Graphic has
m_Color at byte 44 (empty m_Name), an Image's m_Sprite follows the cull event, and the
fitter is mode@32 ratio@36.
"""
import os
import struct

from PIL import Image, ImageDraw, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
ART = os.path.join(HERE, "..", "mods", "loading-screen", "loading_gengar.webp")

W, H = 896, 1940                  # ~9:19.5, so tall phones see the whole picture; 16:9 sees the art
TEX_NAME = "WindstockLoadingArt"
BAR_TEX_NAME = "WindstockLoadingBar"
PLUM = (20, 8, 34)                # the text shade, from the art's darkest purples
ORANGE_A = (0xFF, 0x7A, 0x00)     # the fill's left end
ORANGE_B = (0xFF, 0xB0, 0x2E)     # ... and its right end

TRACK_COLOR = (PLUM[0] / 255, PLUM[1] / 255, PLUM[2] / 255, 0.78)
BOX_COLOR = (PLUM[0] / 255, PLUM[1] / 255, PLUM[2] / 255, 0.55)
WHITE = (1.0, 1.0, 1.0, 1.0)


# ------------------------------------------------------------------ art
def _extend(strip, flip_down):
    """Grow the art past an edge: its own edge rows mirrored, blurring the further they go."""
    m = strip.transpose(Image.FLIP_TOP_BOTTOM)
    blur = m.filter(ImageFilter.GaussianBlur(18))
    ramp = Image.linear_gradient("L").resize(m.size)          # 0 at the top row -> 255 at the bottom
    if not flip_down:
        ramp = ramp.transpose(Image.FLIP_TOP_BOTTOM)          # sharp next to the seam, blurred far off
    return Image.composite(blur, m, ramp)


def render_background():
    art = Image.open(ART).convert("RGB")
    ah = round(W * art.height / art.width)
    art = art.resize((W, ah), Image.LANCZOS)
    top = (H - ah) // 2
    bottom = H - ah - top
    im = Image.new("RGB", (W, H))
    im.paste(art, (0, top))
    if top:
        im.paste(_extend(art.crop((0, 0, W, top)), flip_down=False), (0, 0))
    if bottom:
        im.paste(_extend(art.crop((0, ah - bottom, W, ah)), flip_down=True), (0, top + ah))
    # the texts and the bar sit in the bottom ~30%: a plum shade under them so white reads
    shade = Image.new("RGB", (W, H), PLUM)
    mask = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(mask)
    start = int(H * 0.58)
    for y in range(start, H):
        t = (y - start) / (H - start)
        d.line([(0, y), (W, y)], fill=int(205 * (t ** 1.4)))
    return Image.composite(shade, im, mask)


def render_fill():
    """The bar's fill: an orange gradient with a soft gloss on its upper half. The Filled image
    crops it from the right; the track's Mask rounds both ends."""
    w, h = 256, 32
    im = Image.new("RGBA", (w, h))
    px = im.load()
    for x in range(w):
        t = x / (w - 1)
        base = [ORANGE_A[i] + (ORANGE_B[i] - ORANGE_A[i]) * t for i in range(3)]
        for y in range(h):
            gloss = max(0.0, 1 - y / (h * 0.5)) * 0.28           # whiter towards the top
            shade = max(0.0, (y - h * 0.7) / (h * 0.3)) * 0.12   # a touch darker at the bottom
            c = [min(255, round(v + (255 - v) * gloss - v * shade)) for v in base]
            px[x, y] = (c[0], c[1], c[2], 255)
    return im


# ------------------------------------------------------------------ patch
def _go_names(sa):
    return {o.path_id: o.read().m_Name for o in sa.objects.values() if o.type.name == "GameObject"}


def _components(sa, go_pid):
    t = sa.objects[go_pid].read_typetree()
    out = []
    for c in t["m_Component"]:
        ptr = c["component"] if isinstance(c, dict) and "component" in c else c[1]
        out.append(sa.objects[ptr["m_PathID"]])
    return out


def _graphic_sprite_at(raw):
    """Offset of an Image's m_Sprite: after m_Material, m_Color, m_RaycastTarget, the cull event."""
    off = 32 + 12 + 16 + 4                                  # empty name, material, colour, raycast
    off += 4                                                # m_PersistentCalls.m_Calls (empty)
    n = struct.unpack_from("<i", raw, off)[0]
    return off + 4 + ((n + 3) & ~3)


def _set_graphic(o, rgba, sprite_pid=None):
    """Colour (and an Image's sprite) in ONE write: UnityPy's get_raw_data() returns the
    source bytes, so a second edit of the same object would drop the first."""
    raw = o.get_raw_data()
    if struct.unpack_from("<i", raw, 28)[0] != 0:
        raise SystemExit(f"loading screen: #{o.path_id} has a name, layout unknown")
    raw = raw[:44] + struct.pack("<4f", *rgba) + raw[60:]
    if sprite_pid is not None:
        at = _graphic_sprite_at(raw)
        raw = raw[:at] + struct.pack("<iq", 0, sprite_pid) + raw[at + 12:]
    o.set_raw_data(raw)


def patch(sa, new_object, tex_template, sprite_template, script_class):
    """sa: sharedassets0 (UnityPy SerializedFile); new_object(template, typetree) -> obj;
    tex_template / sprite_template: any Texture2D / Sprite object to copy the class from;
    script_class(MonoBehaviour) -> its MonoScript class name."""
    names = _go_names(sa)
    rects = {}
    for o in sa.objects.values():
        if o.type.name == "RectTransform":
            t = o.read_typetree()
            rects[t["m_GameObject"]["m_PathID"]] = t
    parent_go = {}
    for go, t in rects.items():
        for ch in t["m_Children"]:
            child = sa.objects[ch["m_PathID"]].read_typetree()["m_GameObject"]["m_PathID"]
            parent_go[child] = go

    def path(go):
        parts = []
        while go is not None:
            parts.append(names.get(go, "?"))
            go = parent_go.get(go)
        return "/".join(reversed(parts))

    by_path = {path(go): go for go in names}

    def comp(p, cls):
        go = by_path.get(p)
        if go is None:
            raise SystemExit(f"loading screen: {p} not found")
        hits = [o for o in _components(sa, go) if o.type.name == "MonoBehaviour" and script_class(o) == cls]
        if len(hits) != 1:
            raise SystemExit(f"loading screen: {p} has {len(hits)} {cls}")
        return hits[0]

    def texture(im, name, fmt):
        t = tex_template.read_typetree()
        data = im.transpose(Image.FLIP_TOP_BOTTOM)
        data = data.convert("RGB" if fmt == 3 else "RGBA").tobytes()
        t.update({"m_Name": name, "m_Width": im.width, "m_Height": im.height,
                  "m_CompleteImageSize": len(data), "m_TextureFormat": fmt, "m_MipCount": 1,
                  "m_IsReadable": False, "m_ImageCount": 1, "image data": data,
                  "m_StreamData": {"offset": 0, "size": 0, "path": ""}})
        return new_object(tex_template, t).path_id

    def sprite(tex_pid, name, w, h, ppu=100.0):
        sp = sprite_template.read_typetree()
        sp["m_Name"] = name
        sp["m_PixelsToUnits"] = ppu
        sp["m_Rect"] = {"x": 0.0, "y": 0.0, "width": float(w), "height": float(h)}
        sp["m_Offset"] = {"x": 0.0, "y": 0.0}
        if "m_Border" in sp:
            sp["m_Border"] = {"x": 0.0, "y": 0.0, "z": 0.0, "w": 0.0}
        rd = sp["m_RD"]
        rd["texture"] = {"m_FileID": 0, "m_PathID": tex_pid}
        rd["textureRect"] = dict(sp["m_Rect"])
        rd["textureRectOffset"] = {"x": 0.0, "y": 0.0}
        rd["settingsRaw"] = 2                  # not packed, rectangle mode, full-rect mesh
        rd["uvTransform"] = {"x": ppu, "y": w / 2, "z": ppu, "w": h / 2}
        hx, hy = w / ppu / 2, h / ppu / 2
        rd["vertices"] = [{"pos": {"x": vx, "y": vy, "z": 0.0}}
                          for vx, vy in ((-hx, hy), (hx, hy), (-hx, -hy), (hx, -hy))]
        rd["indices"] = [0, 1, 2, 2, 1, 3]
        return new_object(sprite_template, sp).path_id

    # the picture
    bg = render_background()
    art = sprite(texture(bg, TEX_NAME, 3), "Windstock_LoadingArt", bg.width, bg.height)
    _set_graphic(comp("BootSequenceGui/Panel", "Image"), WHITE, art)
    fitter = comp("BootSequenceGui/Panel", "AspectRatioFitter")
    raw = fitter.get_raw_data()
    fitter.set_raw_data(raw[:32] + struct.pack("<if", 4, bg.width / bg.height) + raw[40:])   # EnvelopeParent

    # the bar
    fill = render_fill()
    fill_sp = sprite(texture(fill, BAR_TEX_NAME, 4), "Windstock_LoadingBarFill", fill.width, fill.height)
    _set_graphic(comp("BootSequenceGui/ProgressBar/Background/Progress", "Image"), WHITE, fill_sp)
    _set_graphic(comp("BootSequenceGui/ProgressBar/Background", "Image"), TRACK_COLOR)

    # the texts
    _set_graphic(comp("BootSequenceGui/LoadingText", "Text"), WHITE)
    _set_graphic(comp("BootSequenceGui/TextWarning", "Image"), BOX_COLOR)
    _set_graphic(comp("BootSequenceGui/TextWarning/Text", "Text"), WHITE)
    return art


if __name__ == "__main__":                 # preview: python3 loading_screen.py <out_dir>
    import sys
    out = sys.argv[1] if len(sys.argv) > 1 else "."
    render_background().save(os.path.join(out, "loading_bg.png"))
    render_fill().save(os.path.join(out, "loading_fill.png"))
