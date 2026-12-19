"""Jute strand cards: the shaggy bulk of a ghillie garment, as hair-style cards over the fitted garment.

A Tripo garment can't be bulky enough (the concept images refuse to widen a suit, and solid clumps of jute look like
foam). The bulk comes from here instead: about a thousand narrow strip cards, each textured with a tuft of jute from
an alpha-cut atlas (tools/jute_texture.py), combed over the garment like hair. They follow the garment exactly: every
card vertex sits a little above a point of the garment (its "anchor") and takes that point's skin weights in the build,
so the jute bends with the suit and never crosses into it.

In Blender, with the fitting file open:
  1. Text Editor > Open > tools/jute_cards.py > Run Script (once per session). A "VC Jute" tab appears in the 3D
     view's sidebar (press N).
  2. Select the fitted garment (e.g. GhillieOutfit in "Clothing Male"). Optional: paint a vertex group named "Jute"
     on it (Weight Paint mode): 1 = full jute, 0 = none (a hood's face opening, a glove's palm).
  3. Set the options and press "Make jute cards". It writes the object <Garment>_Jute next to the garment (same
     collection, replaced on every press). Hand-edit it freely: delete cards (L to pick one, X), move or bend them
     (G, proportional editing), but keep each card's root on the garment.
  4. Save, then build as usual (bash tools/vcpack.sh build <pack> --raw). from_fitting_blend.py finds <Item>_Jute
     and ships it as the garment's "jute" part (an alpha-cut child mesh, see pack_unity.py and BuildClothing.cs).
  Changed the garment's fit afterwards? Press "Make jute cards" again: cards don't follow edits made after them.

Background (scripts, previews):
  blender -b <file.blend> -P tools/jute_cards.py -- <Garment> [--density 450] [--seed 1] [--length 0.14 0.32]
          [--width 0.035 0.06] [--lift 0.015 0.075] [--twist 55] [--overhang 0.06] [--group Jute] [--atlas <png>]
          [--save <out.blend>]

The card's own geometry, kept on the object as attributes for the build:
  UV map "UVMap": u = one of the atlas's 16 columns, v = 1 at the root (tied to the suit) .. 0 at the free end
  point attribute "vc_anchor": the garment point under the vertex (world space), where its skin weights come from
"""
import math
import os
import sys

import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

ATLAS_COLUMNS = 16          # tools/jute_texture.py: columns 3, 7, 11, 15 are burlap strips, the rest loose jute
ATLAS_NAME = "jute_ghillie_us.png"

# The reference skeleton's joints in the fitting file's space (from _work/body_male.json, Unity (x, y, z) ->
# Blender (-x, -z, y); the female body uses the same skeleton). Left = +x.
_J = {"Arm": (0.156, 0.039, 1.490), "ForeArm": (0.352, 0.063, 1.292), "Hand": (0.510, -0.110, 1.157),
      "HandTip": (0.628, -0.244, 1.089), "UpLeg": (0.100, 0.026, 0.959), "Leg": (0.114, 0.026, 0.562),
      "Foot": (0.128, 0.034, 0.095)}
HIPS, NECK, HEAD = (0.0, 0.028, 0.974), (0.0, 0.028, 1.508), (0.0, 0.030, 1.655)


def _seg(a, b, r_in, r_out, comb=True):
    return dict(a=np.array(a, float), b=np.array(b, float), r_in=r_in, r_out=r_out, comb=comb)


def _limbs():
    """Bone segments: the limbs comb their jute toward the hand / foot (so it hangs down once the arm is lowered;
    the fitting pose holds the arms out at ~40 degrees), the trunk and head straight down. All of them also tell
    the outward side of the garment (its normals may be flipped)."""
    S = []
    for sx in (1, -1):
        j = {k: (v[0] * sx, v[1], v[2]) for k, v in _J.items()}
        S += [_seg(j["Arm"], j["ForeArm"], 0.075, 0.12), _seg(j["ForeArm"], j["Hand"], 0.065, 0.11),
              _seg(j["Hand"], j["HandTip"], 0.05, 0.09),
              _seg(j["UpLeg"], j["Leg"], 0.11, 0.17), _seg(j["Leg"], j["Foot"], 0.08, 0.13)]
    S += [_seg(HIPS, NECK, 0, 0, comb=False), _seg(NECK, HEAD, 0, 0, comb=False),
          _seg(HEAD, (HEAD[0], HEAD[1], HEAD[2] + 0.12), 0, 0, comb=False)]
    return S


SEGS = _limbs()
DOWN = np.array((0.0, 0.0, -1.0))


def _nearest_seg(p):
    best = None
    for s in SEGS:
        ab = s["b"] - s["a"]
        t = float(np.clip(np.dot(p - s["a"], ab) / np.dot(ab, ab), 0, 1))
        q = s["a"] + ab * t
        d = float(np.linalg.norm(p - q))
        if best is None or d < best[0]:
            best = (d, s, q)
    return best


def outward(p):
    """Direction from the nearest bone to p: which side of the garment is the outside."""
    d, s, q = _nearest_seg(p)
    v = p - q
    n = np.linalg.norm(v)
    return v / n if n > 1e-6 else np.array((0.0, -1.0, 0.0))


def comb(p):
    """Which way the jute lies at p (before projecting onto the surface): along a limb, else down."""
    best = None
    for s in SEGS:
        if not s["comb"]:
            continue
        ab = s["b"] - s["a"]
        t = float(np.clip(np.dot(p - s["a"], ab) / np.dot(ab, ab), 0, 1))
        d = float(np.linalg.norm(p - (s["a"] + ab * t)))
        if best is None or d < best[0]:
            best = (d, s, ab / np.linalg.norm(ab))
    if best is None:
        return DOWN
    d, s, ax = best
    x = np.clip((d - s["r_in"]) / (s["r_out"] - s["r_in"]), 0, 1)
    w = 1 - x * x * (3 - 2 * x)
    f = w * ax + (1 - w) * DOWN
    return f / np.linalg.norm(f)


def _unit(v):
    n = np.linalg.norm(v)
    return v / n if n > 1e-9 else v


def _tangent(f, n, rng):
    t = f - n * np.dot(f, n)
    if np.linalg.norm(t) < 0.15:            # combing straight into / out of the surface (top of a shoulder)
        r = rng.normal(size=3)
        t = r - n * np.dot(r, n)
    return _unit(t)


def _rotate(v, axis, ang):
    """v rotated by ang around the unit axis (Rodrigues)."""
    return v * math.cos(ang) + np.cross(axis, v) * math.sin(ang) + axis * np.dot(axis, v) * (1 - math.cos(ang))


DEFAULTS = dict(density=450.0, length=(0.14, 0.32), width=(0.035, 0.06), lift=(0.015, 0.075), twist=55.0,
                overhang=0.06, seed=1, group="Jute", burlap=0.06, segments=4, atlas="")


class Garment:
    """The garment's evaluated surface in world space: nearest point, smooth normal, density weight."""

    def __init__(self, ob, group):
        dg = bpy.context.evaluated_depsgraph_get()
        ev = ob.evaluated_get(dg)
        if not ev.is_evaluated:      # unticked collection or disabled in viewports: identity matrix, no modifiers
            raise RuntimeError(f"{ob.name} isn't in the view layer (its collection is unticked, or it is disabled in "
                               f"viewports): tick it in and try again")
        me = ev.to_mesh()
        me.calc_loop_triangles()
        mw = ob.matrix_world
        nm = mw.to_3x3().inverted().transposed()
        self.V = np.array([tuple(mw @ v.co) for v in me.vertices])
        self.N = np.array([tuple((nm @ v.normal).normalized()) for v in me.vertices])
        self.T = np.array([tuple(lt.vertices) for lt in me.loop_triangles], dtype=np.int64)
        self.W = np.ones(len(self.V))
        vg = ob.vertex_groups.get(group) if group else None
        if vg is not None:
            self.W[:] = 0.0
            for v in me.vertices:
                for g in v.groups:
                    if g.group == vg.index:
                        self.W[v.index] = g.weight
        self.has_group = vg is not None
        ev.to_mesh_clear()
        self.bvh = BVHTree.FromPolygons([tuple(v) for v in self.V], self.T.tolist(), all_triangles=True)
        A, B, C = self.V[self.T[:, 0]], self.V[self.T[:, 1]], self.V[self.T[:, 2]]
        self.area = 0.5 * np.linalg.norm(np.cross(B - A, C - A), axis=1)
        # the outside: if most smooth normals point at the bones, the mesh is inside out
        sample = np.linspace(0, len(self.V) - 1, min(400, len(self.V))).astype(int)
        agree = np.mean([np.dot(self.N[i], outward(self.V[i])) for i in sample])
        self.flip = -1.0 if agree < 0 else 1.0
        # the outer wall: a garment with thickness (the ghillie suit, a closed shell) also has an inner wall a few mm
        # under the outer one, its normals toward the body. A strand walked onto it was lifted toward the body and
        # buried in the suit (0.3.x: ~30% of the suit's rows, ~2 cm deep), so strands only ever follow the outer wall:
        # triangles whose smooth normal points away from the nearest bone (as the density group in make_jute.py).
        tn = (self.N[self.T].sum(1)) * self.flip
        tc = self.V[self.T].mean(1)
        self.outer = np.array([np.dot(n, outward(c)) > 0.0 for n, c in zip(tn, tc)])
        if not self.outer.any():
            self.outer[:] = True
        self.T_out = self.T[self.outer]
        self.bvh_out = BVHTree.FromPolygons([tuple(v) for v in self.V], self.T_out.tolist(), all_triangles=True)

    def bary(self, p, ti):
        return self._bary(p, *self.V[self.T[ti]])

    @staticmethod
    def _bary(p, a, b, c):
        v0, v1, v2 = b - a, c - a, p - a
        d00, d01, d11 = v0 @ v0, v0 @ v1, v1 @ v1
        d20, d21 = v2 @ v0, v2 @ v1
        den = d00 * d11 - d01 * d01
        if abs(den) < 1e-14:
            return np.array((1 / 3, 1 / 3, 1 / 3))
        v = (d11 * d20 - d01 * d21) / den
        w = (d00 * d21 - d01 * d20) / den
        return np.clip(np.array((1 - v - w, v, w)), 0, 1)

    def at(self, p):
        """Nearest point of the garment's outer wall to p: (point, outward smooth normal, density weight)."""
        loc, _, ti, _ = self.bvh_out.find_nearest(Vector(p))
        loc = np.array(loc)
        idx = self.T_out[ti]
        a, b, c = self.V[idx]
        bc = self._bary(loc, a, b, c)
        n = _unit((self.N[idx] * bc[:, None]).sum(0)) * self.flip
        return loc, n, float(self.W[idx] @ bc)

    def blocked(self, p, n, dist=0.05):
        """Something of the garment right in front of p (armpit, between the legs): no room for jute there."""
        hit = self.bvh.ray_cast(Vector(p + n * 0.004), Vector(n), dist)
        return hit[0] is not None


def make_cards(ob, opts=None):
    """Card mesh data for garment object ob: (verts, faces, uvs per face corner, anchors per vertex, card count)."""
    o = dict(DEFAULTS, **(opts or {}))
    rng = np.random.default_rng(int(o["seed"]))
    G = Garment(ob, o["group"])
    # roots: area-weighted over the outer wall's triangles, times the density group
    tw = G.area * G.outer * (G.W[G.T].mean(1) if G.has_group else 1.0)
    total = float(tw.sum())
    count = int(round(o["density"] * total))
    if count <= 0:
        return [], [], [], [], 0
    tri = rng.choice(len(G.T), size=count * 2, p=tw / total)   # spare roots for the rejected ones
    r1, r2 = rng.random(len(tri)), rng.random(len(tri))
    s1 = np.sqrt(r1)
    bc = np.stack([1 - s1, s1 * (1 - r2), s1 * r2], 1)
    roots = (G.V[G.T[tri]] * bc[:, :, None]).sum(1)
    cols = np.arange(ATLAS_COLUMNS)
    burlap = cols % 4 == 3
    colp = np.where(burlap, o["burlap"] / burlap.sum(), (1 - o["burlap"]) / (~burlap).sum())
    nseg = int(o["segments"])
    verts, faces, uvs, anchors = [], [], [], []
    made = 0
    for root in roots:
        if made >= count:
            break
        p, n, wgt = G.at(root)
        if G.has_group and rng.random() > wgt:
            continue
        if G.blocked(p, n):
            continue
        L = rng.uniform(*o["length"])
        W = rng.uniform(*o["width"])
        twist = math.radians(rng.uniform(-o["twist"], o["twist"]))
        lift_tip = rng.uniform(*o["lift"])
        d = _rotate(_tangent(comb(p), n, rng), n, rng.normal(0, 0.35))
        step = L / nseg
        lift0 = 0.003
        tilt = W * 0.5 * abs(math.sin(twist))       # keeps the card's near edge off the garment once it twists
        spine = [(p + n * lift0, n, d, p)]          # (position, normal, direction, anchor)
        anchor, free = p, 0.0
        for k in range(1, nseg + 1):
            t = k / nseg
            lift = lift0 + tilt * min(1.0, t / 0.3) + lift_tip * t ** 1.5
            q = anchor + d * step
            loc, nn, _ = G.at(q)
            if free > 0 or np.dot(loc - anchor, d) < 0.35 * step or np.linalg.norm(q - loc) > 0.04:
                # walked off the garment (a cuff, a hem): hang on freely for a little, then stop
                free += step
                if free > o["overhang"] + 1e-6:
                    break
                d = _unit(d * 0.6 + DOWN * 0.4)
                prev = spine[-1][0]
                spine.append((prev + d * step, spine[-1][1], d, anchor))
                continue
            anchor = loc
            d = _unit(0.5 * d + 0.5 * _tangent(comb(loc), nn, rng))
            spine.append((loc + nn * lift, nn, d, loc))
        if len(spine) < 3:
            continue
        # ribbon: width across the comb direction, twisted out of the surface by `twist`
        seglen = [0.0] + [float(np.linalg.norm(spine[i][0] - spine[i - 1][0])) for i in range(1, len(spine))]
        arc = np.cumsum(seglen)
        arc /= arc[-1]
        col = int(rng.choice(ATLAS_COLUMNS, p=colp))
        u0, u1 = (col + 0.02) / ATLAS_COLUMNS, (col + 0.98) / ATLAS_COLUMNS
        if rng.random() < 0.5:
            u0, u1 = u1, u0
        base = len(verts)
        for i, (pos, nn, dd, anc) in enumerate(spine):
            b = _unit(np.cross(dd, nn))
            b = _rotate(b, dd, twist)
            half = 0.5 * W * (1.0 + 0.25 * arc[i])
            verts += [tuple(pos - b * half), tuple(pos + b * half)]
            anchors += [tuple(anc), tuple(anc)]
        for i in range(len(spine) - 1):
            a = base + 2 * i
            faces.append((a, a + 2, a + 3, a + 1))
            v0, v1 = 1 - arc[i], 1 - arc[i + 1]
            uvs.append(((u0, v0), (u0, v1), (u1, v1), (u1, v0)))
        made += 1
    return verts, faces, uvs, anchors, made


def repo_dir():
    cands = [globals().get("__file__") or ""]
    cands += [bpy.path.abspath(t.filepath) for t in bpy.data.texts if t.filepath.endswith("jute_cards.py")]
    for c in cands:
        if c and os.path.exists(c):
            d = os.path.dirname(os.path.dirname(os.path.abspath(c)))
            if os.path.exists(os.path.join(d, "tools", "jute_cards.py")):
                return d
    return None


def default_atlas():
    r = repo_dir()
    return os.path.join(r, "fitting", "textures", ATLAS_NAME) if r else ""


def jute_material(atlas):
    """Preview material: the atlas, cut at alpha 0.5 like the game's material (BuildClothing.cs), both sides."""
    name = "VCJute_" + os.path.splitext(os.path.basename(atlas))[0]
    m = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    try:
        m.use_nodes = True
    except Exception:
        pass
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bs = nt.nodes.new("ShaderNodeBsdfPrincipled")
    tx = nt.nodes.new("ShaderNodeTexImage")
    cut = nt.nodes.new("ShaderNodeMath")
    cut.operation = "GREATER_THAN"
    cut.inputs[1].default_value = 0.5
    img = bpy.data.images.load(atlas, check_existing=True)
    tx.image = img
    nt.links.new(tx.outputs["Color"], bs.inputs["Base Color"])
    nt.links.new(tx.outputs["Alpha"], cut.inputs[0])
    nt.links.new(cut.outputs[0], bs.inputs["Alpha"])
    nt.links.new(bs.outputs["BSDF"], out.inputs["Surface"])
    bs.inputs["Roughness"].default_value = 0.9
    tx.location, cut.location, bs.location, out.location = (-600, 0), (-300, -200), (-100, 0), (250, 0)
    m.use_backface_culling = False
    for attr, val in (("surface_render_method", "DITHERED"), ("blend_method", "CLIP")):
        try:
            setattr(m, attr, val)
            break
        except Exception:
            pass
    return m


def build_object(garment, opts=None):
    """Make (or replace) <Garment>_Jute next to garment. Returns (object, card count)."""
    o = dict(DEFAULTS, **(opts or {}))
    atlas = bpy.path.abspath(o["atlas"]) if o["atlas"] else default_atlas()
    if not atlas or not os.path.exists(atlas):
        raise RuntimeError(f"jute atlas not found ({atlas or 'no path'}): make one with "
                           f"python tools/jute_texture.py fitting/textures/{ATLAS_NAME}")
    verts, faces, uvs, anchors, made = make_cards(garment, o)
    item = garment.name.split(".")[0]
    # a hand-fitted female copy (GhillieOutfit.001 in "Clothing Female") gets GhillieOutfit_Jute.001, so making it
    # doesn't replace the male's cards; the build pairs them by collection
    name = item + "_Jute" + garment.name[len(item):]
    old = bpy.data.objects.get(name)
    colls = list(garment.users_collection)
    if old is not None:
        colls = list(old.users_collection) or colls
        me_old = old.data
        bpy.data.objects.remove(old)
        if me_old is not None and me_old.users == 0:
            bpy.data.meshes.remove(me_old)
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    uvl = me.uv_layers.new(name="UVMap")
    uvl.data.foreach_set("uv", np.array([c for f in uvs for c in f], np.float32).reshape(-1))
    an = me.attributes.new("vc_anchor", "FLOAT_VECTOR", "POINT")
    an.data.foreach_set("vector", np.array(anchors, np.float32).reshape(-1))
    me.update()
    me.materials.append(jute_material(atlas))
    ob = bpy.data.objects.new(name, me)
    for c in colls:
        c.objects.link(ob)
    return ob, made


# ---------------------------------------------------------------- Blender UI: the "VC Jute" sidebar tab

class VCJuteSettings(bpy.types.PropertyGroup):
    density: bpy.props.FloatProperty(name="Cards per m\u00b2", default=DEFAULTS["density"], min=10, max=5000)
    length_min: bpy.props.FloatProperty(name="Length min", default=DEFAULTS["length"][0], min=0.02, max=1, unit="LENGTH")
    length_max: bpy.props.FloatProperty(name="Length max", default=DEFAULTS["length"][1], min=0.02, max=1, unit="LENGTH")
    width_min: bpy.props.FloatProperty(name="Width min", default=DEFAULTS["width"][0], min=0.005, max=0.2, unit="LENGTH")
    width_max: bpy.props.FloatProperty(name="Width max", default=DEFAULTS["width"][1], min=0.005, max=0.2, unit="LENGTH")
    lift_min: bpy.props.FloatProperty(name="Tip lift min", default=DEFAULTS["lift"][0], min=0, max=0.3, unit="LENGTH")
    lift_max: bpy.props.FloatProperty(name="Tip lift max", default=DEFAULTS["lift"][1], min=0, max=0.3, unit="LENGTH")
    twist: bpy.props.FloatProperty(name="Twist (degrees)", default=DEFAULTS["twist"], min=0, max=90)
    overhang: bpy.props.FloatProperty(name="Past hems", default=DEFAULTS["overhang"], min=0, max=0.5, unit="LENGTH")
    burlap: bpy.props.FloatProperty(name="Burlap strips", default=DEFAULTS["burlap"], min=0, max=1, subtype="FACTOR")
    seed: bpy.props.IntProperty(name="Seed", default=DEFAULTS["seed"], min=0)
    group: bpy.props.StringProperty(name="Density group", default=DEFAULTS["group"])
    atlas: bpy.props.StringProperty(name="Atlas", default="", subtype="FILE_PATH")

    def opts(self):
        return dict(density=self.density, length=(self.length_min, max(self.length_min, self.length_max)),
                    width=(self.width_min, max(self.width_min, self.width_max)),
                    lift=(self.lift_min, max(self.lift_min, self.lift_max)), twist=self.twist,
                    overhang=self.overhang, burlap=self.burlap, seed=self.seed, group=self.group,
                    atlas=self.atlas)


class VC_OT_make_jute(bpy.types.Operator):
    bl_idname = "vc.make_jute"
    bl_label = "Make jute cards"
    bl_description = "Scatter jute strand cards over the selected garment (replaces its <Garment>_Jute object)"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        ob = context.active_object
        if ob is None or ob.type != "MESH" or ob.name.split(".")[0].endswith("_Jute"):
            self.report({"ERROR"}, "Select the fitted garment (a mesh), not its _Jute object")
            return {"CANCELLED"}
        if context.mode != "OBJECT":
            bpy.ops.object.mode_set(mode="OBJECT")
        try:
            jo, made = build_object(ob, context.scene.vc_jute.opts())
        except RuntimeError as e:
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        self.report({"INFO"}, f"{jo.name}: {made} cards")
        return {"FINISHED"}


class VC_PT_jute(bpy.types.Panel):
    bl_label = "Jute cards"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "VC Jute"

    def draw(self, context):
        s, col = context.scene.vc_jute, self.layout.column()
        ob = context.active_object
        col.label(text=f"Garment: {ob.name if ob else '(select one)'}")
        for k in ("density", "length_min", "length_max", "width_min", "width_max", "lift_min", "lift_max", "twist",
                  "overhang", "burlap", "seed", "group", "atlas"):
            col.prop(s, k)
        col.operator("vc.make_jute")


CLASSES = (VCJuteSettings, VC_OT_make_jute, VC_PT_jute)


def register():
    for c in CLASSES:
        try:
            bpy.utils.unregister_class(c)
        except Exception:
            pass
        bpy.utils.register_class(c)
    bpy.types.Scene.vc_jute = bpy.props.PointerProperty(type=VCJuteSettings)


def cli(argv):
    """blender -b file.blend -P tools/jute_cards.py -- <Garment> [--key value ...] [--save out.blend]"""
    opts, save, name, i = {}, None, None, 0
    pairs = {"--length": "length", "--width": "width", "--lift": "lift"}
    while i < len(argv):
        a = argv[i]
        if a in pairs:
            opts[pairs[a]] = (float(argv[i + 1]), float(argv[i + 2])); i += 3
        elif a == "--save":
            save = argv[i + 1]; i += 2
        elif a.startswith("--"):
            k, v = a[2:], argv[i + 1]
            opts[k] = v if k in ("group", "atlas") else (int(v) if k in ("seed", "segments") else float(v)); i += 2
        else:
            name = a; i += 1
    ob = bpy.data.objects.get(name or "")
    if ob is None:
        raise SystemExit(f"jute_cards: no object '{name}'")
    jo, made = build_object(ob, opts)
    print(f"JUTE {jo.name}: {made} cards, {len(jo.data.vertices)} verts, {len(jo.data.polygons)} faces")
    if save:
        bpy.ops.wm.save_as_mainfile(filepath=save, copy=True)
        print("SAVED", save)


if __name__ == "__main__":
    if bpy.app.background and "--" in sys.argv:
        cli(sys.argv[sys.argv.index("--") + 1:])
    else:
        register()
