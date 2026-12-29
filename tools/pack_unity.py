"""Flatten _work/out/<Item>_<sex>.json (+ skeletons) into JsonUtility-friendly files under
unity/Assets/VC/Data, and copy the textures to unity/Assets/VC/Textures.

python tools/pack_unity.py [items...]   (default: every _work/out/*_male.json / *_female.json)
With VC_PACK=<pack folder>: <pack>/build/out -> unity/Assets/VC/Packs/<name>/ (see tools/vc_pack.py).
"""
import glob, json, os, shutil, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vc_pack
from PIL import Image
ROOT = vc_pack.ROOT
WORK = vc_pack.BASE_WORK         # the vanilla body / skeleton / heads read from the user's game
OUT = vc_pack.OUT                # fitted garments: base mod or the selected clothing pack
VC = vc_pack.UNITY_DIR           # unity/Assets/VC or unity/Assets/VC/Packs/<name>
TEX_SIZE = {}                    # texture -> max size, read by BuildClothing.cs (Data/_textures.json)
# parts that go to a child mesh with a Unity Cloth: the T1 pants' drawstrings (pinned by height), and a pack item's
# "cloth" piece (e.g. the RIOT helmet's nape drape: per-vertex freedom from the fitting file, see from_fitting_blend)
CLOTH_PARTS = ("strings", "drape")
# jute strand cards (tools/jute_cards.py, from_fitting_blend.jute_part): a static child mesh with an alpha-cut material
# (BuildClothing.cs, texture <Item>_jute), drawn from both sides with the garment's normals on both
JUTE_PART = "jute"


def skeleton(sex):
    d = json.load(open(os.path.join(WORK, f"body_{sex}.json")))
    nodes = d["nodes"]
    start = next(i for i, n in enumerate(nodes) if n["name"] == "Origin")
    keep, idx = [], {}
    for i, n in enumerate(nodes):  # Origin and everything under it (nodes are in DFS order)
        if i == start or n["parent"] in idx:
            idx[i] = len(keep)
            keep.append(n)
    return dict(names=[n["name"] for n in keep],
                parents=[idx.get(n["parent"], -1) for n in keep],
                pos=[x for n in keep for x in n["pos"]],
                rot=[x for n in keep for x in n["rot"]],
                scl=[x for n in keep for x in n["scl"]])


def pack(path):
    d = json.load(open(path))
    item, sex = d["item"], d["sex"]
    kind = vc_pack.kind_of(item)
    if kind is None:
        print(f"{item}: unknown item, skipped"); return
    if vc_pack.merge_targets(item):
        return  # pants merged into their outfit's prefab (the chest slot draws one model)
    for f in sorted(glob.glob(os.path.join(OUT, f"*_{sex}.json"))):   # pants (or a shared shirt) that belong to it
        other = os.path.basename(f)[:-len(f"_{sex}.json")]
        if item in vc_pack.merge_targets(other):
            d["parts"] = d["parts"] + [dict(q, item=other) for q in json.load(open(f))["parts"]]
    jute = [p for p in d["parts"] if p["part"] == JUTE_PART]
    d["parts"] = [q for p in d["parts"] if p["part"] != JUTE_PART for q in split_glass(p)]
    # vanilla gear's sizes: outfits 4096, head / hands / feet 2048; RMOE (low-frequency data) at half
    small = kind in ("head", "hands", "feet")
    for p in jute:
        stem = os.path.splitext(p["texture"])[0]
        TEX_SIZE[stem] = 2048   # the strand atlas (tools/jute_texture.py)
        TEX_SIZE[stem + "_rmoe"] = 256
        jute_rmoe(stem)
    for p in d["parts"]:
        stem = os.path.splitext(p["texture"])[0]
        if p.get("glass"):
            continue
        TEX_SIZE[stem] = 2048 if small else max(TEX_SIZE.get(stem, 0), 4096)
        cap = ((vc_pack.items() or {}).get(stem) or {}).get("texture_size")   # pack.json: a small part's own cap
        if cap:           # gloves, boots, headgear: also more than their 2048 (gloves fill the screen in first person)
            TEX_SIZE[stem] = int(cap) if small else min(TEX_SIZE[stem], int(cap))
        TEX_SIZE[stem + "_n"] = TEX_SIZE[stem]
        TEX_SIZE[stem + "_rmoe"] = TEX_SIZE[stem] // 2
        TEX_SIZE[stem + "_glass"] = TEX_SIZE[stem]
    bones, bone_i = [], {}
    main_acc, child_acc = new_acc(), new_acc()
    child, more = None, {}     # the first cloth piece; further ones by name (pack.json cloth "name"), each its own renderer
    # pack.json "single_sided": the garment is a closed shell wound outward (e.g. after tools/uv_decimate.py), so its
    # outer faces hide everything inside: no inward copy, half the vertices and triangles. A merged item goes by its own
    # setting. "unchecked": all faces are known to look outward, but the piece isn't closed (a small hard-surface model)
    hang = []     # vertex ranges (in the main mesh) of hanging pieces and of items with "first_person": false
    own = lambda p: ((vc_pack.items() or {}).get(p.get("item", item)) or {}).get("single_sided")
    for p in d["parts"]:
        cloth = p["part"] in CLOTH_PARTS
        if cloth:
            extra_name = (((vc_pack.items() or {}).get(p.get("item", item)) or {}).get("cloth") or {}).get("name") \
                if p["part"] == "drape" else None
            if extra_name:
                assert extra_name not in more and extra_name not in CLOTH_PARTS, f"{item}: two cloth pieces named {extra_name}"
                cloth_acc = more[extra_name] = new_acc()
            else:
                assert child in (None, p["part"]), f"{item}: give further cloth pieces a \"name\" ({child}, {p['part']})"
                child, cloth_acc = p["part"], child_acc
            if "cloth_max" in p:
                cloth_acc["maxDistance"] = p["cloth_max"]
                cc = ((vc_pack.items() or {}).get(p.get("item", item)) or {}).get("cloth") or {}
                if cc.get("solver"):                       # steps per second, Unity's default is 120
                    cloth_acc["solver"] = float(cc["solver"])
                if cc.get("inertia"):                      # how much of the player's speed and of its changes the cloth feels
                    cloth_acc["velocityScale"], cloth_acc["accelerationScale"] = map(float, cc["inertia"])
                    cloth_acc["inertiaSet"] = True
        elif own(p) and own(p) != "unchecked" and not p.get("glass"):
            grp = next((g for g in vc_pack.PACK.get("seams", []) if p.get("item", item) in g), None)
            if grp and grp[0] != item:
                pass                                         # cut from one surface: checked together, with the first piece
            elif grp:
                for i in grp:
                    assert ((vc_pack.items() or {})[i]).get("single_sided"), f"{i}: single_sided must be set on every piece of the seams group"
                closed_outward(joined(grp, sex), f"{'+'.join(grp)} {sex}", sheets=int(vc_pack.PACK.get("seams_sheets", 0)))
            else:
                closed_outward(p, f"{item} {sex} {p['part']}")
        left_out = not cloth and ((vc_pack.items() or {}).get(p.get("item", item)) or {}).get("first_person") is False
        if p.get("swing") or left_out:
            hang.append((len(main_acc["verts"]) // 3, len(main_acc["verts"]) // 3 + len(p["verts"]), left_out, bool(p.get("swing"))))
        # a drape is already one sheet (cloth_faces keeps its outer side); the strings are closed tubes
        add_part(cloth_acc if cloth else main_acc, single_sheet(p) if p["part"] == "strings" else p, bones, bone_i,
                 double=not cloth and not p.get("glass") and not own(p))
    jute_acc, jute_anchor = new_acc(), []
    springs = []
    if jute and kind not in ("hands", "feet"):
        jute, springs = jute_springs(jute, item, sex)
    panels = [q for p in d["parts"] for q in p.get("panels", [])]     # a coat's front, lifted by the thighs (from_fitting_blend.panel_bones)
    springs += panels                                                  # before the pieces that hang from it: "parent": "Panel Left"
    springs += [on_panel(p["swing"], panels, item) for p in d["parts"] if p.get("swing")]   # hanging hard pieces (swing_bone)
    for p in jute:
        # one-sided cards: the DLL draws them with the game's shader, alpha cut and Cull Off, and that shader lights a
        # card's back with the same normals as its front (it never reads the face side), so no second copy
        add_part(jute_acc, p, bones, bone_i, double=False)
        jute_anchor += [x for v in p["anchor"] for x in v]
    sx = sex.capitalize()
    if kind in ("outfit", "shirt", "pants"):
        # first person: SDCSUtils.RemoveFPViewObstructingGearPolygons keeps a triangle only if all 3 verts have color r == 0
        # mark collar / shoulder tops / anything near or above the neck, like vanilla gear meshes
        nodes = {n["name"]: n for n in json.load(open(os.path.join(WORK, f"body_{sex}.json")))["nodes"]}
        neck = [nodes["Neck"]["world"][i][3] for i in range(3)]

        def neck_clip(V):
            clip = []
            for i in range(0, len(V), 3):
                dx, dy, dz = V[i] - neck[0], V[i + 1] - neck[1], V[i + 2] - neck[2]
                clip.append(1.0 if (dx * dx + dy * dy + dz * dz) ** 0.5 < 0.17 or dy > -0.03 else 0.0)
            return clip
        main_acc["clip"] = neck_clip(main_acc["verts"])
        top = ((vc_pack.items() or {}).get(item) or {}).get("first_person_top")
        if top:     # bulky shoulders: gone from this height up, out to the shoulder caps, as vanilla marks its gear
            V = main_acc["verts"]
            main_acc["clip"] = [1.0 if c or (V[i * 3 + 1] > top and abs(V[i * 3]) < 0.33) else 0.0
                                for i, c in enumerate(main_acc["clip"])]
        for a, b, left_out, swings in hang: # hanging pieces and cloth: gone in first person, like vanilla's coats (they'd hang still)
            main_acc["clip"][a:b] = whole_pieces(main_acc["verts"][a * 3:b * 3], [t - a for s in main_acc["subs"] for t in s["tris"]], b - a, back=-0.15 if left_out else None, one=swings)
        if child == "drape":
            child_acc["clip"] = [1.0] * (len(child_acc["verts"]) // 3)
        for acc in more.values():
            acc["clip"] = [1.0] * (len(acc["verts"]) // 3)
        print(f"  {item} {sex}: {int(sum(main_acc['clip']))} verts marked for first-person removal")
        if jute_anchor:
            # by where each card vertex is tied on: the game strips them in first person (its shader has _ClipFPV
            # once the DLL swaps it in; the DLL's own fallback does it if the swap failed)
            jute_acc["clip"] = neck_clip(jute_anchor)
            print(f"  {item} {sex}: {int(sum(jute_acc['clip']))} jute verts marked for first-person removal")
    if kind == "head" and not ((vc_pack.items() or {}).get(item) or {}).get("fixed_shape"):   # fixed_shape: hides the head
        cfg = (vc_pack.items() or {}).get(item) or {}
        main_acc["shapeNames"], main_acc["shapeDeltas"] = \
            shapes_for(cfg, main_acc["verts"], sex, sum((list(s["tris"]) for s in main_acc["subs"]), []))
        print(f"  {item} {sex}: {len(main_acc['shapeNames'])} head-fit blend shapes")
        if jute_anchor:   # each card vertex moves with the head point under its anchor
            jute_acc["shapeNames"], jute_acc["shapeDeltas"] = head_shapes(jute_anchor, sex)
    rec = dict(prefab=f"gear{sx}{item}", part=vc_pack.PART_OF_KIND[kind], sex=sx, boneNames=bones, **main_acc)
    if child_acc["verts"]:
        rec["child"] = dict(name=child, **child_acc)
    if more:
        rec["cloths"] = [dict(name=k, **acc) for k, acc in more.items()]
    if jute_acc["verts"]:
        rec["jute"] = jute_acc
    if springs:
        rec["springs"] = springs
    os.makedirs(os.path.join(VC, "Data"), exist_ok=True)
    json.dump(rec, open(os.path.join(VC, "Data", f"{item}_{sex}.json"), "w"))
    extra = f", cloth child '{child}' {len(child_acc['verts'])//3} verts" if child_acc["verts"] else ""
    extra += "".join(f", cloth child '{k}' {len(a['verts'])//3} verts" for k, a in more.items())
    extra += f", jute {len(jute_acc['verts'])//3} verts" if jute_acc["verts"] else ""
    extra += f", {len(springs)} swing bones" if springs else ""
    print(f"{item} {sex}: {len(main_acc['verts'])//3} verts, {len(main_acc['subs'])} submeshes, {len(bones)} bones{extra}")


def on_panel(swing, panels, item):
    """A hanging piece whose parent is "Panel Left" or "Panel Right": the bone of that side of the coat."""
    if not swing["parent"].startswith("Panel "):
        return swing
    name = next((q["name"] for q in panels if q["side"] == swing["parent"][6:]), None)
    if name is None:
        raise SystemExit(f"{item}: {swing['name']} hangs from {swing['parent']}, but no piece of the outfit has that vertex group")
    return dict(swing, parent=name)


CARDS_PER_SPRING = 28     # jute cards per swing bone
SPRING_MAX_RADIUS = 0.12   # m: the widest a group of cards on one swing bone may be (roots from their mean)
SPRING_TIP_WEIGHT = 0.9   # a card's free end: this much on the swing bone, the rest on the garment's bones


def jute_springs(parts, item, sex):
    """Swing bones for the jute (simulated in game by the DLL, JuteSpringRig). The cards are grouped by the body bone
    their free ends move with (supplementary "_sup_" bones count as their parent), then by place (k-means on the
    roots, about CARDS_PER_SPRING cards each). Each group gets a bone "VCJ_<item>_<n>" under that body bone, at the
    roots' mean, +Y down the cards, +Z out of the garment, with the cards' mean length. Along each card the vertices
    move from the garment's bones (root) onto the swing bone (free end, SPRING_TIP_WEIGHT): at rest nothing moves, the
    swing only adds to it. Returns (parts with the new weights, bone list for BuildClothing)."""
    import numpy as np
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    from scipy.cluster.vq import kmeans2
    sk = skeleton(sex)
    parent = {n: (sk["names"][q] if q >= 0 else None) for n, q in zip(sk["names"], sk["parents"])}

    def main(b):
        while b and "_sup_" in b and parent.get(b):
            b = parent[b]
        return b

    out, springs = [], []
    groups = {}     # main bone -> [(part index, card vertex indices, root, unit dir, length, outward)]
    for pi, p in enumerate(parts):
        V, N, UV = np.array(p["verts"], float), np.array(p["normals"], float), np.array(p["uv"], float)
        T = np.array(p["tris"], int)
        n = len(V)
        g = coo_matrix((np.ones(len(T) * 2), (np.r_[T[:, 0], T[:, 0]], np.r_[T[:, 1], T[:, 2]])), shape=(n, n))
        nc, lab = connected_components(g, directed=False)
        order = np.argsort(lab, kind="stable")
        cuts = np.flatnonzero(np.diff(lab[order])) + 1
        for idx in np.split(order, cuts):
            v = UV[idx, 1]
            root, tip = idx[v >= v.max() - 1e-4], idx[v <= v.min() + 1e-4]
            r, t = V[root].mean(0), V[tip].mean(0)
            L = float(np.linalg.norm(t - r))
            if L < 1e-4:
                continue
            w = {}
            for k in tip:
                for b, x in p["weights"][k]:
                    if b:
                        w[main(b)] = w.get(main(b), 0.0) + x
            bone = max(w, key=w.get)
            o = N[root].mean(0)
            groups.setdefault(bone, []).append((pi, idx, r, (t - r) / L, L, o / max(np.linalg.norm(o), 1e-9)))
    weights = [[list(map(list, ws)) for ws in p["weights"]] for p in parts]
    spring_of = {}
    for bone in sorted(groups):
        cards = groups[bone]
        R = np.array([c[2] for c in cards])
        k = max(1, int(round(len(cards) / CARDS_PER_SPRING)))
        if k > 1:
            _, lab = kmeans2(R, k, minit="++", rng=np.random.default_rng(1))   # the same groups every build
        else:
            lab = np.zeros(len(cards), int)
        # a group turns as one around its middle: a wide one (wrapping around a limb) would stretch its edge cards
        # or swing them into the limb, so split any group wider than SPRING_MAX_RADIUS in two until none is
        todo, clusters = [np.flatnonzero(lab == c) for c in range(k)], []
        while todo:
            ix = todo.pop()
            if len(ix) == 0:
                continue
            P = R[ix]
            if len(ix) < 2 or np.linalg.norm(P - P.mean(0), axis=1).max() <= SPRING_MAX_RADIUS:
                clusters.append(ix)
                continue
            _, l2 = kmeans2(P, 2, minit="++", rng=np.random.default_rng(1))
            if l2.min() == l2.max():   # could not split (all roots in one spot)
                clusters.append(ix)
                continue
            todo += [ix[l2 == 0], ix[l2 == 1]]
        clusters.sort(key=lambda ix: tuple(R[ix].mean(0)))   # a stable order, so bone names don't shuffle
        for ix in clusters:
            sel = [cards[i] for i in ix]
            name = f"VCJ_{item}_{len(springs):02d}"
            up = np.mean([x[3] for x in sel], 0)
            up /= max(np.linalg.norm(up), 1e-9)
            fwd = np.mean([x[5] for x in sel], 0)
            fwd -= up * np.dot(fwd, up)
            if np.linalg.norm(fwd) < 1e-3:   # cards standing straight out: any side will do
                fwd = np.cross(up, [1.0, 0.0, 0.0] if abs(up[0]) < 0.9 else [0.0, 0.0, 1.0])
            fwd /= np.linalg.norm(fwd)
            springs.append(dict(name=name, parent=bone, pos=[float(x) for x in np.mean([x[2] for x in sel], 0)],
                                up=[float(x) for x in up], fwd=[float(x) for x in fwd],
                                len=float(np.mean([x[4] for x in sel]))))
            for pi, idx, *_ in sel:
                UV = parts[pi]["uv"]
                vmax, vmin = max(UV[i][1] for i in idx), min(UV[i][1] for i in idx)
                for i in idx:
                    t = (vmax - UV[i][1]) / max(vmax - vmin, 1e-6)    # 0 at the root .. 1 at the free end
                    wj = SPRING_TIP_WEIGHT * t ** 1.3
                    if wj < 0.01:
                        continue
                    ws = sorted([x for x in weights[pi][i] if x[0]], key=lambda x: -x[1])[:3]
                    tot = sum(x[1] for x in ws) or 1.0
                    weights[pi][i] = [[b, x / tot * (1.0 - wj)] for b, x in ws] + [[name, wj]]
                    spring_of[(pi, i)] = name
    for pi, p in enumerate(parts):
        q = dict(p)
        q["weights"] = weights[pi]
        out.append(q)
    per = [sum(1 for k in spring_of if k[0] == pi) for pi in range(len(parts))]
    print(f"  {item} {sex}: {len(springs)} jute swing bones over {sum(len(c) for c in groups.values())} cards "
          f"({', '.join(f'{b} {len(c)}' for b, c in sorted(groups.items(), key=lambda kv: -len(kv[1]))[:6])}...), "
          f"{sum(per)} verts on them")
    return out, springs


def jute_rmoe(stem):
    """RMOE for a strand atlas (the game's shader reads one; its default, white, would be metal and glowing): rough
    dry fiber, no metal, no emission, and occlusion along the strand: the atlas cells hang from the top (v = 1, the
    root, tied on among the other tufts) to the free end (v = 0), so the roots sit in the shade of the layer."""
    import numpy as np
    from PIL import Image
    src, dst = os.path.join(OUT, stem + ".png"), os.path.join(OUT, stem + "_rmoe.png")
    if os.path.exists(dst) and os.path.exists(src) and os.path.getmtime(dst) >= os.path.getmtime(src) \
            and os.path.getmtime(dst) >= os.path.getmtime(__file__):
        return
    n = 256
    v = 1.0 - (np.arange(n) + 0.5) / n                 # image row 0 is the top of the atlas = v 1 (root)
    occ = 0.55 + 0.45 * np.clip(1.0 - v, 0, 1) ** 0.6   # 0.55 at the root, 1 at the tip
    a = np.zeros((n, n, 4), np.uint8)
    a[..., 0] = int(0.9 * 255)
    a[..., 2] = (occ[:, None] * 255).astype(np.uint8)
    Image.fromarray(a, "RGBA").save(dst)


def head_shapes(Vflat, sex):
    """Hats are fitted to the reference head (vc_blender.REF_HEAD, White 04). One blend shape per real head moves the
    hat by that head's offset from the reference at the nearest head points, so it sits on every head as it was
    fitted on the reference (White 04's own shape is zero). The DLL turns on the shape named after the character's head (race + variant, e.g. "asian02").
    Hat parts far from the head (more than ~4.5 cm) keep their shape."""
    import numpy as np
    from scipy.spatial import cKDTree
    head = lambda path: np.array(next(x for x in json.load(open(path))["smrs"] if x["node"] == "head")["verts"])
    env_path = os.path.join(WORK, "heads", f"{sex}_white04.json")   # the reference head hats are fitted to
    if not os.path.exists(env_path):
        return [], []
    E = head(env_path)
    P = np.array(Vflat).reshape(-1, 3)
    d, idx = cKDTree(E).query(P, k=6)
    w = 1.0 / (d + 1e-4)
    w /= w.sum(1, keepdims=True)
    t = np.clip((0.045 - d[:, 0]) / (0.045 - 0.02), 0, 1)
    fade = t * t * (3 - 2 * t)
    names, deltas = [], []
    for f in sorted(glob.glob(os.path.join(WORK, "heads", f"{sex}_*.json"))):
        V = head(f)
        if len(V) != len(E):   # a variant with its own topology: match by nearest vertex (as head_envelope.py)
            V = V[cKDTree(V).query(E)[1]]
        D = ((V - E)[idx] * w[..., None]).sum(1) * fade[:, None]
        names.append(os.path.basename(f)[len(sex) + 1:-5].lower())
        deltas += np.round(D, 6).reshape(-1).tolist()
    return names, deltas


def head_mesh(sex, name):
    """(vertices, triangles) of one of the game's real heads, Unity space."""
    import numpy as np
    d = next(x for x in json.load(open(os.path.join(WORK, "heads", f"{sex}_{name}.json")))["smrs"] if x["node"] == "head")
    return np.array(d["verts"], float), np.array(d["tris"], int).reshape(-1, 3)


def skin_distance(P, V, T, near=0.03):
    """Signed distance (m) of points P to the head surface V, T (+ outside) and the outward direction there, for the
    points within `near` of it (inf farther away). Closest point on the triangles around the 6 nearest vertices."""
    import numpy as np
    from scipy.spatial import cKDTree
    fn = np.cross(V[T[:, 1]] - V[T[:, 0]], V[T[:, 2]] - V[T[:, 0]])     # Unity winding: outward
    vn = np.zeros_like(V)
    for k in range(3):
        np.add.at(vn, T[:, k], fn)
    vn /= np.maximum(np.linalg.norm(vn, axis=1, keepdims=True), 1e-12)
    # triangles around each vertex, as a table padded with -1
    corner = np.argsort(T.ravel(), kind="stable")
    cnt = np.bincount(T.ravel(), minlength=len(V))
    inc = np.full((len(V), cnt.max()), -1)
    inc[np.arange(cnt.max())[None, :] < cnt[:, None]] = corner // 3
    d, idx = cKDTree(V).query(P, k=6, distance_upper_bound=0.5)
    dist, out = np.full(len(P), np.inf), np.zeros_like(P)
    sel = np.where(d[:, 0] < near)[0]
    if not len(sel):
        return dist, out
    cand = np.sort(inc[idx[sel]].reshape(len(sel), -1), axis=1)
    ok = cand >= 0
    ok[:, 1:] &= cand[:, 1:] != cand[:, :-1]                            # each triangle once per point
    pi, ti = np.repeat(sel, ok.sum(1)), cand[ok]
    p, a, b, c = P[pi], V[T[ti, 0]], V[T[ti, 1]], V[T[ti, 2]]
    # closest point on the triangle: the face's own, else the best of the three edges
    n = fn[ti]
    nn = np.maximum((n * n).sum(1), 1e-24)
    w1 = (np.cross(c - b, p - b) * n).sum(1) / nn
    w2 = (np.cross(a - c, p - c) * n).sum(1) / nn
    w3 = 1 - w1 - w2
    B = np.stack([w1, w2, w3], 1)
    best = np.full(len(pi), np.inf)
    bary = np.zeros((len(pi), 3))
    ins = (B >= 0).all(1)
    q = B[:, :1] * a + B[:, 1:2] * b + B[:, 2:] * c
    best[ins] = ((p - q) ** 2).sum(1)[ins]
    bary[ins] = B[ins]
    for u, v, ku, kv in ((a, b, 0, 1), (b, c, 1, 2), (c, a, 2, 0)):
        t = np.clip(((p - u) * (v - u)).sum(1) / np.maximum(((v - u) ** 2).sum(1), 1e-24), 0, 1)
        dd = ((p - u - t[:, None] * (v - u)) ** 2).sum(1)
        m = dd < best
        best[m] = dd[m]
        bary[m] = 0
        bary[m, ku] = 1 - t[m]
        bary[m, kv] = t[m]
    order = np.lexsort((best, pi))
    first = order[np.r_[True, pi[order][1:] != pi[order][:-1]]]
    tri, w, i = T[ti[first]], bary[first], pi[first]
    q = (V[tri] * w[..., None]).sum(1)
    nrm = (vn[tri] * w[..., None]).sum(1)
    nrm /= np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-12)
    dist[i] = np.sqrt(best[first]) * np.sign(((P[i] - q) * nrm).sum(1))
    out[i] = nrm
    return dist, out


SKIN_GAP = 0.0006   # m: how close a face piece may sit to any head's skin (or as close as it was fitted, if closer)


def face_shapes(Vflat, sex):
    """head_shapes for a piece worn ON the face that also stands well off it (pack.json "follow_face": a gas mask with
    its lenses and filter canister). The hat rule leaves whatever is more than 4.5 cm from the head where it was, which
    would stretch the canister between a chin that moved and a tip that didn't. Here every point moves with the skin
    it covers, averaged over an area that grows with its distance from the head (a few millimeters at the seal, the
    whole lower face for the canister), so far parts travel as one. Then whatever ended up under that head's skin
    is pushed out to where it sat on the reference head (at most SKIN_GAP), smoothly."""
    import numpy as np
    from scipy.spatial import cKDTree
    E, T = head_mesh(sex, "white04")
    P = np.array(Vflat, float).reshape(-1, 3)
    U, inv = np.unique(np.round(P, 6), axis=0, return_inverse=True)     # one move per position: seams stay closed
    inv = inv.reshape(-1)
    d0 = cKDTree(E).query(U)[0]
    face = E[:, 1] > E[:, 1].max() - 0.29                               # the head down to under the chin, no shoulders
    dd, idx = cKDTree(E[face]).query(U, k=400)
    sig = np.maximum(0.006, 0.6 * d0)[:, None]
    w = np.exp(-0.5 * ((dd - dd[:, :1]) / sig) ** 2)
    w /= w.sum(1, keepdims=True)
    s0 = skin_distance(U, E, T)[0]
    want = np.minimum(s0, SKIN_GAP)
    kd = cKDTree(U)
    nd, ni = kd.query(U, k=24)
    nw = np.exp(-0.5 * (nd / 0.004) ** 2)
    nw /= nw.sum(1, keepdims=True)

    def one(f):
        name = os.path.basename(f)[len(sex) + 1:-5]
        V, TV = head_mesh(sex, name)
        M = V if len(V) == len(E) else V[cKDTree(V).query(E)[1]]        # own topology: match by nearest vertex
        D = ((M - E)[face][idx] * w[..., None]).sum(1)
        for it in range(12):
            s, n = skin_distance(U + D, V, TV)
            low = np.where(np.isfinite(s), np.maximum(want - s, 0), 0)
            if low.max() < 5e-5:
                break
            step = n * low[:, None]
            sm = (step[ni] * nw[..., None]).sum(1)                      # neighbors come along: no spikes
            D += np.where(np.linalg.norm(sm, axis=1, keepdims=True) > low[:, None], sm, step) if it < 8 else step
        s = skin_distance(U + D, V, TV)[0]
        return (name.lower(), np.round(D[inv], 6).reshape(-1).tolist(),
                float(np.where(np.isfinite(s), np.maximum(want - s, 0), 0).max()))

    from concurrent.futures import ThreadPoolExecutor      # numpy and scipy let other threads run while they work
    names, deltas, worst = [], [], 0.0
    with ThreadPoolExecutor(min(6, os.cpu_count() or 1)) as ex:
        for name, d, low in ex.map(one, sorted(glob.glob(os.path.join(WORK, "heads", f"{sex}_*.json")))):
            names.append(name)
            deltas += d
            worst = max(worst, low)
    print(f"    face piece: follows {len(names)} faces, at most {worst * 1000:.2f} mm under where it was fitted")
    return names, deltas


def face_shapes_smooth(Vflat, sex):
    """face_shapes for a head piece of several layers (hood, mask, helmet over a balaclava; "follow_face": "smooth").
    Pushing single points out of the skin tears such a piece where layers cross and where the head is hollow (mouth, ears,
    nape). Here a push takes everything within a few centimeters along, fading out, so layers keep their order. Only points
    that sat 0 to 12 mm outside the reference head ask for one; a point whose side of the skin can't be right (it would have
    crossed more than 8 mm) doesn't."""
    import numpy as np
    from scipy.spatial import cKDTree
    E, T = head_mesh(sex, "white04")
    P = np.array(Vflat, float).reshape(-1, 3)
    U, inv = np.unique(np.round(P, 6), axis=0, return_inverse=True)
    inv = inv.reshape(-1)
    d0 = cKDTree(E).query(U)[0]
    face = E[:, 1] > E[:, 1].max() - 0.29
    dd, idx = cKDTree(E[face]).query(U, k=400)
    w = np.exp(-0.5 * ((dd - dd[:, :1]) / np.maximum(0.010, 0.6 * d0)[:, None]) ** 2)
    w /= w.sum(1, keepdims=True)
    s0 = skin_distance(U, E, T)[0]
    ask = np.where((s0 > 0) & (s0 < 0.012))[0]
    want = np.minimum(s0[ask], SKIN_GAP)
    FADE = 0.014                                                        # m, how far a push carries (Gaussian)
    kd = cKDTree(U[ask])
    nd, ni = kd.query(U, k=min(160, len(ask)))
    fade = np.exp(-0.5 * (nd / FADE) ** 2)

    def one(f):
        name = os.path.basename(f)[len(sex) + 1:-5]
        V, TV = head_mesh(sex, name)
        M = V if len(V) == len(E) else V[cKDTree(V).query(E)[1]]
        D = ((M - E)[face][idx] * w[..., None]).sum(1)
        for it in range(30):
            s, n = skin_distance(U[ask] + D[ask], V, TV)
            low = np.where(np.isfinite(s) & (s > -0.008), np.maximum(want - s, 0), 0)
            if low.max() < 1e-4:
                break
            g = low[ni] * fade
            amount = g.max(1)                                           # an envelope: no point gets less than it asked for
            way = (n[ni] * g[..., None]).sum(1)
            way /= np.maximum(np.linalg.norm(way, axis=1, keepdims=True), 1e-12)
            D += way * amount[:, None]
        s = skin_distance(U[ask] + D[ask], V, TV)[0]
        left = np.where(np.isfinite(s) & (s > -0.008), np.maximum(want - s, 0), 0)
        return name.lower(), np.round(D[inv], 6).reshape(-1).tolist(), float(left.max())

    from concurrent.futures import ThreadPoolExecutor
    names, deltas, worst = [], [], 0.0
    with ThreadPoolExecutor(min(6, os.cpu_count() or 1)) as ex:
        for name, d, low in ex.map(one, sorted(glob.glob(os.path.join(WORK, "heads", f"{sex}_*.json")))):
            names.append(name)
            deltas += d
            worst = max(worst, low)
    print(f"    face piece (smooth): follows {len(names)} faces, at most {worst * 1000:.2f} mm under where it was fitted")
    return names, deltas


def face_shapes_hard(Vflat, sex, f, tris):
    """A hard helmet (pack.json "follow_face": {"soft": points, "fade": [top, bottom]}): nothing bends or moves but the connected
    pieces at the "soft" points ([x, y, z] in Unity meters, a list per sex: a chin strap), which follow the face as in
    face_shapes_smooth. Between the heights "fade" that goes from nothing (above top, where the strap hangs on the helmet)
    to all of it. Stops if a head doesn't fit in the hard part: its crown (y > 1.765) must stay 8 mm inside."""
    import numpy as np
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    from scipy.spatial import cKDTree
    P, T = np.array(Vflat, float).reshape(-1, 3), np.array(tris).reshape(-1, 3)
    _, weld = np.unique(np.round(P, 5), axis=0, return_inverse=True)
    weld = weld.reshape(-1)
    E = weld[T]
    n = weld.max() + 1
    lab = connected_components(coo_matrix((np.ones(2 * len(E)), (np.r_[E[:, 0], E[:, 0]], np.r_[E[:, 1], E[:, 2]])), shape=(n, n)))[1][weld]
    near = [np.linalg.norm(P - np.array(a), axis=1) for a in f["soft"][sex]]
    picked = [lab[d.argmin()] for d in near]
    if max(d.min() for d in near) > 0.03 or len(set(picked)) < len(picked):
        raise SystemExit(f'"follow_face" "soft": a point is more than 30 mm from the {sex} mesh, or two pick the same piece')
    soft = np.isin(lab, picked)
    if soft.mean() > 0.4:
        raise SystemExit(f'"follow_face" "soft": the points pick {soft.mean():.0%} of the {sex} mesh')
    names, deltas = face_shapes_smooth(P[soft].reshape(-1).tolist(), sex)
    top, bottom = f["fade"]
    w = np.clip((top - P[soft][:, 1]) / (top - bottom), 0, 1)
    w = (w * w * (3 - 2 * w))[None, :, None]
    D = np.zeros((len(names), len(P), 3))
    D[:, soft] = np.array(deltas).reshape(len(names), -1, 3) * w
    room, least = cKDTree(P[~soft]), (9.0, "")
    for name in names:
        H = head_mesh(sex, name)[0]
        H = H[H[:, 1] > 1.765]
        least = min(least, (float(room.query(H)[0].min()), name))
    if least[0] < 0.008:
        raise SystemExit(f'"follow_face": the head {sex} {least[1]} comes within {least[0] * 1000:.0f} mm of the hard part')
    print(f"    hard piece: {int(soft.sum())} of {len(P)} verts follow the face; every crown is at least {least[0] * 1000:.0f} mm inside")
    return names, np.round(D, 6).reshape(-1).tolist()


def shapes_for(cfg, Vflat, sex, tris=None):
    """The per-face shapes of a head piece, by its pack.json "follow_face" (true, "smooth", {"soft": ...}, or none: a hat)."""
    f = cfg.get("follow_face")
    if isinstance(f, dict):
        return face_shapes_hard(Vflat, sex, f, tris)
    return (face_shapes_smooth if f == "smooth" else face_shapes if f else head_shapes)(Vflat, sex)


def compact(p, keep):
    """Part p with only the triangles keep (bool per triangle) and the vertices they use."""
    import numpy as np
    T = np.array(p["tris"])[keep]
    used = sorted(set(T.reshape(-1).tolist()))
    remap = {o: i for i, o in enumerate(used)}
    nv = len(p["verts"])
    q = dict(p)
    for k, v in p.items():
        if isinstance(v, list) and len(v) == nv and k != "tris":
            q[k] = [v[i] for i in used]
    q["tris"] = [[remap[a] for a in t] for t in T.tolist()]
    return q


FP_WHOLE = 254 / 255        # GearFirstPerson.Whole


def whole_pieces(Vflat, tris, n, upper=1.2, back=None, one=False):
    """First-person marks (vertex color r) for n vertices that are left out in first person: 1, but FP_WHOLE for a connected
    piece (a tank, a strap) that reaches above `upper` m. With a mod that shows your own body in first person, the DLL cuts
    marked parts above that height; a whole piece goes with its lower end, or the end would hang there cut open. So does one that sits entirely behind
    z = `back` (the valve under a tank that went). `one`: all of it is one piece, connected or not (a strap and the plastic tip on its end)."""
    import numpy as np
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    V = np.array(Vflat, float).reshape(-1, 3)
    T = np.array(tris, int).reshape(-1, 3)
    T = T[((T >= 0) & (T < n)).all(1)]
    _, at = np.unique(np.round(V, 5), axis=0, return_inverse=True)      # seams are split: connect by position
    at = at.reshape(-1)
    i, j = at[T[:, [0, 1]]].ravel(), at[T[:, [1, 2]]].ravel()
    piece = np.zeros(n, int) if one else connected_components(coo_matrix((np.ones(len(i)), (i, j)), shape=(at.max() + 1,) * 2), directed=False)[1][at]
    top = np.full(piece.max() + 1, -np.inf)
    np.maximum.at(top, piece, V[:, 1])
    go = top > upper
    if back is not None:
        front = np.full(piece.max() + 1, -np.inf)
        np.maximum.at(front, piece, V[:, 2])                            # Unity: +z is the front
        go |= front < back
    return np.where(go[piece], FP_WHOLE, 1.0).tolist()


def split_glass(p):
    """Triangles a material map marks "glass" (tools/material_map.py) -> their own part with the see-through texture
    <stem>_glass.png from prep_textures.py (single-sided: a visor is a thin closed shell, and two faces would double
    the tint). A triangle is glass when at least 3 of its 4 samples (centroid + corners pulled a quarter inward) are."""
    import numpy as np
    import material_map
    stem = os.path.splitext(p["texture"])[0]
    mp = material_map.map_path(vc_pack.PACK_DIR, stem) if vc_pack.PACK_DIR else None
    if not mp or not os.path.exists(mp) or not os.path.exists(os.path.join(OUT, stem + "_glass.png")):
        return [p]
    N = 2048
    ids = material_map.load_ids(mp, N)
    UV, T = np.array(p["uv"], np.float64), np.array(p["tris"])
    tri = UV[T]
    c = tri.mean(1, keepdims=True)
    pts = np.concatenate([c, 0.75 * tri + 0.25 * c], axis=1)
    x = np.clip((pts[..., 0] * N).astype(int), 0, N - 1)
    y = np.clip(((1 - pts[..., 1]) * N).astype(int), 0, N - 1)
    g = (ids[y, x] == material_map.NAMES.index("glass")).sum(1) >= 3
    if not g.any():
        return [p]
    gp = compact(p, g)
    gp["texture"] = stem + "_glass.png"
    gp["glass"] = True
    print(f"  {stem}: {int(g.sum())} of {len(T)} triangles see-through")
    return ([] if g.all() else [compact(p, ~g)]) + [gp]


def joined(group, sex):
    """The garment parts of the items cut from one surface (pack.json "seams"), as one mesh."""
    V, T = [], []
    for it in group:
        for p in json.load(open(os.path.join(OUT, f"{it}_{sex}.json")))["parts"]:
            if p["part"] == "garment":
                T += [[i + len(V) for i in t] for t in p["tris"]]
                V += p["verts"]
    return dict(verts=V, tris=T)


def closed_outward(p, label, sheets=0):
    """Stop unless the part is a closed surface wound outward: every edge (by position: UV seams split vertices) is
    shared by exactly two triangles walking it opposite ways, and every closed piece has a positive volume. Drawn
    single-sided, an open edge or an inside-out piece would show as a hole. sheets: this many pieces may be open sheets (a
    patch lying on the rest)."""
    import numpy as np
    from collections import Counter
    V = np.round(np.array(p["verts"], float) * 1e6).astype(np.int64)
    _, weld = np.unique(V, axis=0, return_inverse=True)
    weld = weld.reshape(-1)
    T = weld[np.array(p["tris"])]
    dirs = Counter()
    for a, b, c in T.tolist():
        dirs[(a, b)] += 1; dirs[(b, c)] += 1; dirs[(c, a)] += 1
    bad = sum(1 for (a, b), n in dirs.items() if n != 1 or dirs.get((b, a), 0) != 1)
    # pieces by shared edges, volume from the vertex positions (Unity order: (a, b, c) winds outward)
    par = list(range(len(T)))

    def find(x):
        while par[x] != x:
            par[x] = par[par[x]]
            x = par[x]
        return x
    first = {}
    for i, t in enumerate(T.tolist()):
        for j in range(3):
            e = (min(t[j], t[(j + 1) % 3]), max(t[j], t[(j + 1) % 3]))
            if e in first:
                par[find(i)] = find(first[e])
            else:
                first[e] = i
    P = np.array(p["verts"], float)
    Tv = np.array(p["tris"])
    vol = np.einsum("ij,ij->i", P[Tv[:, 0]], np.cross(P[Tv[:, 1]], P[Tv[:, 2]])) / 6
    root = np.array([find(i) for i in range(len(T))])
    if sheets and bad:
        open_at = {root[i] for i, t in enumerate(T.tolist()) for j in range(3)
                   if dirs[(t[j], t[(j + 1) % 3])] != 1 or dirs.get((t[(j + 1) % 3], t[j]), 0) != 1}
        # only a small piece can be excused: an open coat must stop the build, not be left out of the check
        if len(open_at) <= sheets and sum(int((root == r).sum()) for r in open_at) <= .1 * len(T):
            print(f"  {label}: {len(open_at)} open sheet(s) of {[int((root == r).sum()) for r in open_at]} triangles left out of the check")
            keep = ~np.isin(root, list(open_at))
            bad, root, vol = 0, root[keep], vol[keep]
    inside_out = [int((root == r).sum()) for r in np.unique(root) if vol[root == r].sum() <= 0]
    if bad or inside_out:
        raise SystemExit(f"{label}: \"single_sided\" needs a closed surface wound outward, but {bad} edge(s) are open, "
                         f"shared by more than two triangles or walked the same way, and {len(inside_out)} piece(s) "
                         f"{inside_out[:6]} (triangles) are inside out. Clean it with tools/uv_decimate.py (it repairs "
                         f"folds and inside-out pieces) or drop single_sided.")
    print(f"  {label}: closed and wound outward ({len(np.unique(root))} piece(s)), drawn single-sided")


def new_acc():
    return dict(verts=[], normals=[], uv=[], boneIdx=[], boneW=[], subs=[])


def single_sheet(p):
    """Cloth strings: the model's strings are flat closed tubes (front, back and rim faces). Unity Cloth moves both
    sides independently, so they pass through each other and the back side flickers through (dark patches). The game's
    material (set by the DLL's GameShader) draws both sides of a face, like vanilla's single-layer capes: keep only the
    faces looking forward (Unity +z), compacted."""
    import numpy as np
    N = np.array(p["normals"]); T = np.array(p["tris"])
    T = T[N[T].mean(1)[:, 2] > 0]          # exported vertex normals point outward; +z = the character's front
    used = sorted(set(T.reshape(-1).tolist()))
    remap = {o: i for i, o in enumerate(used)}
    q = dict(p)
    for k in ("verts", "normals", "uv", "weights"):
        q[k] = [p[k][i] for i in used]
    q["tris"] = [[remap[a] for a in t] for t in T.tolist()]
    print(f"  strings: single sheet {len(q['tris'])} of {len(p['tris'])} faces")
    return q


def add_part(acc, p, bones, bone_i, double=True, flip=True):
    # double-sided: Tripo garments are open shells, so add an inward-facing copy of every face.
    # Not for cloth pieces: Cloth welds each vertex with its copy and recomputes normals, the opposite
    # faces cancel out and the strings flicker black (the strings are closed tubes anyway).
    # flip=False (jute cards): the copy keeps the normals, so both sides of a card light like the layer they belong to.
    p = dict(p)
    if double:
        nv = len(p["verts"])
        p["verts"] = p["verts"] + p["verts"]
        p["normals"] = p["normals"] + ([[-x for x in n] for n in p["normals"]] if flip else p["normals"])
        p["uv"] = p["uv"] + p["uv"]
        p["weights"] = p["weights"] + p["weights"]
        p["tris"] = p["tris"] + [[t[0] + nv, t[2] + nv, t[1] + nv] for t in p["tris"]]
    base = len(acc["verts"]) // 3
    if "cloth" in p:   # per-vertex freedom of a cloth piece (0 = pinned .. 1 = the item's max_distance)
        acc.setdefault("cloth", [0.0] * base)
        acc["cloth"] += p["cloth"]
    elif "cloth" in acc:
        acc["cloth"] += [0.0] * len(p["verts"])
    acc["verts"] += [x for v in p["verts"] for x in v]
    acc["normals"] += [x for v in p["normals"] for x in v]
    acc["uv"] += [x for v in p["uv"] for x in v]
    for ws in p["weights"]:
        ws = (ws + [["", 0.0]] * 4)[:4]
        for name, w in ws:
            if name and name not in bone_i:
                bone_i[name] = len(bones)
                bones.append(name)
            acc["boneIdx"].append(bone_i.get(name, 0))
            acc["boneW"].append(w)
    tex, tris = os.path.splitext(p["texture"])[0], [base + i for t in p["tris"] for i in t]
    if p.get("swing") and acc["subs"] and acc["subs"][-1]["texture"] == tex:   # hanging pieces with one texture: one submesh
        acc["subs"][-1]["tris"] += tris
    else:
        acc["subs"].append(dict(texture=tex, tris=tris))
    os.makedirs(os.path.join(VC, "Textures"), exist_ok=True)
    stem = os.path.splitext(p["texture"])[0]
    for name in (p["texture"], stem + "_n.png", stem + "_rmoe.png", *dye_maps(stem)):   # albedo + optional normal + RMOE + dye maps
        src, dst = os.path.join(OUT, name), os.path.join(VC, "Textures", name)
        if os.path.exists(src) and (not os.path.exists(dst) or os.path.getmtime(dst) < os.path.getmtime(src)):
            shutil.copy2(src, dst)
    for old in (stem + "_ms.png", stem + "_ms.png.meta"):   # Standard-shader metal/smooth map (before RMOE)
        if os.path.exists(os.path.join(VC, "Textures", old)):
            os.remove(os.path.join(VC, "Textures", old))


def dye_maps(stem):
    """The two maps tools/dye_maps.py made for a texture listed under "dyes" in pack.json; none otherwise, and then none may
    be left in the Unity project from an earlier build either."""
    names = [stem + "_zones.png", stem + "_tone.png"]
    if stem in (vc_pack.PACK or {}).get("dyes", {}):
        for n in names:
            w = Image.open(os.path.join(OUT, n)).width
            TEX_SIZE[n[:-4]] = w if n.endswith("_tone.png") else min(w, 1024)
        return names
    for n in names:
        for old in (n, n + ".meta"):
            if os.path.exists(os.path.join(VC, "Textures", old)):
                os.remove(os.path.join(VC, "Textures", old))
    return []


def main():
    os.makedirs(os.path.join(VC, "Data"), exist_ok=True)
    for sex in ("male", "female"):
        json.dump(skeleton(sex), open(os.path.join(VC, "Data", f"skeleton_{sex}.json"), "w"))
    items = sys.argv[1:]
    files = sorted(glob.glob(os.path.join(OUT, "*_male.json")) + glob.glob(os.path.join(OUT, "*_female.json")))
    for f in files:
        if not items or any(os.path.basename(f).startswith(i + "_") for i in items):
            pack(f)
    old = os.path.join(VC, "Data", "_textures.json")
    sizes = dict(json.load(open(old)) if os.path.exists(old) and items else {}, **TEX_SIZE)
    json.dump(sizes, open(old, "w"), indent=0)


if __name__ == "__main__":
    main()
