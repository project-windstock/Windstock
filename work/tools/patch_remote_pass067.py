"""Make the 0.67 iOS game's Premium Raid Pass (item 1402) look and read as the Remote Raid Pass.

The 0.71 server shows a trainer's Remote Raid Passes as bag item 1402 (raid071.sync_bag), so the
game's own raid screen offers them with its pass animation. This swaps that item's picture
(sharedassets0 Texture2D "Item_1402", 256x256 RGBA) for the remote-pass art and renames it in the
encrypted "items" text table (resources.assets).

    python3 work/tools/patch_remote_pass067.py <game067/Data> [remote_raid_pass.png]
    python3 work/tools/patch_remote_pass067.py --android <assets/bin/Data> [remote_raid_pass.png]

--android = the 0.71 APK's Data: the items table is a hash-named file and sharedassets0 is cut
into 1 MB .splitN chunks (the picture is ETC2 RGBA there; UnityPy re-encodes it with etcpak).

Also the raid Helper (raid071 wallet "helpers", shown in the bag as item 1403 =
ITEM_LEGENDARY_RAID_TICKET, which the 0.67 game knows but our server never gives out as an EX
pass): a new Texture2D + Sprite "Item_1403" from raid_art/raid_helper.png, ItemSpriteLookup
sprites[1403] -> it, the shop tiles (iapSprites raidhelper / remoteraidpass) and its names.

Runs again safely (it always rewrites the same values). Needs UnityPy 1.25, Pillow, pycryptodome
(work/server071/.venv has them).
"""
import base64
import copy
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import unitypy_fix  # noqa: E402,F401  -- must come before UnityPy loads anything
import UnityPy  # noqa: E402
from Crypto.Cipher import AES  # noqa: E402
from PIL import Image  # noqa: E402

TEXT_KEY = bytes.fromhex("9edcbe74a8b3d222334f5023aa36182fd9ce9f39482b985875c32ffc3fc061e8")
TEXT_IV = bytes.fromhex("03d9f1a7ec5a305a211f078d0900236a")
ART = os.path.join(HERE, "..", "server071", "raid_art", "remote_raid_pass.png")
HELPER_ART = os.path.join(HERE, "..", "server071", "raid_art", "raid_helper.png")
HELPER_ITEM = 1403
HELPER_DESC = "A Helper is a trainer who joins your next Raid Battle and fights with you."

DESC = "A Remote Raid Pass lets you join a Raid Battle from far away."
TABLES = {                      # table -> {key: English}; English goes in every language column
    "items": {
        "paidraidticket.1_title": "Remote Raid Pass",
        "paidraidticket.1_description": DESC,
        "remoteraidpass.1_title": "Remote Raid Pass",          # shop tiles (our SKUs)
        "remoteraidpass.1_description": DESC,
        "raidhelper.1_title": "Helper",
        "raidhelper.1_description": HELPER_DESC,
    },
    "gymsv2": {                 # the bag, the raid screen and the pass confirmation read these
        "item_paid_raid_ticket_name": "Remote Raid Pass",
        "item_paid_raid_ticket_desc": DESC,
        "paid_raid_ticket_details_desc": DESC + "\\n\\nBuy more in the shop.",
        "item_legendary_raid_ticket_name": "Helper",
        "item_legendary_raid_ticket_desc": HELPER_DESC,
        "legendary_raid_ticket_details_desc": HELPER_DESC + "\\n\\nBuy more in the shop.",
    },
}
TEXTS = {k: v for t in TABLES.values() for k, v in t.items()}


def _write(path, data):
    tmp = path + ".tmp"
    with open(tmp, "wb") as fh:
        fh.write(data)
    os.replace(tmp, path)


def _decrypt(b64):
    pt = AES.new(TEXT_KEY, AES.MODE_CBC, TEXT_IV).decrypt(base64.b64decode(b64))
    return pt[:-pt[-1]].decode("utf-8")


def _encrypt(text):
    pt = text.encode("utf-8")
    pad = 16 - len(pt) % 16
    return base64.b64encode(AES.new(TEXT_KEY, AES.MODE_CBC, TEXT_IV).encrypt(pt + bytes([pad]) * pad)).decode()


SPLIT = 1048576


def patch_picture(data_dir, art, android=False):
    path = os.path.join(data_dir, "sharedassets0.assets" + (".split0" if android else ""))
    env = UnityPy.load(path)
    done = 0
    for o in env.objects:
        if o.type.name == "Texture2D" and o.peek_name() == "Item_1402":
            tex = o.read()
            img = Image.open(art).convert("RGBA")
            if img.size != (tex.m_Width, tex.m_Height):
                img = img.resize((tex.m_Width, tex.m_Height), Image.LANCZOS)
            tex.image = img
            tex.save()
            done += 1
    if done != 1:
        raise SystemExit(f"Item_1402 texture: found {done}, expected 1")
    patch_helper(env)
    data = env.file.save()
    if not android:
        _write(path, data)
        return
    base = os.path.join(data_dir, "sharedassets0.assets.split")
    old = 0
    while os.path.exists(base + str(old)):
        old += 1
    parts = [data[i:i + SPLIT] for i in range(0, len(data), SPLIT)]
    for i, chunk in enumerate(parts):
        _write(base + str(i), chunk)
    for i in range(len(parts), old):          # the patched file got shorter
        os.remove(base + str(i))
    return [os.path.basename(base + str(i)) for i in range(max(old, len(parts)))]


def _new_object(sf, template, data_dict):
    """A clone of template (same class + script index) under a new path id, holding data_dict."""
    obj = copy.copy(template)
    obj.path_id = max(sf.objects) + 1
    obj.data = None
    sf.objects[obj.path_id] = obj
    unitypy_fix.inherit(obj, template)
    obj.save_typetree(data_dict)
    return obj


def patch_helper(env):
    """Item_1403 picture (new Texture2D + Sprite, cloned from Item_1402's) and ItemSpriteLookup:
    sprites[1403] -> it; iapSprites raidhelper(.1) -> it, remoteraidpass(.1) -> Item_1402."""
    sf = env.file
    by_name = {}
    for o in sf.objects.values():
        if o.type.name in ("Texture2D", "Sprite"):
            n = o.peek_name()
            if n in ("Item_1402", "Item_1403"):
                by_name[(o.type.name, n)] = o
    tex_tpl, spr_tpl = by_name[("Texture2D", "Item_1402")], by_name[("Sprite", "Item_1402")]
    img = Image.open(HELPER_ART).convert("RGBA")
    tex_obj = by_name.get(("Texture2D", "Item_1403"))
    if tex_obj is None:
        tt = tex_tpl.read_typetree()
        tt["m_Name"] = "Item_1403"
        tex_obj = _new_object(sf, tex_tpl, tt)
    tex = tex_obj.read()
    tex.m_Name = "Item_1403"                       # read() of a fresh clone shows the template's
    if img.size != (tex.m_Width, tex.m_Height):
        img = img.resize((tex.m_Width, tex.m_Height), Image.LANCZOS)
    tex.image = img
    tex.save()
    spr_obj = by_name.get(("Sprite", "Item_1403"))
    if spr_obj is None:
        sp = spr_tpl.read_typetree()
        sp["m_Name"] = "Item_1403"
        sp["m_RD"]["texture"] = {"m_FileID": 0, "m_PathID": tex_obj.path_id}
        spr_obj = _new_object(sf, spr_tpl, sp)
    # ItemSpriteLookup: the MonoBehaviour whose sprites[] has {1402, Item_1402}
    key = struct.pack("<iiq", 1402, 0, spr_tpl.path_id)
    lookup = next((o for o in sf.objects.values()
                   if o.type.name == "MonoBehaviour" and key in o.get_raw_data()), None)
    if lookup is None:
        raise SystemExit("ItemSpriteLookup not found")
    raw = lookup.get_raw_data()
    off = 28                                       # m_GameObject, m_Enabled, m_Script, m_Name
    n = struct.unpack_from("<i", raw, off)[0]
    off = (off + 4 + n + 3) & ~3
    sprites_at = off
    n = struct.unpack_from("<i", raw, off)[0]
    entries = [struct.unpack_from("<iiq", raw, off + 4 + 16 * k) for k in range(n)]
    off += 4 + 16 * n
    entries = [e for e in entries if e[0] != HELPER_ITEM] + [(HELPER_ITEM, 0, spr_obj.path_id)]
    block = struct.pack("<i", len(entries)) + b"".join(struct.pack("<iiq", *e) for e in entries)
    raw = raw[:sprites_at] + block + raw[off:]
    off = sprites_at + len(block)
    n = struct.unpack_from("<i", raw, off)[0]      # altSprites {Item, Sprite}
    off += 4 + 16 * n
    iap_at = off
    count = struct.unpack_from("<i", raw, off)[0]
    off += 4
    blobs = []
    for _ in range(count):
        L = struct.unpack_from("<i", raw, off)[0]
        sku = raw[off + 4:off + 4 + L].decode()
        end = ((off + 4 + L + 3) & ~3) + 12
        blobs.append((sku, raw[off:end]))
        off = end
    tail = raw[off:]
    ours = {}
    for sku, pid in (("raidhelper.1", spr_obj.path_id), ("raidhelper", spr_obj.path_id),
                     ("remoteraidpass.1", spr_tpl.path_id), ("remoteraidpass", spr_tpl.path_id)):
        b = sku.encode()
        ours[sku] = struct.pack("<i", len(b)) + b + b"\0" * ((4 - len(b) % 4) % 4) + struct.pack("<iq", 0, pid)
    kept = [blob for sku, blob in blobs if sku not in ours] + list(ours.values())
    lookup.set_raw_data(raw[:iap_at] + struct.pack("<i", len(kept)) + b"".join(kept) + tail)


def _table_file(data_dir, name):
    """iOS: resources.assets. Android: the hash-named file holding that TextAsset."""
    res = os.path.join(data_dir, "resources.assets")
    if os.path.exists(res):
        return res
    for f in sorted(os.listdir(data_dir)):
        p = os.path.join(data_dir, f)
        if len(f) != 32 or not os.path.isfile(p):
            continue
        try:
            env = UnityPy.load(p)
            if any(o.type.name == "TextAsset" and o.peek_name() == name for o in env.objects):
                return p
        except Exception:
            continue
    raise SystemExit(f"{name} table not found")


def _patch_table(env, name, rows):
    target = next((o for o in env.objects if o.type.name == "TextAsset" and o.peek_name() == name), None)
    if target is None:
        raise SystemExit(f"{name} table not found")
    tt = target.read_typetree()
    script = tt["m_Script"]
    if isinstance(script, bytes):
        script = script.decode("ascii")
    table = _decrypt(script.strip())
    lines = table.split("\n")
    header = lines[0].split("\t")
    quoted = header[0].startswith('"')
    cell = (lambda v: f'"{v}"') if quoted else (lambda v: v)
    hit = 0
    for i, line in enumerate(lines):
        cols = line.split("\t")
        key = cols[0].strip('"')
        if key in rows:
            lines[i] = "\t".join([cols[0]] + [cell(rows[key])] * (len(header) - 1))
            hit += 1
    have = {l.split("\t", 1)[0].strip('"') for l in lines}
    while lines and lines[-1] == "":
        lines.pop()
    for key, en in rows.items():                  # rows the stock table doesn't have
        if key not in have:
            lines.append("\t".join([cell(key)] + [cell(en)] * (len(header) - 1)))
    tt["m_Script"] = _encrypt("\n".join(lines) + ("\n" if table.endswith("\n") else ""))
    target.save_typetree(tt)


def _table_keys(env, name):
    o = next((o for o in env.objects if o.type.name == "TextAsset" and o.peek_name() == name), None)
    if o is None:
        return set()
    script = o.read_typetree()["m_Script"]
    if isinstance(script, bytes):
        script = script.decode("ascii")
    return {l.split("\t", 1)[0].strip('"') for l in _decrypt(script.strip()).split("\n")}


def patch_texts(data_dir):
    """-> the files written. A key the game already has in "general" (0.71 Android keeps
    item_legendary_raid_ticket_name there) is replaced in place: the game merges every table
    into one dictionary, so the same key in two tables must never happen."""
    tables = {n: dict(r) for n, r in TABLES.items()}
    try:
        gpath = _table_file(data_dir, "general")
        in_general = _table_keys(UnityPy.load(gpath), "general")
    except SystemExit:
        in_general = set()
    moved = {}
    for name, rows in tables.items():
        for k in [k for k in rows if k in in_general]:
            moved[k] = rows.pop(k)
    if moved:
        tables["general"] = moved
    by_file = {}
    for name, rows in tables.items():
        if rows:
            by_file.setdefault(_table_file(data_dir, name), []).append((name, rows))
    for path, tabs in by_file.items():
        env = UnityPy.load(path)
        for name, rows in tabs:
            _patch_table(env, name, rows)
        _write(path, env.file.save())
    return [os.path.basename(p) for p in by_file]


def main(argv):
    android = "--android" in argv
    argv = [a for a in argv if a != "--android"]
    if len(argv) < 2:
        raise SystemExit(__doc__)
    data_dir = argv[1]
    art = argv[2] if len(argv) > 2 else ART
    pics = patch_picture(data_dir, art, android) or ["sharedassets0.assets"]
    texts = patch_texts(data_dir)
    print(f"remote raid pass + helper: Item_1402/Item_1403 pictures + {len(TEXTS)} texts patched in {data_dir}")
    if android:                                 # patch_apk.sh zips these back into the APK
        print("FILES " + " ".join(pics + texts))


if __name__ == "__main__":
    main(sys.argv)
