"""Read hand-fitted garments from the fitting file and produce the bundle data.

blender -b --factory-startup -P tools/from_fitting_blend.py -- [Item ...] [--raw]
Base mod: fitting/VisibleClothing_Fitting.blend -> _work/out. A clothing pack (VC_PACK=<pack folder>, see
tools/vc_pack.py): <pack>/fitting.blend -> <pack>/build/out.

For every object in "Clothing Male" (optionally only the named items):
  - takes its evaluated mesh in world space (modifiers + transforms applied), UVs and image texture
  - light clean-up: pushes anything that ended up inside the skin (or under-layer: head envelope, the outfit's
    pants, boots) back out; --raw skips it
  - layering and skin weights: geo_garment.finish() / garment_weights(), the same code as the automatic fit
    (region labels smoothed over the garment, so a sleeve hanging next to the ribs still follows the arm)
  - female: an object of the same name in "Clothing Female" is used as is; otherwise the male fit is moved
    by the female-minus-male body difference
  - cloth (pack item "cloth": {"group", "freedom", "max_distance"}): the faces in the vertex group become a Unity
    Cloth child mesh, each vertex free to move freedom x max_distance (0 = pinned); see cloth_faces()
  - pins: a vertex group named "bone:<Bone>" (e.g. "bone:Hips") moves that much of a vertex's skin weight onto the bone,
    so a hard or belted part rides with it (0 = the automatic weights, 1 = the bone alone)
  - stiff: all vertices of a vertex group named "stiff:<any name>" (a buckle, a gauge) share their mean skin weights, so a hard
    piece doesn't bend with the cloth under it; before the pins
  - swing (pack item "swing": {"parent": "Hips", "max_angle": 40}): a hard piece that hangs from the object's origin and
    swings there; the whole piece is skinned to its own bone, moved in game by the DLL (GearSwingRig)
  - seams (pack.json "seams": [[item, item, ...]]): items cut from one surface get the same skin weights and normals at
    the points they share, so the cuts stay closed when the garment bends; see weld_seams()
  - jute: an object <Item>_Jute next to the garment (tools/jute_cards.py: strand cards over a ghillie garment) becomes
    the item's "jute" part, an alpha-cut child mesh. Each card vertex follows its anchor (the nearest garment vertex on
    the outer wall, facing away from the body): that vertex's skin weights, its clean-up moves and the female offset,
    lit with the outer wall's mean normal there (see jute_part). Turn off its render icon to build without it.
Writes _work/out/<Item>_{male,female}.json + <Item>.png, then run tools/pack_unity.py and the Unity build.
"""
import sys, os, json, shutil, math
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vc_blender as vb
import fit
import numpy as np
import bpy, bmesh
from mathutils import Matrix
import importlib.util

spec = importlib.util.spec_from_file_location("gg", os.path.join(os.path.dirname(os.path.abspath(__file__)), "geo_garment.py"))
gg = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gg)

FIT = vb.vc_pack.FIT_BLEND
OUT = os.environ.get("VC_FIT_OUT", vb.vc_pack.OUT)   # VC_FIT_OUT: write elsewhere (dry run)
FROM_BLEND = Matrix.Rotation(math.pi, 4, "Z")
JUTE_OUTER_REACH = 0.03     # m: a jute anchor takes the nearest garment vertex facing out within this distance
JUTE_NORMAL_RADIUS = 0.025  # m: jute is lit with the mean normal of the garment's outer wall within this distance
# hand fits sit closer than the automatic fit's margins
GAP = {"outfit": 0.004, "shirt": 0.004, "pants": 0.004, "head": 0.005, "hands": 0.0015, "feet": 0.002}


def mirror_one_glove(d):
    """A glove model made for one hand: add the mirror image for the other hand (same UVs, faces flipped)."""
    V = np.asarray(d["V"])
    side = np.sign(np.median(V[:, 0]))
    # already holds both hands (a mirror-exact pair has median x 0, so its sign alone can't tell: RIOT gloves)
    if side == 0 or not ((V[:, 0] * side) > -0.05).all():
        return d
    n = len(V)
    print(f"  one glove only: adding the mirrored {'right' if side < 0 else 'left'} hand")
    out = dict(d, V=np.vstack([V, V * [-1, 1, 1]]),
               tris=list(d["tris"]) + [(a + n, c_ + n, b + n) for a, b, c_ in d["tris"]],
               uvs=list(d["uvs"]) + [[u[0], u[2], u[1]] for u in d["uvs"]])
    J = d.get("jute")
    if J and ((np.asarray(J["A"])[:, 0] * side) > -0.05).all():   # jute made on the one glove: mirror it too
        JV, JA, m = np.asarray(J["V"]), np.asarray(J["A"]), len(J["V"])
        out["jute"] = dict(J, V=np.vstack([JV, JV * [-1, 1, 1]]), A=np.vstack([JA, JA * [-1, 1, 1]]),
                           tris=list(J["tris"]) + [(a + m, c_ + m, b + m) for a, b, c_ in J["tris"]],
                           uvs=list(J["uvs"]) + [[u[0], u[2], u[1]] for u in J["uvs"]])
    return out


def cloth_faces(ob, me, cl):
    """Faces of a cloth piece (pack item "cloth"), per loop triangle of me: 0 = rest of the garment, 1 = simulated,
    2 = left out; plus each vertex's freedom (0..1, the vertex group cl["freedom"]).

    A modeled flap has thickness: a closed thin slab (outer side, inner side, a rim). Unity Cloth moves every
    particle on its own, so the two sides would drift through each other and flicker (the drawstrings did, see
    MODLOG): only the OUTER side is simulated, drawn two-sided by the game's cloth shader. cl["outer"] (optional): a
    vertex group holding exactly the outer side; the faces with all 3 corners in it are simulated, nothing guessed.

    Otherwise the sides are worked out from the shape. Every slab face has its partner on the other side (a ray back
    along its normal hits the slab within 8 mm). Facing away from the item's middle is NOT enough: a hem that turns
    out into a horizontal lip has its underside facing away too (RIOT helmet: 200 triangles simulated twice). So it is
    a two-coloring: faces meeting at a smooth edge pull toward the same side (weight edge length x cos^2 of the
    angle, nothing past 90 degrees), a face and its partner toward opposite sides. Labels follow a maximum spanning
    tree of those pulls (each patch through its strongest link), then any face its neighbors outvote flips; the side
    facing away from the middle overall is the outer one. Faces with no pull at all (the rim) are left out, and of a
    pair still both outside, the less supported face is dropped. A hit on a face that touches this one is a neighbor
    across a sharp crease, not the other side: the ray looks past it. The build stops if more than 1% of the
    triangles are doubled or a hole of more than 16 vertices opens in the sheet (every boundary loop but the longest
    counts as a hole, so a closed ring such as a full collar stops the build too: not supported yet)."""
    from collections import defaultdict, deque
    from mathutils import Vector
    from mathutils.bvhtree import BVHTree
    gi = {g.name: g.index for g in ob.vertex_groups}
    for k in ("group", "freedom", "outer"):
        if cl.get(k) and cl[k] not in gi:
            raise SystemExit(f"{ob.name}: cloth vertex group {cl[k]} not found ({sorted(gi)})")
    if cl.get("sheet") and cl.get("outer"):
        raise SystemExit(f"{ob.name}: cloth \"sheet\" (the piece is one layer already) and \"outer\" exclude each other")
    if not cl.get("freedom"):
        raise SystemExit(f"{ob.name}: cloth needs a \"freedom\" vertex group (0 = fixed .. 1 = loose)")
    if len(me.vertices) != len(ob.data.vertices):
        raise SystemExit(f"{ob.name}: modifiers change the vertex count; apply them so the cloth groups line up")
    n = len(me.vertices)
    ind, fr, outer_v = np.zeros(n, bool), np.zeros(n), np.zeros(n, bool)
    for v in ob.data.vertices:
        for g in v.groups:
            if g.group == gi[cl["group"]] and g.weight > 0:
                ind[v.index] = True
            if g.group == gi[cl["freedom"]]:
                fr[v.index] = g.weight
            if cl.get("outer") and g.group == gi[cl["outer"]] and g.weight > 0:
                outer_v[v.index] = True
    V = np.array([v.co[:] for v in me.vertices])
    T = np.array([tuple(lt.vertices) for lt in me.loop_triangles])
    N = np.array([lt.normal[:] for lt in me.loop_triangles])
    A = np.array([lt.area for lt in me.loop_triangles])
    C = V[T].mean(1)
    full = ind[T].all(1)
    if cl.get("sheet"):     # modeled as one layer (a coat's skirt, a cape): every face of the group is simulated
        used = np.unique(T[full])
        if not full.any() or not (fr[used] <= 0).any():
            raise SystemExit(f"{ob.name}: cloth sheet with {int(full.sum())} triangles and no fixed vertex (freedom 0)")
        print(f"  {ob.name}: cloth {cl['group']} (single sheet): {int(full.sum())} triangles simulated ({len(used)} verts, "
              f"{int((fr[used] <= 0).sum())} pinned)")
        return dict(face_flag=np.where(full, 1, 0).tolist(), cloth_free=fr.tolist())
    bvh = BVHTree.FromPolygons([tuple(v) for v in V], [tuple(t) for t in T])
    partner = np.full(len(T), -1)
    for i in np.where(full)[0]:
        # the face behind; a hit on a face touching this one is a neighbor across a sharp crease: look past it
        o, left = Vector(C[i] - N[i] * 1e-5), 0.008
        for _ in range(4):
            loc, _n, hf, dist = bvh.ray_cast(o, Vector(-N[i]), left)
            if hf is None:
                break
            if set(T[hf]) & set(T[i]):
                o, left = loc - Vector(N[i]) * 1e-5, left - dist
                continue
            if full[hf]:
                partner[i] = hf
            break
    lo, hi = V.min(0), V.max(0)
    mid = np.array([(lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, V[ind, 2].max()])   # item middle, at the flap's top
    outdot = ((C - mid) * N).sum(1)
    idx = np.where(full)[0]
    pos = {int(f): k for k, f in enumerate(idx)}
    edges = defaultdict(list)                       # mesh edge -> slab faces using it
    for f in idx:
        t = T[f]
        for a_, b_ in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0])):
            edges[(min(a_, b_), max(a_, b_))].append(int(f))
    links = []                                      # (weight, face a, face b, +1 same side / -1 opposite)
    for (a_, b_), fs in edges.items():
        if len(fs) == 2:
            w = float(np.linalg.norm(V[a_] - V[b_])) * max(0.0, float(N[fs[0]] @ N[fs[1]])) ** 2
            if w > 0:
                links.append((w, pos[fs[0]], pos[fs[1]], 1))
    for f in idx:
        if partner[f] >= 0:
            links.append((float(np.sqrt(A[f])), pos[int(f)], pos[int(partner[f])], -1))
    m = len(idx)
    nbr = defaultdict(list)
    for w, a_, b_, sg in links:
        nbr[a_].append((b_, w * sg)); nbr[b_].append((a_, w * sg))
    if cl.get("outer"):
        sel_k = outer_v[T[idx]].all(1)
        how = f"vertex group {cl['outer']}"
    else:
        par = list(range(m))
        def root(q):
            while par[q] != q:
                par[q] = par[par[q]]; q = par[q]
            return q
        tree = defaultdict(list)
        for w, a_, b_, sg in sorted(links, key=lambda l: -l[0]):
            ra, rb = root(a_), root(b_)
            if ra != rb:
                par[ra] = rb
                tree[a_].append((b_, sg)); tree[b_].append((a_, sg))
        x = np.zeros(m)
        for s0 in range(m):
            if x[s0] or s0 not in nbr:
                continue
            x[s0] = 1
            dq = deque([s0])
            while dq:
                u = dq.popleft()
                for v_, sg in tree[u]:
                    if not x[v_]:
                        x[v_] = x[u] * sg; dq.append(v_)
        pull = lambda u: sum(w * x[v_] for v_, w in nbr[u])
        for _ in range(100):
            changed = 0
            for u in range(m):
                s_ = np.sign(pull(u))
                if s_ and s_ != x[u]:
                    x[u] = s_; changed += 1
            if not changed:
                break
        # each tree piece (a separate flap) gets its own orientation
        Af, Of = A[idx], outdot[idx]
        piece = np.array([root(k) for k in range(m)])
        for r in np.unique(piece):
            k = piece == r
            if (Af * Of)[k & (x > 0)].sum() < (Af * Of)[k & (x < 0)].sum():
                x[k] = -x[k]
        sel_k = x > 0
        for f in idx:                               # a pair still both outside: drop the less supported face
            p_ = partner[f]
            if p_ >= 0 and sel_k[pos[int(f)]] and sel_k[pos[int(p_)]]:
                a_, b_ = pos[int(f)], pos[int(p_)]
                sel_k[a_ if x[a_] * pull(a_) < x[b_] * pull(b_) else b_] = False
        how = "sides worked out from the shape"
    outer = np.zeros(len(T), bool)
    outer[idx[sel_k]] = True
    if not cl.get("outer"):
        # notches: a crinkled hem has folds past 90 degrees, so a small patch there gets no pull from its neighbors
        # and can land on the wrong side (its outer face left out = a hole, the face behind it kept). A left-out
        # slab face with 2+ edges on kept faces that face its way is taken in, and what lies behind it dropped
        # unless that is itself held by 2+ kept neighbors (a hem folded onto itself: both stay, no new hole).
        ef = defaultdict(list)
        for f in idx:
            t = T[f]
            for a_, b_ in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0])):
                ef[(min(a_, b_), max(a_, b_))].append(int(f))
        behind = defaultdict(set)
        for f in idx:
            if partner[f] >= 0:
                behind[int(f)].add(int(partner[f])); behind[int(partner[f])].add(int(f))
        for _ in range(20):
            changed = 0
            for f in idx:
                if outer[f]:
                    continue
                t = T[f]
                nb = [g for a_, b_ in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0]))
                      for g in ef[(min(a_, b_), max(a_, b_))] if g != f and outer[g]]
                if len(nb) >= 2 and np.mean([N[f] @ N[g] for g in nb]) > 0:
                    outer[f] = True; changed += 1
                    for g in behind[int(f)]:
                        tg = T[g]
                        held = sum(1 for a_, b_ in ((tg[0], tg[1]), (tg[1], tg[2]), (tg[2], tg[0]))
                                   for h in ef[(min(a_, b_), max(a_, b_))] if h != g and h != f and outer[h])
                        if held < 2:
                            outer[g] = False
            if not changed:
                break
    # stray specks: keep the big pieces only, joined across shared EDGES (a sliver hanging on one vertex would
    # swing like a loose ball joint in Unity Cloth)
    fpar = {int(f): int(f) for f in np.where(outer)[0]}
    def froot(a_):
        while fpar[a_] != a_:
            fpar[a_] = fpar[fpar[a_]]; a_ = fpar[a_]
        return a_
    eface = {}
    for f in list(fpar):
        t = T[f]
        for a_, b_ in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0])):
            e = (min(a_, b_), max(a_, b_))
            if e in eface:
                ra, rb = froot(f), froot(eface[e])
                if ra != rb:
                    fpar[ra] = rb
            else:
                eface[e] = f
    size = defaultdict(int)
    for f in fpar:
        size[froot(f)] += 1
    big = max(size.values()) if size else 0
    specks = sorted(size[r] for r in size if size[r] < 0.05 * big)
    for f in list(fpar):
        if size[froot(f)] < 0.05 * big:
            outer[f] = False
    # checks: doubled triangles and holes in the sheet
    dbl = int(sum(1 for f in np.where(outer)[0] if partner[f] >= 0 and outer[partner[f]]))
    be = defaultdict(int)
    for t in T[outer]:
        for a_, b_ in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0])):
            be[(min(a_, b_), max(a_, b_))] += 1
    bn = defaultdict(list)
    for (a_, b_), c_ in be.items():
        if c_ == 1:
            bn[a_].append(b_); bn[b_].append(a_)
    seen, loops = set(), []
    for s0 in bn:
        if s0 in seen:
            continue
        st, k = [s0], 0
        seen.add(s0)
        while st:
            u = st.pop(); k += 1
            for w_ in bn[u]:
                if w_ not in seen:
                    seen.add(w_); st.append(w_)
        loops.append(k)
    loops.sort(reverse=True)
    holes = loops[1:]
    flag = np.where(full, 2, 0)
    flag[outer] = 1
    used = np.unique(T[outer])
    print(f"  {ob.name}: cloth {cl['group']} ({how}): {int(outer.sum())} outer-side triangles simulated ({len(used)} "
          f"verts, {int((fr[used] <= 0).sum())} pinned), {int((flag == 2).sum())} inner-side / rim triangles left out; "
          f"{dbl} doubled, {len(holes)} small holes {holes[:8]}, {len(specks)} specks dropped {specks[:8]}")
    if not outer.any() or dbl > 0.01 * outer.sum() or (holes and holes[0] > 16):
        raise SystemExit(f"{ob.name}: the cloth piece's outer side isn't clean ({dbl} triangles doubled, holes {holes[:8]}). "
                         f"Mark it by hand: a vertex group with the outer side only, as \"outer\" in the item's \"cloth\"")
    return dict(face_flag=flag.tolist(), cloth_free=fr.tolist())


def include_all_collections():
    """Put every collection and object into the view layer the file opens on, in memory only (the fitting file is
    never saved). Blender doesn't evaluate an object outside that view layer: an unticked collection, or a collection
    or object disabled in viewports (the monitor icon). Such an object reads with an identity world matrix and without
    its modifiers. RIOT 0.1.2: the pack's fitting.blend has a "Male" and a "Female" view layer, and opens on "Male",
    where "Clothing Female" is unticked. That never mattered while every garment's transform was the identity. Then
    the user gave the female helmet an origin and a scale, and the build read it at the world origin (at the feet in
    game)."""
    off = []

    def walk(lc):
        if lc.exclude:
            off.append(lc.collection.name)
            lc.exclude = False
        for c in lc.children:
            walk(c)
    for lc in bpy.context.view_layer.layer_collection.children:
        walk(lc)
    for c in bpy.data.collections:
        if c.hide_viewport:
            off.append(c.name + " (disabled in viewports)")
            c.hide_viewport = False
    for ob in bpy.data.objects:
        if ob.hide_viewport:
            off.append(ob.name + " (disabled in viewports)")
            ob.hide_viewport = False
    bpy.context.view_layer.update()
    if off:
        print(f"  left out of the view layer in the file, put in for the build: {', '.join(off)}")


def evaluated(ob, dg):
    """The object as the view layer evaluates it. Stops the build when it isn't evaluated (its collection isn't in
    the scene at all): its world matrix and modifiers would be wrong."""
    ev = ob.evaluated_get(dg)
    if not ev.is_evaluated:
        raise SystemExit(f"{ob.name}: not in the scene's view layer (is its collection linked to the scene?), "
                         f"so its position can't be read")
    return ev


def grab(collection, only):
    """Pull mesh data out of the fitting file before it is closed."""
    got = {}
    c = bpy.data.collections.get(collection)
    if not c:
        return got
    dg = bpy.context.evaluated_depsgraph_get()
    jutes = {}
    for ob in c.all_objects:
        if ob.type != "MESH":
            continue
        name = ob.name.split(".")[0]
        if name.endswith("_Jute"):
            if (not only or name[:-5] in only) and not ob.hide_render:
                jutes[name[:-5]] = grab_jute(ob, dg)
            continue
        if only and name not in only:
            continue
        if name in got and (ob.hide_get() or not got[name]["visible"]):
            # two objects for one item (an old fit kept next to a new one): the visible one wins
            print(f"  {name}: several objects, using {got[name]['obj'] if ob.hide_get() else ob.name} (visible)")
            if ob.hide_get():
                continue
        ev = evaluated(ob, dg)
        me = ev.to_mesh()
        me.transform(FROM_BLEND @ ob.matrix_world)
        me.calc_loop_triangles()
        V = np.array([v.co[:] for v in me.vertices])
        uvl = me.uv_layers.active.data if me.uv_layers.active else None
        tris, uvs = [], []
        for lt in me.loop_triangles:
            tris.append(tuple(lt.vertices))
            uvs.append([tuple(uvl[li].uv) for li in lt.loops] if uvl else [(0, 0)] * 3)
        img = None
        for m in ob.material_slots:
            if m.material and m.material.use_nodes:
                for n in m.material.node_tree.nodes:
                    if n.type == "TEX_IMAGE" and n.image:
                        img = bpy.path.abspath(n.image.filepath, library=n.image.library)
                        break
            if img:
                break
        got[name] = dict(V=V, tris=tris, uvs=uvs, img=img, visible=not ob.hide_get(), obj=ob.name,
                         origin=np.array((FROM_BLEND @ ob.matrix_world).translation))
        pins = {vg.index: vg.name[5:] for vg in ob.vertex_groups if vg.name.startswith("bone:")}
        if pins:
            if len(V) != len(ob.data.vertices):
                raise SystemExit(f"{ob.name}: modifiers change the vertex count; apply them so the bone: groups line up")
            pw = {b: np.zeros(len(V)) for b in pins.values()}
            for v in ob.data.vertices:
                for gr in v.groups:
                    if gr.group in pins:
                        pw[pins[gr.group]][v.index] = gr.weight
            got[name]["pins"] = pw
        groups = {vg.index: vg.name for vg in ob.vertex_groups if vg.name.startswith(("stiff:", "on:")) or vg.name in ("Swing", "Panel Left", "Panel Right")}
        if groups:
            if len(V) != len(ob.data.vertices):
                raise SystemExit(f"{ob.name}: modifiers change the vertex count; apply them so the vertex groups line up")
            gw = {n: np.zeros(len(V)) for n in groups.values()}
            for v in ob.data.vertices:
                for gr in v.groups:
                    if gr.group in groups:
                        gw[groups[gr.group]][v.index] = gr.weight
            got[name]["stiff"] = [np.flatnonzero(x > .5) for n, x in sorted(gw.items()) if n.startswith("stiff:")]
            got[name]["swing_share"] = gw.get("Swing")
            got[name]["on"] = {n[3:]: x for n, x in gw.items() if n.startswith("on:") and x.max() > .5}
            got[name]["panels"] = {n[6:]: x for n, x in gw.items() if n.startswith("Panel ") and x.max() > 0}
        cl = (fit.CFG.get(name) or {}).get("cloth")
        if cl:
            got[name].update(cloth_faces(ob, me, cl))
        ev.to_mesh_clear()
    for item, J in jutes.items():
        if item in got:
            got[item]["jute"] = J
            print(f"  {item}: jute {len(J['V'])} verts, {len(J['tris'])} tris")
        else:
            print(f"  {item}_Jute: no garment {item} in {collection}, skipped")
    return got


def grab_jute(ob, dg):
    """An <Item>_Jute object (tools/jute_cards.py): cards in world space with their anchors (attribute vc_anchor, the
    garment point under each vertex, world space) and the atlas texture."""
    ev = evaluated(ob, dg)
    me = ev.to_mesh()
    an = me.attributes.get("vc_anchor")
    if an is None or an.domain != "POINT":
        raise SystemExit(f"{ob.name}: no vc_anchor attribute - make it with tools/jute_cards.py")
    A = np.zeros(len(me.vertices) * 3, np.float32)
    an.data.foreach_get("vector", A)
    A = np.asarray(A, float).reshape(-1, 3)
    M = FROM_BLEND @ ob.matrix_world
    me.transform(M)
    me.calc_loop_triangles()
    R = np.array(FROM_BLEND.to_3x3())
    A = A @ R.T                                     # anchors are world positions: only FROM_BLEND applies
    V = np.array([v.co[:] for v in me.vertices])
    uvl = me.uv_layers.active.data if me.uv_layers.active else None
    if uvl is None:
        raise SystemExit(f"{ob.name}: no UV map")
    tris, uvs = [], []
    for lt in me.loop_triangles:
        tris.append(tuple(lt.vertices))
        uvs.append([tuple(uvl[li].uv) for li in lt.loops])
    img = None
    for m in ob.material_slots:
        if m.material and m.material.node_tree:
            for n in m.material.node_tree.nodes:
                if n.type == "TEX_IMAGE" and n.image:
                    img = bpy.path.abspath(n.image.filepath, library=n.image.library)
                    break
        if img:
            break
    ev.to_mesh_clear()
    if not img or not os.path.exists(img):
        raise SystemExit(f"{ob.name}: its material has no atlas image on disk ({img})")
    return dict(V=V, A=A, tris=tris, uvs=uvs, img=img, obj=ob.name)


def jute_part(item, J, g, pre, w, surf, reg):
    """The jute cards as an exported part: every vertex takes its anchor's garment vertex (nearest outer-wall vertex,
    in the garment as read) for skin weights, follows that vertex's clean-up move, and is lit with the garment's
    outer-wall normal there, averaged over JUTE_NORMAL_RADIUS (a fuzzy layer, not flat strips). Also returns the
    anchor vertex per card vertex (female derivation).

    surf / reg: the body surface the garment was fitted to and each garment vertex's body region; the body's smooth
    normal at the nearest point of the vertex's own region (a sleeve is judged by the arm, not the torso next to it)
    tells which way is out. A garment like the ghillie suit is a closed shell with thickness: its inner wall (normals
    toward the body) lies only ~6 mm under the outer one, so the plain nearest vertex was often on the inner wall and
    ~40% of the jute was lit from inside, flipping from row to row along a strand (black under screen-space AO such as
    Torch's GTAO). Only vertices whose normal faces away from the body can be anchors; where none is within
    JUTE_OUTER_REACH, the nearest vertex's normal is turned to face away from the body. The average smooths out a
    lumpy outer wall (the hood's), whose single-vertex normals still tilted rows against each other."""
    from mathutils.kdtree import KDTree

    def body_normal(i):
        r = surf.nearest(pre[i], {reg[i]}) if reg is not None else None
        return (r if r is not None else surf.nearest(pre[i]))[1]

    Ng = np.array([v.normal[:] for v in g.data.vertices])
    BN = np.array([body_normal(i) for i in range(len(pre))])
    out = np.einsum("ij,ij->i", Ng, BN) > 0.0
    kd_all = KDTree(len(pre))
    for i, v in enumerate(pre):
        kd_all.insert(v, i)
    kd_all.balance()
    oi = np.where(out)[0]
    kd_out = KDTree(max(len(oi), 1))
    for i in oi:
        kd_out.insert(pre[i], int(i))
    kd_out.balance()
    A = np.asarray(J["A"], float)
    ai, flip, fell = np.zeros(len(A), int), np.ones(len(A)), np.zeros(len(A), bool)
    for k, a in enumerate(A):
        hit = kd_out.find(a) if len(oi) else (None, None, None)
        if hit[1] is not None and hit[2] <= JUTE_OUTER_REACH:
            ai[k] = hit[1]
        else:   # no outer-wall vertex near (an open, single-layer edge): face the nearest one away from the body
            i = kd_all.find(a)[1]
            ai[k], fell[k] = i, True
            flip[k] = 1.0 if Ng[i] @ BN[i] >= 0 else -1.0
    G = vb.verts_np(g)
    D = (G - pre)[ai]
    V, A = np.asarray(J["V"], float) + D, A + D
    smooth = {}
    for i in set(ai[~fell].tolist()):   # mean outer-wall normal around each anchor vertex
        near = [j for _, j, _ in kd_out.find_range(pre[i], JUTE_NORMAL_RADIUS)]
        m = Ng[near].sum(0) if near else Ng[i]
        smooth[i] = m if np.linalg.norm(m) > 1e-6 else Ng[i]
    N = np.array([smooth[i] if not f else Ng[i] * s for i, f, s in zip(ai, fell, flip)])
    N /= np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-9)
    print(f"  {item}: {len(oi)}/{len(pre)} garment verts face out; jute card verts on them "
          f"{100 * np.mean(~fell):.1f}%, {int(fell.sum())} without one near ({int((flip < 0).sum())} turned outward)")
    uv = np.zeros((len(V), 2))
    for t, us in zip(J["tris"], J["uvs"]):
        for vi, u in zip(t, us):
            uv[vi] = u
    used = sorted(set(i for t in J["tris"] for i in t))
    remap = {o: k for k, o in enumerate(used)}
    sw = lambda P: [[float(P[i][0]), float(P[i][2]), float(P[i][1])] for i in used]   # Blender -> Unity axes
    part = dict(part="jute", texture=f"{item}_jute.png", verts=sw(V), normals=sw(N),
                uv=[[float(uv[i][0]), float(uv[i][1])] for i in used], weights=[w[ai[i]] for i in used],
                tris=[[remap[t[0]], remap[t[2]], remap[t[1]]] for t in J["tris"]], anchor=sw(A))
    return part, ai


def build(name, d):
    me = bpy.data.meshes.new(name)
    me.from_pydata([tuple(v) for v in d["V"]], [], d["tris"])
    uvl = me.uv_layers.new(name="UV")
    flat = [uv for tri in d["uvs"] for uv in tri]
    uvl.data.foreach_set("uv", np.array(flat).reshape(-1))
    me.update()
    if "face_flag" in d:   # cloth piece (cloth_faces): ride along as mesh attributes through the weld below
        me.attributes.new("vc_cloth", "INT", "FACE").data.foreach_set("value", np.asarray(d["face_flag"], np.int32))
        me.attributes.new("vc_free", "FLOAT", "POINT").data.foreach_set("value", np.asarray(d["cloth_free"], np.float32))
    # a raw import (e.g. a Tripo FBX) splits verts along UV seams: weld them (UVs live on the loops and stay), or
    # weight smoothing stops at every seam and the seams crack when the garment moves
    bm = bmesh.new(); bm.from_mesh(me)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-5)
    bm.to_mesh(me); bm.free()
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def regions(g, surf, nb, iters=6):
    """Nearest-body-region label per vertex, then majority-smoothed over the garment's own edges."""
    G = vb.verts_np(g)
    lab = []
    for v in G:
        r = surf.nearest(v)
        pi, fi, _ = r[2]
        lab.append(surf.data[pi]["freg"][fi])
    lab = np.array(lab, dtype=object)
    for _ in range(iters):
        new = lab.copy()
        for i, x in enumerate(nb):
            if x:
                vals = [lab[i]] + list(lab[x])   # a tie keeps the vertex's own label (not string-hash order: see geo_garment)
                new[i] = max(vals, key=vals.count)
        lab = new
    return lab


def pin_weights(w, pins, widx, B, item):
    """Move each vertex's share in the "bone:<Bone>" vertex groups onto that bone (weights: [[bone, share], ...])."""
    full = {}
    for b, pw in pins.items():
        if b not in B:
            raise SystemExit(f"{item}: vertex group bone:{b}: no such bone")
        for i, x in zip(widx, pw):
            if x > 0:
                full.setdefault(i, {})[b] = max(float(x), full.get(i, {}).get(b, 0.0))
    for i, p in full.items():
        t = min(sum(p.values()), 1.0)
        acc = {b: x * (1.0 - t) for b, x in w[i]}
        s = sum(p.values())
        for b, x in p.items():
            acc[b] = acc.get(b, 0.0) + x / s * t
        top = sorted(acc.items(), key=lambda q: -q[1])[:4]
        tot = sum(x for _, x in top) or 1.0
        w[i] = [[b, x / tot] for b, x in top if x > 1e-4]
    print(f"  {item}: {len(full)} vertices pinned to {', '.join(sorted(pins))}")
    return w


def stiffen(w, pieces, widx, item):
    """Each piece's vertices take the mean of their weights (its four strongest bones)."""
    for ix in pieces:
        vs = sorted({widx[i] for i in ix})
        acc = {}
        for i in vs:
            for b, x in w[i]:
                acc[b] = acc.get(b, 0.0) + x / len(vs)
        top = sorted(acc.items(), key=lambda q: (-q[1], q[0]))[:4]
        tot = sum(x for _, x in top) or 1.0
        for i in vs:
            w[i] = [[b, x / tot] for b, x in top if x > 1e-4]
    print(f"  {item}: {len(pieces)} stiff pieces")
    return w


def swing_bone(item, c, d, part):
    """The bone a hanging piece swings on (pack item "swing"): at the object's origin, +Y toward the piece's middle, +Z out
    of the body, "<name>_tip" as far away as the middle. The largest angle is in the name: VCS<degrees>_<item>."""
    sw = c["swing"]
    P = np.array(part["verts"], float)
    piv = np.array([d["origin"][0], d["origin"][2], d["origin"][1]], float)     # Blender -> Unity axes, as export()
    mid = P.mean(0)
    if d.get("swing_share") is not None and sw.get("parent", "").startswith("Panel "):      # a belt's loose end: only what hangs below the belt
        from scipy_free import nearest
        s = np.asarray(d["swing_share"], float)[nearest(np.array(d["V"], float)[:, [0, 2, 1]], P)]
        mid = (P * s[:, None]).sum(0) / s.sum()
    up = mid - piv
    ln = float(np.linalg.norm(up))
    if ln < 0.01:
        raise SystemExit(f"{item}: swing: the object's origin sits in the middle of the piece; put it where the piece hangs from")
    up /= ln
    out = np.array([piv[0], 0.0, piv[2]])
    if sw.get("parent", "").startswith("Panel "):      # it lies on the coat: out = square to its own face, or its weight slides it sideways into the coat
        A = P[np.array(part["tris"], int).reshape(-1, 3)]
        n = np.cross(A[:, 1] - A[:, 0], A[:, 2] - A[:, 0])
        face = np.linalg.eigh(np.einsum("ki,kj,k->ij", n, n, 1 / (np.linalg.norm(n, axis=1) + 1e-12)))[1][:, -1]
        out = face * np.sign(face @ out)
    out -= up * (out @ up)
    if np.linalg.norm(out) < 1e-3:
        raise SystemExit(f"{item}: swing: can't tell which way is out of the body at {piv.round(3)}")
    out /= np.linalg.norm(out)
    name = f"VCS{int(round(float(sw.get('max_angle', 40)))):02d}_{item}"
    if d.get("swing_share") is None:
        part["weights"] = [[[name, 1.0]] for _ in part["weights"]]
    else:        # held at its ends (a hose): vertex group "Swing" = the share on the swinging bone, the rest as pinned
        from scipy_free import nearest
        share = d["swing_share"][nearest(np.array(d["V"], float)[:, [0, 2, 1]], P)]
        out_w = []
        for ws, s in zip(part["weights"], share):
            top = sorted(ws, key=lambda q: -q[1])[:3]
            tot = sum(x for _, x in top) or 1.0
            out_w.append([[b, x / tot * (1 - float(s))] for b, x in top if s < .999] + ([[name, float(s)]] if s > 1e-3 else []))
        part["weights"] = out_w
    part["swing"] = dict(name=name, parent=sw.get("parent", "Hips"), pos=piv.tolist(), up=up.tolist(), fwd=out.tolist(), len=ln)
    print(f"  {item}: swings on {part['swing']['parent']} at {piv.round(3).tolist()}, {ln * 1000:.0f} mm to its middle")


def panel_bones(item, sex, c, d, part):
    """The front of a coat below the belt, lifted by the thighs. Vertex groups "Panel Left" / "Panel Right" = each point's share. Each gets a bone in
    front of the thigh, where its share begins at the belt, +Y down to the hem, +Z ahead, "<name>_tip" at the hem. In game the DLL turns it up as far as the raised
    thigh needs (GearSwingRig.Lift). Two numbers for it are in the name, VCP<thigh, mm><L|R><wide, mm>_<item>: the thigh's thickness, i.e. the hinge's distance
    from the thigh's middle line at rest less the pack item's "panel_gap" (m, how far the coat hangs in front of the trousers); and "panel_wide" (m, default
    0.025): how much further out to the side the front sits when it lies on the leg (more for bulky leg pockets)."""
    if not c.get("panel_gap"):
        raise SystemExit(f'{item} has vertex groups "Panel ...": give it a "panel_gap" in pack.json (m, how far the coat hangs in front of the trousers, about 0.012)')
    from scipy_free import nearest
    at = {n["name"]: np.array(n["world"], float)[:3, 3] for n in json.load(open(os.path.join(vb.vc_pack.BASE_WORK, f"body_{sex}.json")))["nodes"]}
    S = np.array(d["V"], float)[:, [0, 2, 1]]                    # Blender -> Unity axes, as export()
    near = nearest(S, np.array(part["verts"], float))
    W, part["panels"] = [dict(map(tuple, w)) for w in part["weights"]], []
    for side, share in sorted(d["panels"].items()):
        on = (np.abs(S[:, 0] - (at[side + "UpLeg"][0] + at[side + "Leg"][0]) / 2) < 0.03) & (S[:, 2] > 0) & (share > 0.02)      # right in front of the thigh
        if not on.any():
            raise SystemExit(f"{item}: no point of Panel {side} in front of the thigh")
        hinge = S[on & (S[:, 1] > S[on][:, 1].max() - 0.008)].mean(0)
        hem = S[on & (S[:, 1] < S[on][:, 1].min() + 0.01)].mean(0)
        up = hem - hinge
        ln = float(np.linalg.norm(up)); up /= ln
        ahead = np.array([0, 0, 1.0]); ahead -= up * (up @ ahead); ahead /= np.linalg.norm(ahead)
        leg = at[side + "Leg"] - at[side + "UpLeg"]; leg /= np.linalg.norm(leg)
        n = np.array([0, 0, 1.0]); n -= leg * (leg @ n); n /= np.linalg.norm(n)
        r = float((hinge - at[side + "UpLeg"]) @ n) - float(c["panel_gap"])
        if not 0.05 < r < 0.25:
            raise SystemExit(f"{item}: panel {side}: a thigh {r * 1000:.0f} mm thick? The panel's share must begin in front of the thigh, at the belt")
        wide = float(c.get("panel_wide", .025))
        if not 0 <= wide < .0995:
            raise SystemExit(f'{item}: "panel_wide" {wide} m? 0 to 0.099')
        name = f"VCP{round(r * 1000):03d}{side[0]}{round(wide * 1000):02d}_{item}"
        for w, s in zip(W, share[near]):
            if s > 1e-3:
                for b in w:
                    w[b] *= 1 - float(s) if not b.startswith("VCP") else 1
                w[name] = float(s)
        part["panels"].append(dict(name=name, parent="Hips", side=side, pos=hinge.tolist(), up=up.tolist(), fwd=ahead.tolist(), len=ln, radius=round(r * 1000) / 1000, wide=wide))
        print(f"  {item} {sex}: panel {side} hinged at {hinge.round(3).tolist()}, {ln * 1000:.0f} mm long, thigh {r * 1000:.0f} mm")
    out = []
    for w in W:
        top = sorted(w.items(), key=lambda q: (-q[1], q[0]))[:4]
        tot = sum(x for _, x in top) or 1.0
        out.append([[b, x / tot] for b, x in top if x / tot > 1e-4])
    part["weights"] = out


def mark_on(d, part):
    """Vertex group "on:<Item>": points that lie on that item's cloth (pockets on the loose part of a coat). Remembered for lie_on()."""
    from scipy_free import nearest
    near = nearest(np.array(d["V"], float)[:, [0, 2, 1]], np.array(part["verts"], float))
    part["on"] = {}
    for it, share in d["on"].items():
        pts = share[near] > .5
        whole = [np.flatnonzero(np.isin(near, ix)) for ix in d.get("stiff") or []]
        part["on"][it] = dict(points=np.flatnonzero(pts).tolist(), whole=[w.tolist() for w in whole if len(w) and pts[w].all()])


def lie_on(done):
    """Points of a group "on:<Item>" move as that item's cloth right under them: its skin weights there. Without this a pocket stays with the hips while the
    coat it is sewn to follows the leg. A stiff piece (a clasp) takes one set for all its points. Runs after every item is written; again when only the item
    underneath was made anew (build/lying.json remembers who lies on what)."""
    from mathutils.bvhtree import BVHTree
    memo = os.path.join(os.path.dirname(OUT), "lying.json")
    who = json.load(open(memo)) if os.path.exists(memo) else {}
    for item in done:
        parts = json.load(open(os.path.join(OUT, f"{item}_male.json")))["parts"]
        who[item] = sorted({t for p in parts for t in p.get("on") or {}})
    who = {k: v for k, v in who.items() if v and k in fit.CFG}
    json.dump(who, open(memo, "w"))
    for item, under in who.items():
        if item not in done and not set(under) & set(done):
            continue
        for sex in ("male", "female"):
            path = os.path.join(OUT, f"{item}_{sex}.json")
            rec = json.load(open(path))
            for p in rec["parts"]:
                for t, q in (p.get("on") or {}).items():
                    b = json.load(open(os.path.join(OUT, f"{t}_{sex}.json")))["parts"][0]
                    V, T = np.array(b["verts"], float), b["tris"]
                    tree, far = BVHTree.FromPolygons(V.tolist(), T), 0.0
                    W = {}
                    for i in q["points"]:
                        co, _, f, d = tree.find_nearest(p["verts"][i])
                        far = max(far, d)
                        A = np.stack([V[T[f][1]] - V[T[f][0]], V[T[f][2]] - V[T[f][0]]], 1)
                        u = np.linalg.lstsq(A, np.array(co) - V[T[f][0]], rcond=None)[0]
                        W[i] = {}
                        for k, x in zip(T[f], (1 - u.sum(), *u)):
                            for bone, y in b["weights"][k]:
                                W[i][bone] = W[i].get(bone, 0) + max(x, 0) * y
                    for g in q["whole"]:
                        acc = {}
                        for i in g:
                            for bone, y in W[i].items():
                                acc[bone] = acc.get(bone, 0) + y / len(g)
                        W.update({i: acc for i in g})
                    for i, w in W.items():
                        top = sorted(w.items(), key=lambda z: (-z[1], z[0]))[:4]
                        tot = sum(y for _, y in top)
                        p["weights"][i] = [[bone, y / tot] for bone, y in top if y / tot > 1e-4]
                    print(f"  {item} {sex}: {len(W)} points lie on {t}, at most {far * 1000:.0f} mm away")
            json.dump(rec, open(path, "w"))


def weld_seams(groups):
    """Items cut from one surface: at the points they share, every piece gets the same skin weights and normal (the mean of
    all pieces there), or the cut would open when the body bends."""
    for grp in groups:
        for sex in ("male", "female"):
            paths = {it: os.path.join(OUT, f"{it}_{sex}.json") for it in grp}
            data = {it: json.load(open(p)) for it, p in paths.items()}
            at = {}
            for it, d in data.items():
                for pi, p in enumerate(d["parts"]):
                    if p["part"] == "garment":
                        for vi, v in enumerate(p["verts"]):
                            at.setdefault(tuple(int(round(x * 2e4)) for x in v), []).append((it, pi, vi))
            n, worst = 0, 0.0
            for hits in at.values():
                if len({h[0] for h in hits}) < 2:
                    continue
                n += 1
                per = {}                      # one vote per item, not per UV copy
                for it, pi, vi in hits:
                    per[it] = (data[it]["parts"][pi]["weights"][vi], data[it]["parts"][pi]["normals"][vi])
                acc, nr = {}, np.zeros(3)
                for ws, nn in per.values():
                    nr += nn
                    for b, x in ws:
                        acc[b] = acc.get(b, 0.0) + x / len(per)
                worst = max([worst] + [0.5 * sum(abs(dict(ws).get(b, 0.0) - acc.get(b, 0.0)) for b in acc) for ws, _ in per.values()])
                top = sorted(acc.items(), key=lambda q: (-q[1], q[0]))[:4]
                tot = sum(x for _, x in top)
                ws = [[b, x / tot] for b, x in top if x > 1e-4]
                nr = (nr / max(np.linalg.norm(nr), 1e-9)).tolist()
                for it, pi, vi in hits:
                    data[it]["parts"][pi]["weights"][vi] = ws
                    data[it]["parts"][pi]["normals"][vi] = nr
            if not n:
                raise SystemExit(f"seams {grp} {sex}: the pieces share no points")
            for it, p in paths.items():
                json.dump(data[it], open(p, "w"))
            print(f"  seams {sex}: {n} shared points between {len(grp)} pieces, weights moved by at most {worst:.2f}")


def process(item, male, female, raw):
    c = dict(fit.CFG[item])
    kind = c["kind"]
    k = dict(gg.KIND[kind], **c.get("kind_over", {}))
    k["gap"] = c.get("gap", GAP[kind])
    if kind == "hands":
        male = mirror_one_glove(male)
        female = mirror_one_glove(female) if female else None
    tex = f"{vb.vc_pack.texture_item(item)}.png"
    if male["img"] and os.path.exists(male["img"]) and tex == f"{item}.png":
        shutil.copy2(male["img"], os.path.join(OUT, tex))
    jtex = os.path.join(OUT, f"{item}_jute.png")
    if male.get("jute"):
        shutil.copy2(male["jute"]["img"], jtex)
    elif os.path.exists(jtex):
        os.remove(jtex)      # jute removed from the fitting file: no stale atlas for pack_unity
    todo = [("male", male), ("female", female)]
    while todo:
        sex, d = todo.pop(0)
        if d is None:
            d = female
        vb.clear()
        parts, B, _ = vb.load_body(sex, head="ref" if kind == "head" else "env")
        g = build(item, d)
        # welded vert of each input vert (same position), computed before anything moves
        from mathutils.kdtree import KDTree
        kd = KDTree(len(g.data.vertices))
        for i, v in enumerate(g.data.vertices):
            kd.insert(v.co, i)
        kd.balance()
        widx = [kd.find(v)[1] for v in d["V"]]
        nb = gg.adjacency(g)
        surf = gg.BodySurface(parts, k["parts"], gg.region_of_bone)
        reg = regions(g, surf, nb)
        c.pop("_free", None)
        if c.get("strings"):  # cloth drawstrings: small separate pieces at the front of the waistband
            G0 = vb.verts_np(g)
            free = [ix for ix in vb.islands(g) if 60 <= len(ix) <= 400 and G0[ix, 2].min() > B["Hips"].z - 0.25
                    and np.abs(G0[ix, 0]).max() < 0.09 and G0[ix, 1].mean() > 0.0]
            c["_free"] = np.concatenate(free) if free else None
        pre = vb.verts_np(g)
        if raw:   # the shape exactly as modeled; weights the same way as the automatic fit
            anchors = [(lambda r: r[2] if r else None)(surf.nearest(v, {reg[i]})) for i, v in enumerate(pre)]
            if kind in ("outfit", "shirt") and c.get("over_gloves", True):
                # the one clean-up raw shirts still get: sleeve ends that are inside a glove go over it
                c["_before_over"] = pre.copy()
                gloves = gg.glove_objs(sex)
                if gloves:
                    gg.push_over(g, gloves, surf, nb)
            w = gg.garment_weights(g, surf, reg, c, kind, B, nb)
        elif kind == "hands":
            # gloves are fitted snug by hand: keep the shape exactly; only verts actually inside the skin step out to
            # 0.6 mm, one by one (a smoothed push widened the finger openings; the 3 cm unclip stretched the thumb
            # hole into a fin)
            k["gap"] = 0.001
            surf, anchors, w = gg.finish(item, g, parts, B, reg, c, k, nb, sex, pre, iters=0, loose=9.0,
                                         loose_arm=None, unclip_on=False)
        else:     # light clean-up (no pulling in: loose = 9 m, unless the item sets handfit_loose) + the same layering
                  # and weights as the automatic fit
            hl = c.get("handfit_loose")
            surf, anchors, w = gg.finish(item, g, parts, B, reg, c, k, nb, sex, pre, iters=4 if hl else 1,
                                         loose=hl or 9.0, loose_arm=None)
            if hl and kind == "head":
                # tighten the hood only: the mask over the face keeps the hand-fitted shape (pulled in, its top
                # edge folded over the nose bridge), blended back from in front of the ears
                H = vb.verts_np(parts["head"])
                ear_y = H[:, 1].mean() + 0.03                    # Blender: +Y = the face side
                G = vb.verts_np(g)
                t = np.clip((G[:, 1] - ear_y) / 0.04, 0, 1)
                t = (t * t * (3 - 2 * t))[:, None]
                vb.set_verts(g, G * (1 - t) + pre * t)
                w = gg.garment_weights(g, surf, reg, c, kind, B, nb)
        if d.get("stiff"):
            w = stiffen(w, d["stiff"], widx, item)
        if d.get("pins"):
            w = pin_weights(w, d["pins"], widx, B, item)
        parts_out = gg.export_parts(g, w, tex, c)
        if c.get("swing"):
            swing_bone(item, c, d, parts_out[0])
        if d.get("panels"):
            panel_bones(item, sex, c, d, parts_out[0])
        if d.get("on"):
            mark_on(d, parts_out[0])
        jai = None
        if d.get("jute"):
            jp, jai = jute_part(item, d["jute"], g, pre, w, surf, reg)
            parts_out.append(jp)
            print(f"  {item} {sex}: jute {len(jp['verts'])} verts, {len(jp['tris'])} tris")
        json.dump(dict(item=item, sex=sex, parts=parts_out), open(os.path.join(OUT, f"{item}_{sex}.json"), "w"))
        if sex == "male" and female is None:
            # derive the female fit: same-topology parts move with the body; hands go by nearest point
            fparts, _, _ = vb.load_body("female", head="ref" if kind == "head" else "env")
            fsurf = gg.BodySurface(fparts, k["parts"], gg.region_of_bone)
            G = c.pop("_before_over", None)
            G = vb.verts_np(g) if G is None else G     # before the shirt was pushed out over the (male) gloves
            F = G.copy()
            same = all(np.array_equal(a["T"], b["T"]) for a, b in zip(surf.data, fsurf.data))
            for i, a in enumerate(anchors):
                if not a:
                    continue
                pm = surf.eval(a)[0]
                pf = surf.eval(a, fsurf)[0] if same else fsurf.nearest(pm, {reg[i]})[0]
                F[i] = G[i] + (pf - pm)
            if d.get("origin") is not None and c.get("swing"):
                raise SystemExit(f"{item}: a swinging piece needs its own female object (its pivot moves with it)")
            female = dict(d, V=F[widx])   # back to the un-welded vertex list the female mesh is rebuilt from
            if jai is not None:           # the cards move with their anchors (pre -> clean-up -> female offset)
                J, DF = d["jute"], (F - pre)[jai]
                female["jute"] = dict(J, V=np.asarray(J["V"]) + DF, A=np.asarray(J["A"]) + DF)
        print(f"{item} {sex}: {len(d['V'])} verts")


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    raw = "--raw" in argv
    only = [a for a in argv if not a.startswith("--")]
    bpy.ops.wm.open_mainfile(filepath=FIT)
    include_all_collections()
    os.makedirs(OUT, exist_ok=True)
    males, females = grab("Clothing Male", only), grab("Clothing Female", only)
    for item in [i for i in males if i not in fit.CFG]:
        print(f"  {item}: not in {'pack.json' if vb.vc_pack.PACK else 'tools/fit.py'}, skipped")
        males.pop(item)
    # layer order: what a garment layers against must be fitted first (shoes, gloves, pants -> shirts -> hats); an
    # item's "over" list comes before it even across kinds (boots fitted over tucked-in pants)
    def rank(it, seen=()):
        r = vb.vc_pack.KIND_ORDER.index(fit.CFG[it]["kind"])
        for o in fit.CFG[it].get("over", []):
            if o in fit.CFG and o not in seen:
                r = max(r, rank(o, seen + (it,))[0] + 0.5)
        return (r, it)
    for item, m in sorted(males.items(), key=lambda kv: rank(kv[0])):
        process(item, m, females.get(item), raw)
    weld_seams([g for g in (vb.vc_pack.PACK or {}).get("seams", []) if not only or any(i in only for i in g)])
    lie_on([i for i in males if i in fit.CFG])
    print("DONE", len(males), "items")


main()
