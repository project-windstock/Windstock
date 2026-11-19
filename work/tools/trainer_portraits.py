#!/usr/bin/env python3
"""Friends-list trainer portraits rendered from the 0.35 client's REAL avatar.

The 2016 trainer is one skinned mesh per gender (MaleAvatarMesh / FemaleAvatarMesh,
Mixamo rig, T-pose) whose UVs point into a 1024x1024 atlas the game builds at run
time: AvatarCustomizationSet.avatarTextureLayout puts each slot's chosen texture
(Skin_M_02, Hair_F_05, ...) in a fixed rect. Every option of a slot is a full
texture for the SAME rect, so the geometry -- which pixel of the portrait shows
which slot, and where in that slot's texture -- never changes with the look.

So this renders, per gender, ONE head-and-shoulders view (arms lowered from the
T-pose), and for every slot option writes a premultiplied RGBA layer holding just
that slot's pixels, already lit. A look is then the SUM of one layer per slot
(friends_portrait.py on the server, pure Python, no numpy/PIL needed there).

    python3 work/tools/trainer_portraits.py <game Data dir> [--out work/server/friends_art/trainer]
    python3 work/tools/trainer_portraits.py <Data> --preview out.png   # contact sheet

The Data dir is any 0.35 iOS Payload/pokemongo.app/Data (needs sharedassets0.assets + .resS).
"""
import argparse, json, os, struct, sys, zlib

import numpy as np
import UnityPy
from PIL import Image
from UnityPy.helpers.MeshHelper import MeshHandler

SLOTS = ["Skin", "Hair", "Shirt", "Pants", "Hat", "Shoes", "Eyes", "Backpack"]
SIZE = 288          # final portrait (square; 96 pt @3x)
SS = 4              # supersampling
ATLAS = 1024


# ---------------------------------------------------------------- asset reading
def _hdr(raw):
    """Offset of the first script field in a MonoBehaviour's raw data."""
    p = 12 + 4 + 12
    n = struct.unpack_from("<i", raw, p)[0]
    p += 4 + n
    return (p + 3) & ~3


def load_sets(env):
    """{avatar_id: {"layout": {slot: (x,y,w,h)}, "options": {slot: {id: Texture2D obj}}}}"""
    objs = {o.path_id: o for o in env.objects}
    sets = {}
    for o in env.objects:
        if o.type.name != "MonoBehaviour":
            continue
        try:
            cn = o.read(check_read=False).m_Script.read().m_ClassName
        except Exception:
            continue
        if cn != "AvatarCustomizationSet":
            continue
        raw = o.get_raw_data()
        p = _hdr(raw)
        n = struct.unpack_from("<i", raw, p)[0]; p += 4
        layout = {}
        for _ in range(n):
            s, x, y, w, h = struct.unpack_from("<i4f", raw, p); p += 20
            layout[SLOTS[s]] = (x, y, w, h)
        aid = struct.unpack_from("<i", raw, p)[0]; p += 4
        prefab = struct.unpack_from("<iq", raw, p)[1]; p += 12
        options = {}
        for sl in SLOTS:
            k = struct.unpack_from("<i", raw, p)[0]; p += 4
            opts = {}
            for _ in range(k):
                pid = struct.unpack_from("<iq", raw, p)[1]; p += 12
                r = objs[pid].get_raw_data()
                q = _hdr(r)
                tex = struct.unpack_from("<iq", r, q)[1]; q += 12 + 4 + 12
                ln = struct.unpack_from("<i", r, q)[0]
                q = (q + 4 + ln + 3) & ~3
                oid = struct.unpack_from("<i", r, q)[0]
                opts[oid] = objs[tex]
            options[sl] = opts
        sets[aid] = {"layout": layout, "options": options, "prefab": prefab}
    return sets


def load_mesh(env, mesh_name):
    """Vertices/normals/uv/bone weights + bone names and joint positions (mesh space)."""
    smr = None
    for o in env.objects:
        if o.type.name != "SkinnedMeshRenderer":
            continue
        try:
            r = o.read()
        except Exception:
            continue
        m = r.m_Mesh.read()
        if m.m_Name == mesh_name:
            smr, mesh = r, m
            break
    assert smr is not None, mesh_name
    h = MeshHandler(mesh)
    h.process()
    V = np.array(h.m_Vertices, float)
    N = np.array(h.m_Normals, float)
    UV = np.array(h.m_UV0, float)
    BI = np.array(h.m_BoneIndices, int)
    BW = np.array(h.m_BoneWeights, float)
    F = np.array(h.m_IndexBuffer, int).reshape(-1, 3)
    names = [b.read().m_GameObject.read().m_Name.split(":")[-1] for b in smr.m_Bones]
    joints = []
    for bp in mesh.m_BindPose:
        M = np.array([[bp.e00, bp.e01, bp.e02, bp.e03], [bp.e10, bp.e11, bp.e12, bp.e13],
                      [bp.e20, bp.e21, bp.e22, bp.e23], [bp.e30, bp.e31, bp.e32, bp.e33]])
        joints.append(np.linalg.inv(M)[:3, 3])
    return dict(V=V, N=N, UV=UV, BI=BI, BW=BW, F=F, names=names, joints=np.array(joints))


# ---------------------------------------------------------------- posing
def _rot(axis, deg):
    a = np.radians(deg)
    axis = np.asarray(axis, float) / np.linalg.norm(axis)
    x, y, z = axis
    c, s, C = np.cos(a), np.sin(a), 1 - np.cos(a)
    return np.array([[c + x*x*C, x*y*C - z*s, x*z*C + y*s],
                     [y*x*C + z*s, c + y*y*C, y*z*C - x*s],
                     [z*x*C - y*s, z*y*C + x*s, c + z*z*C]])


def pose(m, arm_down=30.0, elbow=12.0):
    """Lower both arms from the rest A-pose (45 deg) to hanging; more than ~40 puts them inside the body."""
    names, J = m["names"], m["joints"]
    nb = len(names)
    R = np.tile(np.eye(3), (nb, 1, 1))
    T = np.zeros((nb, 3))
    idx = {n: i for i, n in enumerate(names)}
    for side in ("Left", "Right"):
        arm, fore = idx[side + "Arm"], idx[side + "ForeArm"]
        sgn = 1 if J[arm][0] > 0 else -1           # which way this arm points (x)
        Ra = _rot([0, 0, 1], -sgn * arm_down)
        Re = _rot([0, 1, 0], sgn * elbow)          # forearm swings a little forward
        pa, pe = J[arm], Ra @ (J[fore] - J[arm]) + J[arm]
        for i, n in enumerate(names):
            if not n.startswith(side) or n.startswith(side + "Shoulder") or "Leg" in n \
                    or "Foot" in n or "Toe" in n or "UpLeg" in n:
                continue
            if n == side + "Arm":
                R[i], T[i] = Ra, pa - Ra @ pa
            else:   # forearm, hand, fingers: arm rotation, then the elbow bend
                Rf = Re @ Ra
                R[i] = Rf
                T[i] = Re @ (pa - Ra @ pa - pe) + pe
    V, N = m["V"], m["N"]
    Vp = np.zeros_like(V)
    Np = np.zeros_like(N)
    for k in range(4):
        b, w = m["BI"][:, k], m["BW"][:, k][:, None]
        Vp += w * (np.einsum("nij,nj->ni", R[b], V) + T[b])
        Np += w * np.einsum("nij,nj->ni", R[b], N)
    Np /= np.linalg.norm(Np, axis=1, keepdims=True) + 1e-9
    return Vp, Np


# ---------------------------------------------------------------- raster
def rasterize(m, V, N, view):
    """-> per-pixel (at SIZE*SS) uv, normal, coverage. Orthographic front view."""
    W = SIZE * SS
    cx, cy, half, face_z = view
    # screen: x right, y down; the trainer faces +z or -z (face_z = +1/-1)
    sx = (V[:, 0] * -face_z - cx) / half * (W / 2) + W / 2
    sy = (cy - V[:, 1]) / half * (W / 2) + W / 2
    sz = V[:, 2] * face_z                      # bigger = closer to the camera
    depth = np.full((W, W), -1e9)
    uvb = np.zeros((W, W, 2))
    nb = np.zeros((W, W, 3))
    hit = np.zeros((W, W), bool)
    F, UV = m["F"], m["UV"]
    for a, b, c in F:
        x0, x1, x2 = sx[a], sx[b], sx[c]
        y0, y1, y2 = sy[a], sy[b], sy[c]
        mnx, mxx = int(max(0, np.floor(min(x0, x1, x2)))), int(min(W - 1, np.ceil(max(x0, x1, x2))))
        mny, mxy = int(max(0, np.floor(min(y0, y1, y2)))), int(min(W - 1, np.ceil(max(y0, y1, y2))))
        if mnx > mxx or mny > mxy:
            continue
        den = (y1 - y2) * (x0 - x2) + (x2 - x1) * (y0 - y2)
        if abs(den) < 1e-12:
            continue
        xs, ys = np.meshgrid(np.arange(mnx, mxx + 1) + 0.5, np.arange(mny, mxy + 1) + 0.5)
        l0 = ((y1 - y2) * (xs - x2) + (x2 - x1) * (ys - y2)) / den
        l1 = ((y2 - y0) * (xs - x2) + (x0 - x2) * (ys - y2)) / den
        l2 = 1 - l0 - l1
        ins = (l0 >= -1e-6) & (l1 >= -1e-6) & (l2 >= -1e-6)
        if not ins.any():
            continue
        z = l0 * sz[a] + l1 * sz[b] + l2 * sz[c]
        sub = depth[mny:mxy + 1, mnx:mxx + 1]
        win = ins & (z > sub)
        if not win.any():
            continue
        sub[win] = z[win]
        L = np.stack([l0, l1, l2], -1)[win]
        uvb[mny:mxy + 1, mnx:mxx + 1][win] = L @ UV[[a, b, c]]
        nb[mny:mxy + 1, mnx:mxx + 1][win] = L @ N[[a, b, c]]
        hit[mny:mxy + 1, mnx:mxx + 1][win] = True
    nb /= np.linalg.norm(nb, axis=2, keepdims=True) + 1e-9
    nb[..., 0] *= -face_z    # into screen space: x right, z toward camera
    nb[..., 2] *= face_z
    return uvb, nb, hit


def shade(nrm):
    """The avatar shader's look, roughly: warm key + ambient wrap + cool/warm rims."""
    key = np.array([-0.45, 0.55, 0.70]); key /= np.linalg.norm(key)
    d = np.clip((nrm @ key) * 0.5 + 0.5, 0, 1)                 # half-lambert
    amb = np.array([1.0, 0.935, 0.853])
    lit = 0.62 + 0.48 * d
    col = lit[..., None] * np.array([1.0, 0.985, 0.96]) * (0.85 + 0.15 * amb)
    rim = np.clip(1 - nrm[..., 2], 0, 1) ** 3 * 0.44
    up = np.clip(nrm[..., 1], 0, 1)
    rimc = rim[..., None] * (up[..., None] * np.array([1.0, 1.0, 0.816]) +
                             (1 - up[..., None]) * np.array([0.596, 0.598, 1.0]))
    return col, rimc * 0.55


def slot_of(uv, layout):
    """Atlas slot index per pixel (-1 = none) + the slot-local 0..1 coordinates."""
    px, py = uv[..., 0] * ATLAS, (1 - uv[..., 1]) * ATLAS   # layout rects are top-down
    sl = np.full(uv.shape[:2], -1)
    lu = np.zeros(uv.shape[:2]); lv = np.zeros(uv.shape[:2])
    for i, s in enumerate(SLOTS):
        x, y, w, h = layout[s]
        m = (px >= x) & (px < x + w) & (py >= y) & (py < y + h)
        sl[m] = i
        lu[m] = (px[m] - x) / w
        lv[m] = (py[m] - y) / h
    return sl, lu, lv


VIEWS = {
    # cx, cy (mesh units, centre of the frame), half-height, which z the face points to
    0: None, 1: None,
}


def auto_view(m, V, face_z):
    """Frame from the chest up, centred on the head (from the Head/Neck joints)."""
    idx = {n: i for i, n in enumerate(m["names"])}
    J = m["joints"]
    head, neck = J[idx["Head"]], J[idx["Neck"]]
    hh = V[:, 1].max() - neck[1]                  # neck -> top of head (hat)
    half = hh * 1.15                              # wide enough for the upper arms
    cy = neck[1] + hh * 0.30
    return (head[0] * -face_z, cy, half, face_z)


def render_gender(env, aset, mesh_name, face_z, out_dir, gender_key, tex_cache):
    m = load_mesh(env, mesh_name)
    V, N = pose(m)
    view = auto_view(m, V, face_z)
    uv, nrm, hit = rasterize(m, V, N, view)
    sl, lu, lv = slot_of(uv, aset["layout"])
    sl[~hit] = -1
    col, rim = shade(nrm)
    W = SIZE * SS
    meta = {}
    layers = {}
    for si, s in enumerate(SLOTS):
        mask = sl == si
        meta[s] = []
        for oid, tex in sorted(aset["options"][s].items()):
            name = tex.peek_name()
            if name not in tex_cache:
                tex_cache[name] = np.asarray(tex.read().image.convert("RGB"), float) / 255.0
            T = tex_cache[name]
            th, tw = T.shape[:2]
            img = np.zeros((W, W, 4))
            if mask.any():
                tx = np.clip((lu[mask] * tw).astype(int), 0, tw - 1)
                ty = np.clip((lv[mask] * th).astype(int), 0, th - 1)
                c = T[ty, tx] * col[mask] + rim[mask]
                img[mask, :3] = np.clip(c, 0, 1)
                img[mask, 3] = 1
            # box-downsample premultiplied (rgb already * alpha since alpha is 0/1)
            small = img.reshape(SIZE, SS, SIZE, SS, 4).mean((1, 3))
            layers[(s, oid)] = small
            if not small[..., 3].any():
                continue                    # not in the frame (pants, shoes)
            meta[s].append(oid)
            if out_dir:
                q = np.clip(np.round(small * 255), 0, 255).astype(np.uint8)
                with open(os.path.join(out_dir, f"{gender_key}_{s.lower()}_{oid}.bin"), "wb") as f:
                    f.write(zlib.compress(q.tobytes(), 9))
    return meta, layers


def compose(layers, look):
    out = np.zeros((SIZE, SIZE, 4))
    for s in SLOTS:
        out += layers[(s, look.get(s, 0))]
    out = np.clip(out, 0, 1)
    a = out[..., 3:4]
    rgb = np.where(a > 0, out[..., :3] / np.maximum(a, 1e-6), 0)
    return Image.fromarray(np.round(np.concatenate([rgb, a], -1) * 255).astype(np.uint8))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("data")
    ap.add_argument("--out")
    ap.add_argument("--preview")
    ap.add_argument("--face", type=int, default=1, help="+1 / -1: which z the face points to")
    a = ap.parse_args()
    env = UnityPy.load(os.path.join(a.data, "sharedassets0.assets"))
    sets = load_sets(env)
    if a.out:
        os.makedirs(a.out, exist_ok=True)
    tex_cache = {}
    meta = {"size": SIZE, "slots": SLOTS}
    allayers = {}
    for aid, mesh, key in ((0, "MaleAvatarMesh", "m"), (1, "FemaleAvatarMesh", "f")):
        mt, ly = render_gender(env, sets[aid], mesh, a.face, a.out, key, tex_cache)
        meta[key] = mt
        allayers[key] = ly
        print(key, {s: len(v) for s, v in mt.items()})
    if a.out:
        # the server puts this in the picture urls: phones cache by path, so new art = new path
        crc = 0
        for fn in sorted(os.listdir(a.out)):
            if fn.endswith(".bin"):
                with open(os.path.join(a.out, fn), "rb") as fh:
                    crc = zlib.crc32(fh.read(), crc)
        meta["version"] = "%08x" % crc
        with open(os.path.join(a.out, "index.json"), "w") as f:
            json.dump(meta, f, indent=1)
    if a.preview:
        looks = [{}, {"Hair": 3, "Skin": 2, "Hat": 1, "Shirt": 1, "Eyes": 2},
                 {"Hair": 4, "Skin": 3, "Hat": 2, "Shirt": 2, "Eyes": 4, "Backpack": 2},
                 {"Hair": 2, "Skin": 1, "Hat": 0, "Shirt": 0, "Eyes": 1}]
        sheet = Image.new("RGBA", (SIZE * len(looks), SIZE * 2), (210, 235, 220, 255))
        for gi, g in enumerate(("m", "f")):
            for li, lk in enumerate(looks):
                im = compose(allayers[g], lk)
                sheet.alpha_composite(im, (li * SIZE, gi * SIZE))
        sheet.save(a.preview)


if __name__ == "__main__":
    main()
