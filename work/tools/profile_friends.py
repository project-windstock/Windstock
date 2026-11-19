"""
profile_friends.py -- a FRIENDS entry in the trainer profile's menu (the three-bar button),
built into sharedassets0 beside the game's own Journal and Customize (2026-10-11).

    PlayerProfileGui/Content/ActionMenu/List/WSFriendsBtn      Image + Button + Animator
    PlayerProfileGui/Content/ActionMenu/List/WSFriendsBtn/Text  "profile_button_friends"
    PlayerProfileGui/Content/ActionMenu/List/WSFriendsBtn/Image ic_friends (drawn here)

It is a copy of JournalBtn, object for object, so it looks, lays out and animates like the
two real entries. The List is a VerticalLayoutGroup; it grows by one row (ROW units) so the
three share the space the way the two did. The Button's onClick list is EMPTY: the windstock
tweak catches the tap by the GameObject's name (Button.OnPointerClick redirect, the same one
as the map's Research/Hub buttons) and opens its Friends screen. Without the tweak the entry
does nothing; the Android agent (android-035/lib/friends.js) catches it too.

The label is the i18n key "PROFILE_BUTTON_FRIENDS" -- the game looks keys up lower-cased --
and patch_badges adds "profile_button_friends" = "Friends" to the "general" table.

The icon copies ic_journal/ic_customize: a 64x64 texture of its own, a ~4 px outline filled
with the same light-green -> teal gradient.
"""
import struct

from PIL import Image, ImageChops, ImageDraw

GO_NAME = "WSFriendsBtn"
TEXT_KEY = "PROFILE_BUTTON_FRIENDS"
STRINGS = {"profile_button_friends": "Friends"}
ICON = "ic_friends"
ROW = 85.0                       # one entry's share of the List (170 units for two)
TOP = (173, 255, 173)            # ic_journal's gradient, top-left ...
BOTTOM = (99, 239, 208)          # ... to bottom-right


# ------------------------------------------------------------------ art
def render_icon(size=64):
    """Two trainers, outline only, in the menu icons' gradient. RGBA, top row first."""
    s = 8
    big = size * s
    w = 4.2 * s                                          # stroke, like ic_journal's 4 px
    mask = Image.new("L", (big, big), 0)
    d = ImageDraw.Draw(mask)

    def person(cx, head_y, head_r, body_w, body_top, bottom, fill_behind=None):
        if fill_behind is not None:                      # knock out what's behind the front one
            d.ellipse((cx - head_r - w, head_y - head_r - w, cx + head_r + w, head_y + head_r + w), fill=0)
            d.rounded_rectangle((cx - body_w / 2 - w, body_top - w, cx + body_w / 2 + w, bottom + w * 2),
                                radius=body_w / 2 + w, fill=0)
        d.ellipse((cx - head_r, head_y - head_r, cx + head_r, head_y + head_r), outline=255, width=int(w))
        # shoulders: the top half of a rounded box, open at the bottom
        d.rounded_rectangle((cx - body_w / 2, body_top, cx + body_w / 2, bottom + body_w / 2),
                            radius=body_w / 2, outline=255, width=int(w))

    u = big / 64.0
    person(44 * u, 15 * u, 7.5 * u, 28 * u, 28 * u, 50 * u)                    # behind, right
    person(23 * u, 24 * u, 9.5 * u, 36 * u, 40 * u, 58 * u, fill_behind=True)  # in front, left
    mask = ImageChops.multiply(mask, _below(big, 58 * u + w / 2))            # flat feet
    grad = Image.new("RGB", (big, big))
    gd = ImageDraw.Draw(grad)
    for i in range(2 * big):                             # diagonal, top-left -> bottom-right
        t = i / (2 * big - 1)
        c = tuple(int(TOP[k] + (BOTTOM[k] - TOP[k]) * t) for k in range(3))
        gd.line([(i, 0), (0, i)], fill=c, width=2)
    im = grad.convert("RGBA")
    im.putalpha(mask)
    return im.resize((size, size), Image.LANCZOS)


def _below(big, y):
    m = Image.new("L", (big, big), 0)
    ImageDraw.Draw(m).rectangle((0, 0, big, y), fill=255)
    return m


# ------------------------------------------------------------------ raw bits
def _pptr(pid):
    return struct.pack("<iq", 0, pid)


def _pack_str(s):
    b = s.encode("utf-8")
    return struct.pack("<i", len(b)) + b + b"\0" * (-len(b) & 3)


def _ref(pid):
    return {"m_FileID": 0, "m_PathID": pid}


def _with_go(raw, go):
    """A MonoBehaviour's bytes moved onto another GameObject (m_GameObject is first)."""
    return _pptr(go) + raw[12:]


def _text_raw(raw, go, key):
    """The label's Text with its string (the last field: the i18n key) replaced."""
    old = b"PROFILE_BUTTON_ACTIVITY_LOG"
    at = raw.rfind(old)
    if at < 4 or struct.unpack_from("<i", raw, at - 4)[0] != len(old):
        raise SystemExit("JournalBtn/Text doesn't end with its i18n key")
    return _with_go(raw[:at - 4], go) + _pack_str(key)


def _button_raw(raw, go, image):
    """JournalBtn's Button (Animation transition, Normal/Highlighted/Pressed/Disabled
    triggers kept) with NO onClick listeners and its target graphic moved to our Image."""
    if b"Normal" not in raw[196:220] or b"Button+ButtonClickedEvent" not in raw:
        raise SystemExit("JournalBtn's Button doesn't look like a 5.3 UI Button")
    tname = raw.index(b"UnityEngine.UI.Button+ButtonClickedEvent")
    type_name = raw[tname:tname + struct.unpack_from("<i", raw, tname - 4)[0]].decode()
    # m_Interactable, then m_TargetGraphic, then onClick: { m_PersistentCalls { m_Calls[] }, type }
    head_end = _onclick_at(raw)
    head = bytearray(raw[:head_end])
    head[0:12] = _pptr(go)
    head[head_end - 12:head_end] = _pptr(image)
    return bytes(head) + struct.pack("<i", 0) + _pack_str(type_name)


def _onclick_at(raw):
    """Offset of onClick's m_Calls count: right after m_TargetGraphic (12 bytes), which
    follows m_Interactable (4). Found by walking the trigger names from 196."""
    off = 196
    for _ in range(4):                                   # Normal, Highlighted, Pressed, Disabled
        n = struct.unpack_from("<i", raw, off)[0]
        off = (off + 4 + n + 3) & ~3
    return off + 4 + 12                                  # m_Interactable, m_TargetGraphic


# ------------------------------------------------------------------ the patch
def patch(sa, new_object, new_raw, new_sprite):
    """Add WSFriendsBtn to the profile's menu in sharedassets0 (sa).
    new_object(template, typetree) / new_raw(template, bytes) -> new ObjectReader;
    new_sprite(template_sprite, image, name) -> sprite path id (own texture)."""
    objs = sa.objects
    gos = {o.path_id: o for o in objs.values() if o.type.name == "GameObject"}
    trees = {}                                           # path id -> (obj, tree): written once at the end

    def tree(o):
        if o.path_id not in trees:
            trees[o.path_id] = (o, o.read_typetree())
        return trees[o.path_id][1]

    def go_name(rt):
        return gos[tree(rt)["m_GameObject"]["m_PathID"]].read_typetree()["m_Name"]

    def child(rt, name):
        for c in tree(rt)["m_Children"]:
            o = objs.get(c["m_PathID"])
            if o is not None and go_name(o) == name:
                return o
        return None

    root = None
    for o in objs.values():
        if o.type.name == "RectTransform":
            t = o.read_typetree()
            if gos[t["m_GameObject"]["m_PathID"]].read_typetree()["m_Name"] == "PlayerProfileGui" \
                    and t["m_Father"]["m_PathID"] == 0:
                root = o
    if root is None:
        raise SystemExit("PlayerProfileGui not in sharedassets0.assets")
    lst = root
    for name in ("Content", "ActionMenu", "List"):
        lst = child(lst, name)
        if lst is None:
            raise SystemExit(f"PlayerProfileGui/.../{name} not found")
    if child(lst, GO_NAME):
        raise SystemExit("the Friends entry is already in this sharedassets0 (patch the pristine copy)")
    journal = child(lst, "JournalBtn")
    if journal is None:
        raise SystemExit("ActionMenu/List/JournalBtn not found")

    icon_sprite = None
    for o in objs.values():
        if o.type.name == "Sprite" and o.read().m_Name == "ic_journal":
            icon_sprite = o
    if icon_sprite is None:
        raise SystemExit("sprite ic_journal not found")
    friends_sprite = new_sprite(icon_sprite, render_icon(), ICON)

    def copy(src_rt, parent_id, name=None):
        """Copy a GameObject (and, recursively, its children) under parent_id."""
        st = tree(src_rt)
        src_go = gos[st["m_GameObject"]["m_PathID"]]
        gt = src_go.read_typetree()
        go = new_object(src_go, dict(gt, m_Component=[], m_Name=name or gt["m_Name"]))
        rt_tree = dict(st, m_GameObject=_ref(go.path_id), m_Father=_ref(parent_id), m_Children=[])
        rt = new_object(src_rt, rt_tree)
        trees[rt.path_id] = (rt, rt_tree)
        comps = [(224, _ref(rt.path_id))]
        image_id = None
        later = []
        for cls, p in gt["m_Component"]:
            o = objs[p["m_PathID"]]
            if o.path_id == src_rt.path_id:
                continue
            if o.type.name == "MonoBehaviour":
                raw = o.get_raw_data()
                if b"Button+ButtonClickedEvent" in raw:
                    later.append((len(comps), cls, o))   # needs the new Image's id first
                    comps.append(None)
                    continue
                if b"PROFILE_BUTTON_ACTIVITY_LOG" in raw:
                    raw = _text_raw(raw, go.path_id, TEXT_KEY)
                elif b"MaskableGraphic+CullStateChangedEvent" in raw:
                    raw = _with_go(raw, go.path_id)
                    if go_name(src_rt) == "Image":       # the icon: point it at ic_friends
                        n = struct.unpack_from("<i", raw, 68)[0]
                        at = 72 + ((n + 3) & ~3)
                        raw = raw[:at] + _pptr(friends_sprite) + raw[at + 12:]
                else:
                    raw = _with_go(raw, go.path_id)
                new = new_raw(o, raw)
                if b"MaskableGraphic+CullStateChangedEvent" in raw and image_id is None:
                    image_id = new.path_id
            else:
                t = o.read_typetree()
                t["m_GameObject"] = _ref(go.path_id)
                new = new_object(o, t)
            comps.append((cls, _ref(new.path_id)))
        for i, cls, o in later:                          # same place as in JournalBtn
            new = new_raw(o, _button_raw(o.get_raw_data(), go.path_id, image_id))
            comps[i] = (cls, _ref(new.path_id))
        go.save_typetree(dict(gt, m_Component=comps, m_Name=name or gt["m_Name"]))
        for c in st["m_Children"]:
            kid = copy(objs[c["m_PathID"]], rt.path_id)
            rt_tree["m_Children"].append(_ref(kid))
        return rt.path_id

    new_rt = copy(journal, lst.path_id, GO_NAME)
    lt = tree(lst)
    lt["m_Children"].insert(0, _ref(new_rt))             # top of the menu, above Journal
    lt["m_SizeDelta"]["y"] = float(lt["m_SizeDelta"]["y"]) + ROW
    for o, t in trees.values():
        o.save_typetree(t)
    return new_rt


if __name__ == "__main__":                               # preview the icon
    import sys
    out = sys.argv[1] if len(sys.argv) > 1 else "ic_friends_preview.png"
    im = render_icon(64)
    bg = Image.new("RGBA", (64, 64), (60, 70, 90, 255))
    bg.alpha_composite(im)
    bg.resize((256, 256), Image.NEAREST).save(out)
    print(out)
