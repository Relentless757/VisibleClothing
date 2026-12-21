"""Which skin does a garment hide? For pack items with "hide_skin": true, mark the vertices of the game's base body
parts (body, hands, feet) that the fitted garment fully encloses. The Visible Clothing DLL (1.4.0+) then drops the
body triangles under the worn garment, so skin can't poke through it when an animation bends a joint. Vanilla outfits
do the same thing the blunt way: Excludes="body" removes the whole body (they also cover the neck, wrists and ankles).

Run inside Blender, after from_fitting_blend (it reads build/out/<Item>_<sex>.json), with VC_PACK set:
  blender -b --factory-startup -P tools/skin_cover.py -- [Item ...] [--preview <folder>]
Writes build/out/<Item>_skin.json: {sex: {part: {"n": vertex count, "hidden": count, "bits": base64}}}, bit i of the
bitmask (byte i >> 3, bit i & 7) = vertex i of the part's mesh. make_mod.py turns it into the item property class
VisibleClothingSkin.

A vertex counts as hidden when every ray in a 60-degree cone around its normal, started 1.5 cm under the skin, hits the
garment within 30 cm: openings (collar, cuffs, a vest hem standing off the body) let rays escape, so the skin near
them stays. A few rays also slip out where nothing is open (the seam between sleeve and torso in the armpit, a gap
between garment shells): a visible patch that reaches no edge of the body mesh (neck, wrist, ankle seams) and where
almost no vertex sees out (most of its rays escaping) is filled in, so it can't poke through when an arm is raised.
Limit: an opening narrower than about 4-8 cm (a slit, lacing, a small cutout or tear, a 2 cm midriff gap in a one-piece
outfit) looks enclosed too and gets filled; the garment's inner faces then show there instead of skin. Items with
deliberate openings like that can set "skin_fill": false in pack.json. Each filled patch is printed with its center.
One more ring of vertices is kept around every kept vertex, and the DLL only drops a triangle whose three vertices are
all hidden, so the cut always stays under cloth.
"""
import base64
import json
import math
import os
import sys

import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vc_pack

PARTS = ("body", "hands", "feet")
CONE = math.radians(60)      # half angle of the ray cone
RINGS = ((0.0, 1), (CONE / 2, 8), (CONE, 12))
DEPTH = 0.015                # rays start this far under the skin: skin poking through the garment at rest counts
REACH = 0.30                 # a ray that hits no garment within this distance escapes: the skin is visible
KEEP_RING = 1                # vertex rings kept around visible skin
SEES_OUT = 0.5               # a vertex sees out when at least this share of its rays escape
OPEN_SHARE = 0.05            # a visible patch off the mesh edges is real skin only if more of it than this sees out


def directions(n):
    n = Vector(n).normalized()
    a = Vector((1, 0, 0)) if abs(n.x) < 0.9 else Vector((0, 1, 0))
    u = n.cross(a).normalized()
    v = n.cross(u)
    out = []
    for ang, k in RINGS:
        for i in range(k):
            phi = 2 * math.pi * i / k
            out.append((n * math.cos(ang) + (u * math.cos(phi) + v * math.sin(phi)) * math.sin(ang)).normalized())
    return out


def hidden_mask(smr, bvh, stats=None, fill=True):
    V, N, T = smr["verts"], smr["normals"], smr["tris"]
    miss = []
    for p, n in zip(V, N):
        o = Vector(p) - Vector(n).normalized() * DEPTH
        dirs = directions(n)
        miss.append(sum(bvh.ray_cast(o, d, REACH)[0] is None for d in dirs) / len(dirs))
    # UV / normal seams split one corner into several vertices: weld them by position, so patches and the ring cross
    # seams and twins always share a flag
    weld, wid = {}, []
    for p in V:
        wid.append(weld.setdefault((round(p[0], 5), round(p[1], 5), round(p[2], 5)), len(weld)))
    W = len(weld)
    wpos = [None] * W
    for i, w in enumerate(wid):
        wpos[w] = V[i]
    wmiss = [0.0] * W
    for i, m in enumerate(miss):
        wmiss[wid[i]] = max(wmiss[wid[i]], m)
    nb = [set() for _ in range(W)]
    uses = {}
    for a, b, c in T:
        a, b, c = wid[a], wid[b], wid[c]
        nb[a].update((b, c)); nb[b].update((a, c)); nb[c].update((a, b))
        for e in ((a, b), (b, c), (c, a)):
            e = (min(e), max(e))
            uses[e] = uses.get(e, 0) + 1
    edge = [False] * W           # on the mesh's open edge: where the part meets the head, hands or feet
    for (a, b), k in uses.items():
        if k == 1:
            edge[a] = edge[b] = True
    whid = [m == 0 for m in wmiss]
    # fill visible patches that are enclosed by the garment (see the module notes)
    seen = [False] * W
    filled = [0, 0]
    for s0 in range(W if fill else 0):
        if whid[s0] or seen[s0]:
            continue
        patch, st = [], [s0]
        seen[s0] = True
        while st:
            x = st.pop()
            patch.append(x)
            for y in nb[x]:
                if not whid[y] and not seen[y]:
                    seen[y] = True
                    st.append(y)
        if any(edge[x] for x in patch) or sum(wmiss[x] >= SEES_OUT for x in patch) > OPEN_SHARE * len(patch):
            continue
        for x in patch:
            whid[x] = True
        filled[0] += 1
        filled[1] += len(patch)
        if len(patch) >= 20:   # where the bigger ones are, for the build log
            c = [sum(wpos[x][k] for x in patch) / len(patch) for k in range(3)]
            filled.append(f"{len(patch)} at ({c[0]:+.2f}, {c[1]:.2f}, {c[2]:+.2f})")
    if stats is not None:
        stats["filled"] = filled
    # keep a ring of skin around every visible vertex
    for _ in range(KEEP_RING):
        whid = [h and all(whid[j] for j in nb[i]) for i, h in enumerate(whid)]
    return [whid[w] for w in wid]


def pack_bits(hid):
    b = bytearray((len(hid) + 7) // 8)
    for i, h in enumerate(hid):
        if h:
            b[i >> 3] |= 1 << (i & 7)
    return base64.b64encode(bytes(b)).decode("ascii")


def garment_bvh(item, sex):
    """The garment as worn: its own parts and those of items merged into its prefab (pack.json "merge_into")."""
    parts = json.load(open(os.path.join(vc_pack.OUT, f"{item}_{sex}.json")))["parts"]
    for other in sorted(vc_pack.items() or {}):
        if item in vc_pack.merge_targets(other):
            parts = parts + json.load(open(os.path.join(vc_pack.OUT, f"{other}_{sex}.json")))["parts"]
            print(f"    {item} {sex}: with {other} (merged into it)")
    V, T = [], []
    for p in parts:
        if p["part"] == "jute":     # see-through strand cards (tools/jute_cards.py) don't hide the skin
            continue
        o = len(V)
        V += [tuple(v) for v in p["verts"]]
        T += [(t[0] + o, t[1] + o, t[2] + o) for t in p["tris"]]
    return BVHTree.FromPolygons(V, T, all_triangles=True)


def preview(folder, item, sex, smrs, masks):
    """Body with hidden vertices red (front, side, back)."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    obs = []
    for pn, hid in masks.items():
        s = smrs[pn]
        me = bpy.data.meshes.new(pn)
        me.from_pydata([(v[0], v[2], v[1]) for v in s["verts"]], [], [(t[0], t[2], t[1]) for t in s["tris"]])
        ca = me.color_attributes.new("c", "FLOAT_COLOR", "POINT")
        for i, h in enumerate(hid):
            ca.data[i].color = (1, 0.05, 0.05, 1) if h else (0.75, 0.75, 0.75, 1)
        ob = bpy.data.objects.new(pn, me)
        sc.collection.objects.link(ob)
        obs.append(ob)
    sc.render.engine = "BLENDER_WORKBENCH"
    sc.display.shading.light = "STUDIO"
    sc.display.shading.color_type = "VERTEX"
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    sc.collection.objects.link(cam)
    sc.camera = cam
    cam.data.type = "ORTHO"
    cam.data.ortho_scale = 2.0
    sc.render.resolution_x, sc.render.resolution_y = 500, 1000
    for ang in (0, 90, 180):
        a = math.radians(ang)
        d = Vector((math.sin(a), -math.cos(a), 0))   # Blender: front = -Y
        cam.location = Vector((0, 0, 0.95)) + d * 5
        cam.rotation_euler = (-d).to_track_quat("-Z", "Y").to_euler()
        sc.render.filepath = os.path.join(folder, f"{item}_skin_{sex}_{ang}.png")
        bpy.ops.render.render(write_still=True)


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    prev = None
    if "--preview" in argv:
        prev = os.path.abspath(argv[argv.index("--preview") + 1])
        os.makedirs(prev, exist_ok=True)
        argv = [a for a in argv if a not in ("--preview", argv[argv.index("--preview") + 1])]
    its = vc_pack.items()
    names = [a for a in argv if not a.startswith("--")] or [k for k, it in its.items() if it.get("hide_skin")]
    for item in names:
        it = its[item]
        skip = {p.strip().lower() for p in (it.get("excludes") or "").split(",") if p.strip()}
        res = {}
        for sex in ("male", "female"):
            body = json.load(open(os.path.join(vc_pack.BASE_WORK, f"body_{sex}.json")))
            smrs = {s["node"]: s for s in body["smrs"]}
            bvh = garment_bvh(item, sex)
            masks = {}
            for pn in PARTS:
                if pn in skip or pn not in smrs:
                    continue
                stats = {}
                hid = hidden_mask(smrs[pn], bvh, stats, fill=it.get("skin_fill", True))
                f = stats["filled"]
                if f[0]:
                    where = "; ".join(f[2:])
                    print(f"    {item} {sex} {pn}: filled {f[0]} enclosed patches ({f[1]} welded vertices)"
                          + (f", the bigger ones (x, y, z): {where}" if where else ""))
                if sum(hid):
                    masks[pn] = hid
                    res.setdefault(sex, {})[pn] = {"n": len(hid), "hidden": sum(hid), "bits": pack_bits(hid)}
            print(f"  {item} {sex}: " + (", ".join(f"{pn} {sum(h)}/{len(h)}" for pn, h in masks.items()) or "nothing hidden"))
            if prev and masks:
                preview(prev, item, sex, smrs, masks)
        path = os.path.join(vc_pack.OUT, f"{item}_skin.json")
        json.dump(res, open(path, "w"), indent=1)
        print(f"SKIN {path}")


main()
