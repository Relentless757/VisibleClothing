"""Material maps: which real material each texel of an item is (uniform cloth, nylon webbing, hook-and-loop, hard
plastic, metal, rubber, tape, clear glass...).

Tripo bakes one roughness map that barely tells a knee pad from the trousers, and no usable metallic map, so on its own
every part of an outfit reads as the same cloth. A pack item can have a material map:

    <pack>/materials/<Item>_material.png   color-coded ID map in the item's UV space (any size; sampled nearest)

tools/prep_textures.py turns it into per-texel roughness / metallic, puts fabric grain only on the soft materials,
and "glass" texels become a transparent submesh (tools/pack_unity.py + Unity's BuildClothing).

The maps are made by small scripts, <pack>/materials/make_<Item>.py, with the helpers here: features() gives per
texel the 3D point on the fitted male mesh, its mesh component (separate pieces of geometry, numbered by size),
albedo, Tripo's roughness and how busy the normal map is; save() writes the PNG; preview() renders the item with the
material colors next to its texture (front, back, sides) to check the result. A map can also be repainted by hand in
any image editor: use the exact PALETTE colors, no antialiasing.

    python tools/material_map.py preview <pack folder> <Item>      (VC_PACK not needed)
"""
import json
import os
import subprocess
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

# name: color in the map, roughness, metallic, grain (multiplier on the item's fabric grain), albedo gain
PALETTE = {
    "fabric":  ((128, 128, 128), 0.88, 0.0, 1.0, 1.0),   # woven uniform cloth
    "nylon":   ((60, 110, 210), 0.74, 0.0, 0.5, 1.0),    # Cordura vest / pouches, webbing straps, belts
    "velcro":  ((160, 60, 200), 0.96, 0.0, 1.4, 1.0),    # hook-and-loop panels
    "leather": ((150, 90, 40), 0.60, 0.0, 0.3, 1.0),
    "rubber":  ((45, 45, 45), 0.82, 0.0, 0.15, 1.0),     # soles, cushions, grips
    "plastic": ((235, 200, 40), 0.48, 0.0, 0.0, 1.0),    # pads, shells, holster, buckles, polymer magazines
    "metal":   ((220, 60, 50), 0.40, 0.9, 0.0, 1.3),     # buckles, rivets, zippers, eyelets, steel magazines
    "tape":    ((90, 210, 200), 0.42, 0.35, 0.1, 1.0),   # duct tape
    "lens":    ((250, 140, 220), 0.10, 0.0, 0.0, 1.0),   # opaque glossy lenses (goggles)
    "glass":   ((255, 255, 255), 0.04, 0.0, 0.0, 1.0),   # clear: drawn see-through (own submesh)
    # added for the RIOT set (new names go at the end: a map stores colors, and NAMES order is the id order)
    "suede":   ((190, 120, 170), 0.84, 0.0, 0.5, 1.0),   # napped leather: grip palms
    "clothtape": ((200, 180, 120), 0.70, 0.0, 0.3, 1.0), # cloth / gaffer tape (no foil, unlike "tape")
}
NAMES = list(PALETTE)


def _blender():
    return os.environ.get("BLENDER") or "F:/Game Related Programs/Creation Stuff/Blender Foundation/Blender 5.3/blender.exe"


def map_path(pack_dir, item):
    return os.path.join(pack_dir, "materials", f"{item}_material.png")


def load_ids(path, size):
    """Material map -> (size, size) array of PALETTE indices (-1 = not one of the colors)."""
    im = np.asarray(Image.open(path).convert("RGB").resize((size, size), Image.NEAREST), np.int32)
    ids = np.full(im.shape[:2], -1, np.int16)
    for i, n in enumerate(NAMES):
        c = np.array(PALETTE[n][0])
        ids[(np.abs(im - c).sum(2) <= 6)] = i
    return ids


class Features:
    """Per texel of an N x N map: P (3D point, Unity meters, male fit; +X = the wearer's right, +Z = front),
    nrm (face normal), tri, comp (mesh component, 0 = largest; -1 off the mesh), island (UV island, 0 = largest), mask, alb (0-1 RGB), lum, sat, trough (Tripo roughness), busy (normal-map detail)."""


def _components(V, T):
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    _, inv = np.unique(np.round(V, 5), axis=0, return_inverse=True)
    inv = inv.ravel()
    Tw = inv[T]
    n = inv.max() + 1
    r = np.concatenate([Tw[:, 0], Tw[:, 1], Tw[:, 2]])
    c = np.concatenate([Tw[:, 1], Tw[:, 2], Tw[:, 0]])
    _, lab = connected_components(coo_matrix((np.ones(len(r)), (r, c)), shape=(n, n)), directed=False)
    flab = lab[Tw[:, 0]]
    order = np.argsort(-np.bincount(flab))
    ren = np.empty_like(order)
    ren[order] = np.arange(len(order))
    return ren[flab]


def _rasterize_ids(UV, T, N):
    """Triangle index per texel (-1 = none)."""
    tri = np.full((N, N), -1, np.int32)
    uv = UV[T] * N
    uv[:, :, 1] = N - uv[:, :, 1]
    for t in range(len(T)):
        a, b, c = uv[t]
        x0, x1 = int(max(0, np.floor(min(a[0], b[0], c[0])))), int(min(N - 1, np.ceil(max(a[0], b[0], c[0]))))
        y0, y1 = int(max(0, np.floor(min(a[1], b[1], c[1])))), int(min(N - 1, np.ceil(max(a[1], b[1], c[1]))))
        if x1 < x0 or y1 < y0:
            continue
        d = (b[1] - c[1]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[1] - c[1])
        if abs(d) < 1e-12:
            continue
        xs, ys = np.meshgrid(np.arange(x0, x1 + 1) + 0.5, np.arange(y0, y1 + 1) + 0.5)
        l1 = ((b[1] - c[1]) * (xs - c[0]) + (c[0] - b[0]) * (ys - c[1])) / d
        l2 = ((c[1] - a[1]) * (xs - c[0]) + (a[0] - c[0]) * (ys - c[1])) / d
        inside = (l1 >= -0.02) & (l2 >= -0.02) & (1 - l1 - l2 >= -0.02)
        tri[ys[inside].astype(int), xs[inside].astype(int)] = t
    return tri


def _islands(V, UV, T):
    """UV island per triangle (vertices joined where position and UV both match), numbered by size (0 = largest)."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    _, inv = np.unique(np.round(np.hstack([V, UV]), 5), axis=0, return_inverse=True)
    inv = inv.ravel()
    Tw = inv[T]
    n = inv.max() + 1
    r = np.concatenate([Tw[:, 0], Tw[:, 1], Tw[:, 2]])
    c = np.concatenate([Tw[:, 1], Tw[:, 2], Tw[:, 0]])
    _, lab = connected_components(coo_matrix((np.ones(len(r)), (r, c)), shape=(n, n)), directed=False)
    flab = lab[Tw[:, 0]]
    order = np.argsort(-np.bincount(flab))
    ren = np.empty_like(order)
    ren[order] = np.arange(len(order))
    return ren[flab]


def one_side(V, T, kind):
    """Gloves and boots: the left one is the right one mirrored and shares its UVs; keep one so each texel has one
    surface."""
    if kind in ("hands", "feet"):
        keep = (V[T][:, :, 0] < 0).all(1)
        if keep.any():
            return T[keep], np.nonzero(keep)[0]
    return T, np.arange(len(T))


def features(pack_dir, item, size=None):
    os.environ["VC_PACK"] = pack_dir
    import importlib
    import vc_pack
    importlib.reload(vc_pack)
    import prep_textures
    importlib.reload(prep_textures)
    kind = vc_pack.kind_of(item)
    N = size or (2048 if kind == "outfit" else 1024)
    cache = os.path.join(pack_dir, "build", f"matfeat_{item}_{N}.npz")
    fitted = os.path.join(vc_pack.OUT, f"{item}_male.json")
    part = json.load(open(fitted))["parts"][0]
    V, UV, T = np.array(part["verts"]), np.array(part["uv"]), np.array(part["tris"])
    comp_all = _components(V, T)
    isl_all = _islands(V, UV, T)
    T1, keep = one_side(V, T, kind)
    if os.path.exists(cache) and os.path.getmtime(cache) > os.path.getmtime(fitted):
        tri = np.load(cache)["tri"]
    else:
        tri = _rasterize_ids(UV, T1, N)
        np.savez_compressed(cache, tri=tri)
    F = Features()
    F.item, F.kind, F.N, F.V, F.T = item, kind, N, V, T1
    F.mask = tri >= 0
    ti = np.where(F.mask, tri, 0)
    tv = V[T1[ti]]                                     # (N, N, 3, 3)
    F.P = tv.mean(2)                                   # face centroid (close enough at this density)
    fn = np.cross(tv[..., 1, :] - tv[..., 0, :], tv[..., 2, :] - tv[..., 0, :])
    F.nrm = fn / (np.linalg.norm(fn, axis=-1, keepdims=True) + 1e-12)
    F.tri = np.where(F.mask, keep[ti], -1)
    F.comp = np.where(F.mask, comp_all[keep[ti]], -1)
    F.island = np.where(F.mask, isl_all[keep[ti]], -1)
    tex_item = vc_pack.texture_item(item)     # "texture_from": drawn with another item's texture
    folder = vc_pack.texture_dir(tex_item)
    m = prep_textures.find(folder) if folder else {}
    alb_src = m.get("albedo") or os.path.join(vc_pack.OUT, f"{tex_item}.png")
    F.alb = np.asarray(Image.open(alb_src).convert("RGB").resize((N, N), Image.LANCZOS), np.float32) / 255
    F.lum = F.alb @ np.array([0.2126, 0.7152, 0.0722], np.float32)
    mx, mn = F.alb.max(2), F.alb.min(2)
    F.sat = (mx - mn) / (mx + 1e-4)
    F.trough = (np.asarray(Image.open(m["rough"]).convert("L").resize((N, N), Image.BILINEAR), np.float32) / 255
                if "rough" in m else np.full((N, N), 0.8, np.float32))
    nm = m.get("normal") or os.path.join(vc_pack.OUT, f"{tex_item}_n.png")
    if os.path.exists(nm):
        n = np.asarray(Image.open(nm).convert("RGB").resize((N, N), Image.BILINEAR), np.float32) / 127.5 - 1
        F.busy = ndimage.gaussian_filter(np.abs(n - ndimage.gaussian_filter(n, (2, 2, 0))).sum(2), 3)
    else:
        F.busy = np.zeros((N, N), np.float32)
    return F


# ---- selection helpers (all return (N, N) bool) ----
def box(F, lo, hi):
    lo, hi = np.array(lo), np.array(hi)
    return F.mask & (F.P >= lo).all(2) & (F.P <= hi).all(2)


def sphere(F, c, r):
    return F.mask & (np.linalg.norm(F.P - np.array(c), axis=2) <= r)


def islands(F, ids):
    return F.mask & np.isin(F.island, list(ids))


def comps(F, ids):
    return F.mask & np.isin(F.comp, list(ids))


def facing(F, d, cos=0.5):
    d = np.array(d, np.float32)
    return F.mask & ((F.nrm @ (d / np.linalg.norm(d))) >= cos)


def atlas_sheet(F, out, min_texels=400, scale=1.0, region=None):
    """The albedo with UV island outlines and numbers, plus a table of island stats (3D center, facing, size)."""
    isl = F.island
    edge = F.mask & ((np.roll(isl, 1, 0) != isl) | (np.roll(isl, 1, 1) != isl))
    img = (F.alb * 255).astype(np.uint8).copy()
    img[edge] = (255, 40, 40)
    im = Image.fromarray(img)
    dr = ImageDraw.Draw(im)
    try:
        font = ImageFont.truetype("arialbd.ttf", max(12, F.N // 90))
    except OSError:
        font = ImageFont.load_default()
    rows = []
    for i in range(isl.max() + 1):
        m = isl == i
        cnt = int(m.sum())
        if cnt < min_texels:
            continue
        ys, xs = np.nonzero(m)
        k = len(ys) // 2
        order = np.argsort(xs + ys * F.N)
        cy, cx = ys[order[k]], xs[order[k]]
        dr.text((cx, cy), str(i), fill="yellow", font=font, anchor="mm", stroke_width=2, stroke_fill="black")
        n = F.nrm[m].mean(0)
        rows.append((i, cnt, F.P[m].mean(0).round(3).tolist(), (n / (np.linalg.norm(n) + 1e-9)).round(2).tolist(),
                     round(float(F.lum[m].mean()), 2), int(np.bincount(F.comp[m]).argmax())))
    if region:
        im = im.crop(region)
    if scale != 1.0:
        im = im.resize((int(im.width * scale), int(im.height * scale)), Image.LANCZOS)
    im.save(out, quality=90)
    return rows


def new_labels(F, default="fabric"):
    return np.full((F.N, F.N), NAMES.index(default), np.int16)


def put(labels, sel, name):
    labels[sel] = NAMES.index(name)
    return labels


def clean(labels, F, size=2):
    """Majority filter inside the mesh: drops single-texel speckle from color rules."""
    out = labels.copy()
    best = np.zeros(labels.shape, np.float32)
    for i in range(len(NAMES)):
        votes = ndimage.uniform_filter((labels == i).astype(np.float32), 2 * size + 1)
        better = votes > best
        out[better] = i
        best[better] = votes[better]
    return np.where(F.mask, out, labels)


def save(pack_dir, F, labels):
    """Write <pack>/materials/<Item>_material.png; empty texels take the nearest island's material (so mipmaps and
    bilinear sampling at island borders don't pick up a wrong one)."""
    idx = ndimage.distance_transform_edt(~F.mask, return_distances=False, return_indices=True)
    full = labels[idx[0], idx[1]]
    rgb = np.zeros((F.N, F.N, 3), np.uint8)
    for i, n in enumerate(NAMES):
        rgb[full == i] = PALETTE[n][0]
    os.makedirs(os.path.join(pack_dir, "materials"), exist_ok=True)
    p = map_path(pack_dir, F.item)
    Image.fromarray(rgb).save(p)
    counts = {n: round(float((labels[F.mask] == i).mean()) * 100, 1) for i, n in enumerate(NAMES)
              if (labels[F.mask] == i).any()}
    print(F.item, "material map:", counts)
    return p


_RENDER = r'''
import bpy, sys, json, math, numpy as np
from mathutils import Vector
jpath, tex, mat, out, views = sys.argv[-5:]
views = json.loads(views)
for o in list(bpy.data.objects): bpy.data.objects.remove(o)
part = json.load(open(jpath))["parts"][0]
V = np.array(part["verts"]); T = np.array(part["tris"]); UV = np.array(part["uv"])
BV = np.stack([-V[:, 0], -V[:, 2], V[:, 1]], 1)
me = bpy.data.meshes.new("m"); me.from_pydata(BV.tolist(), [], [(int(a), int(c), int(b)) for a, b, c in T]); me.update()
uvl = me.uv_layers.new(name="uv")
loops = np.zeros(len(me.loops), np.int64); me.loops.foreach_get("vertex_index", loops)
uvl.data.foreach_set("uv", UV[loops].astype(np.float32).ravel())
ob = bpy.data.objects.new("o", me); bpy.context.scene.collection.objects.link(ob)
def mk(path):
    m = bpy.data.materials.new("t"); m.use_nodes = True; nt = m.node_tree
    ti = nt.nodes.new("ShaderNodeTexImage"); ti.image = bpy.data.images.load(path); ti.interpolation = "Closest"
    nt.links.new(ti.outputs[0], nt.nodes["Principled BSDF"].inputs[0]); return m
mats = {"tex": mk(tex), "mat": mk(mat)}
sc = bpy.context.scene; sc.render.engine = 'BLENDER_WORKBENCH'; sc.display.shading.light = 'STUDIO'
sc.display.shading.color_type = 'TEXTURE'
cam = bpy.data.objects.new('c', bpy.data.cameras.new('c')); sc.collection.objects.link(cam); sc.camera = cam
cam.data.type = 'ORTHO'
lo, hi = BV.min(0), BV.max(0); full_c = (lo + hi) / 2; full_s = float((hi - lo).max() * 1.08)
for k, v in enumerate(views):
    c = Vector(v.get("center") and [-v["center"][0], -v["center"][2], v["center"][1]] or full_c.tolist())
    s = v.get("size") or full_s
    a = math.radians(v.get("angle", 0)); el = math.radians(v.get("elev", 0))
    d = Vector((math.sin(a) * math.cos(el), -math.cos(a) * math.cos(el), math.sin(el)))
    cam.location = c + d * 5; cam.rotation_euler = (-d).to_track_quat('-Z', 'Y').to_euler(); cam.data.ortho_scale = s
    sc.render.resolution_x = sc.render.resolution_y = v.get("res", 900)
    for key in ("tex", "mat"):
        me.materials.clear(); me.materials.append(mats[key])
        sc.render.filepath = f"{out}_{k}_{key}.png"; bpy.ops.render.render(write_still=True)
print("RENDERED", len(views))
'''

DEFAULT_VIEWS = [{"angle": 0}, {"angle": 180}, {"angle": 90}, {"angle": 270}]


def preview(pack_dir, item, views=None, out=None):
    """Render the fitted male item with its texture and with its material map; writes a sheet
    (<pack>/materials/<Item>_preview.jpg unless out is given). views: [{"angle", "elev", "center" (Unity m), "size"}]."""
    os.environ["VC_PACK"] = pack_dir
    import importlib
    import vc_pack
    importlib.reload(vc_pack)
    views = views or DEFAULT_VIEWS
    tmp = os.path.join(pack_dir, "build", "matprev")
    os.makedirs(tmp, exist_ok=True)
    script = os.path.join(tmp, "render.py")
    open(script, "w").write(_RENDER)
    fitted = os.path.join(vc_pack.OUT, f"{item}_male.json")
    tex = os.path.join(vc_pack.OUT, f"{vc_pack.texture_item(item)}.png")
    r = subprocess.run([_blender(), "-b", "--factory-startup", "--python", script, "--", fitted, tex,
                        map_path(pack_dir, item), os.path.join(tmp, item), json.dumps(views)],
                       capture_output=True, text=True)
    if "RENDERED" not in r.stdout:
        raise RuntimeError(r.stdout[-2000:] + r.stderr[-2000:])
    cols = []
    for k in range(len(views)):
        a = Image.open(os.path.join(tmp, f"{item}_{k}_tex.png")).convert("RGB")
        b = Image.open(os.path.join(tmp, f"{item}_{k}_mat.png")).convert("RGB")
        col = Image.new("RGB", (a.width, a.height * 2))
        col.paste(a, (0, 0))
        col.paste(b, (0, a.height))
        cols.append(col.resize((500, int(1000 * a.height / a.width))))
    W = sum(c.width for c in cols)
    sheet = Image.new("RGB", (W, cols[0].height + 40), (40, 40, 40))
    x = 0
    for c in cols:
        sheet.paste(c, (x, 0))
        x += c.width
    dr = ImageDraw.Draw(sheet)
    try:
        font = ImageFont.truetype("arial.ttf", 16)
    except OSError:
        font = ImageFont.load_default()
    x = 8
    for n in NAMES:
        dr.rectangle([x, cols[0].height + 12, x + 16, cols[0].height + 28], fill=PALETTE[n][0])
        dr.text((x + 20, cols[0].height + 12), n, fill="white", font=font)
        x += 30 + int(dr.textlength(n, font=font))
    out = out or os.path.join(pack_dir, "materials", f"{item}_preview.jpg")
    sheet.save(out, quality=88)
    return out


if __name__ == "__main__":
    if len(sys.argv) >= 4 and sys.argv[1] == "preview":
        print(preview(os.path.abspath(sys.argv[2]), sys.argv[3]))
    else:
        print(__doc__)
