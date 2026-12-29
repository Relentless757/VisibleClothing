"""A gear pack's outfit in motion, before it ever runs in the game: skeleton poses (idle, run, stop, turns, crouch, jump), linear
blend skinning with the exported weights, the cloth under Unity Cloth's limits (max distance, backstop, the player rig's capsule
colliders) and the hanging pieces with the DLL's own swing (src/BiomeGear.cs GearSwingRig, same constants).

VC_PACK=<pack> python tools/gear_motion.py sim <gear index> <male|female> <out.npz>       plain Python (numpy)
blender -b --factory-startup -P tools/gear_motion.py -- draw <in.npz> <out folder> <part/parts> [every] [samples]
A gear that doesn't exclude the head (see-through visor) is drawn on the character's own head: face in skin color, neck and shoulders
below the chin in magenta, which must never show (BG_LEAKS=1: all skin magenta and the visor solid; counts what shows). BG_FACE=<asian01 ...> picks another face (the gear's head piece adapts to it).
Prints where legs or suit show through the cloth. A look, not a proof: the game's own animations and cloth solver differ.
"""
import json, math, os, sys
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
FPS = 24
# capsule colliders of the game's baseRigPrefab (3.5): bone, radius, height, axis, center
CAPS = [("Hips", .14, .375, 0, (0, 0, 0)), ("LeftUpLeg", .13, .5, 1, (0, -.2, 0)), ("RightUpLeg", .13, .5, 1, (0, -.2, 0)),
        ("LeftLeg", .07, .5467, 1, (0, -.2733, 0)), ("RightLeg", .07, .5467, 1, (0, -.2733, 0)),
        ("LeftArm", .08, .265, 0, (-.1325, 0, 0)), ("RightArm", .08, .265, 0, (.1325, 0, 0)), ("Spine2", .18, .46, 1, (0, .11, 0)),
        ("LeftForeArm", .05, .5472, 0, (-.2736, 0, 0)), ("RightForeArm", .05, .5472, 0, (.2736, 0, 0)), ("Head", .1, .3, 1, (0, .02, 0))]
FEMALE_HIPS = ("Hips", .15, .375, 0, (0, 0, -.03))      # SDCSUtils.setupRig
INERTIA = .5                                              # cloth.worldVelocityScale of a drape


def rot(axis, deg):
    a = np.asarray(axis, float); a = a / np.linalg.norm(a); t = math.radians(deg)
    K = np.array([[0, -a[2], a[1]], [a[2], 0, -a[0]], [-a[1], a[0], 0]])
    return np.eye(3) + math.sin(t) * K + (1 - math.cos(t)) * K @ K


def panel_lift(M, hip, knee, pn):
    """A coat's front (its bone at rest: M) turned up about its hinge at the belt so that its hem clears the thigh ("radius" thick, trousers included);
    where the thigh is above the hinge itself, the hinge rises with it. It goes to the side with the leg, at most 45 degrees, and lying on the leg it sits
    "wide" further out; while the leg is out less than 11 degrees it only goes ahead, so a coat stays closed on someone who stands. No jumps, whichever way
    the leg swings. pn: the panel (from_fitting_blend.panel_bones). -> the bone now. GearSwingRig.Lift in src/BiomeGear.cs, same steps."""
    ln, r = pn["len"], pn["radius"]
    o, down, ahead = M[:3, 3], M[:3, 1], M[:3, 2]; left = np.cross(down, ahead)                # the wearer's left
    leg = knee - hip; leg = leg / np.linalg.norm(leg); f, s, d = leg @ ahead, leg @ left, leg @ down
    aside = sm(.19, .38, math.acos(np.clip(d, -1, 1)))                                       # 11 to 22 degrees out
    turn = aside * np.clip(math.atan2(s, f), -math.pi / 4, math.pi / 4); to = ahead * math.cos(turn) + left * math.sin(turn)
    a = math.atan2(leg @ to, d)                                                              # how far the leg is up
    if a <= 0:
        return M
    c = (o - hip) @ ahead * math.cos(a) - (o - hip) @ down * math.sin(a)                     # from the thigh's middle line to the hinge
    up = max(0., r - c); lift = min(a - math.asin(np.clip((c + up - r) / ln, -.5, .95)), 1.9); N = M.copy(); N[:3, 3] = o + (to * math.cos(a) - down * math.sin(a)) * up
    if lift > 0:
        N[:3, 3] += left * ((1 if pn["side"] == "Left" else -1) * pn["wide"] * aside * math.sin(min(lift, math.pi / 2)))
        N[:3, :3] = rot(np.cross(down, to), math.degrees(lift)) @ M[:3, :3]
    return N


def strap(M, ring, ln):
    """A strap in front of a coat's front, M = moving along with that front as a whole: its top end stays on its ring at the belt and it points to where its
    middle (ln down) lies on the front now. GearSwingRig.Place in src/BiomeGear.cs."""
    d = M[:3, 3] + M[:3, 1] * ln - ring; n = np.linalg.norm(d); N = M.copy(); N[:3, 3] = ring
    if n > 1e-6:
        ax = np.cross(M[:3, 1], d / n); s = np.linalg.norm(ax)
        if s > 1e-7:
            N[:3, :3] = rot(ax, math.degrees(math.atan2(s, M[:3, 1] @ d / n))) @ M[:3, :3]
    return N


sm = lambda a, b, x: (lambda t: t * t * (3 - 2 * t))(min(max((x - a) / (b - a), 0), 1))
END = 9.0


def pose(t):
    """bone -> rotation about its joint (Unity world axes: +Z forward, left = -X), root position, root yaw."""
    X, Y, Z = (1, 0, 0), (0, 1, 0), (0, 0, 1)
    run = sm(.6, 1.0, t) * (1 - sm(3.0, 3.3, t))
    cr = sm(5.0, 5.5, t) * (1 - sm(6.5, 7.0, t))
    ph = 2 * math.pi * 1.35 * (t - .6)
    R = {}
    for s, sg, p in (("Left", -1, ph), ("Right", 1, ph + math.pi)):
        th = run * (-15 - 38 * math.sin(p)); kn = run * (22 + 48 * max(0, math.cos(p))) + 4
        air = sm(7.55, 7.7, t) * (1 - sm(7.95, 8.1, t))
        dip = sm(7.3, 7.5, t) * (1 - sm(7.55, 7.62, t)) + .7 * sm(8.0, 8.12, t) * (1 - sm(8.15, 8.45, t))
        th += -100 * cr - 45 * dip - 25 * air; kn += 118 * cr + 80 * dip + 35 * air
        R[s + "UpLeg"] = rot(X, th) @ rot(Z, sg * (4 + 8 * cr)); R[s + "Leg"] = rot(X, kn); R[s + "Foot"] = rot(X, -(th + kn) * .8 * (cr + dip))
        R[s + "Arm"] = rot(X, run * 32 * math.sin(p) - 25 * cr) @ rot(Z, sg * -30); R[s + "ForeArm"] = rot(X, -(15 + 60 * run + 40 * cr))
    dipc = sm(7.3, 7.5, t) * (1 - sm(7.55, 7.62, t))
    R["Spine1"] = rot(X, 6 * run + 12 * cr) @ rot(Y, run * 7 * math.sin(ph)); R["Hips"] = rot(X, 5 * run + 8 * cr) @ rot(Y, -run * 6 * math.sin(ph))
    R["Spine2"] = rot(X, 4 * run + 10 * cr + 15 * dipc)
    R["Neck"] = rot(X, -6 * cr); R["Head"] = rot(Y, 40 * sm(.1, .4, t) * (1 - sm(.5, .8, t)) - 45 * sm(5.7, 5.95, t) * (1 - sm(6.2, 6.4, t))) @ rot(X, -12 * cr)
    yaw = 110 * sm(3.6, 3.95, t) - 200 * sm(4.3, 4.75, t) + 90 * sm(8.3, 8.8, t)
    j = (t - 7.62) / .45
    y = run * .035 * abs(math.sin(ph)) - .46 * cr - .16 * (sm(7.3, 7.5, t) * (1 - sm(7.55, 7.65, t)) + .7 * sm(8.0, 8.12, t) * (1 - sm(8.15, 8.45, t))) + (.42 * 4 * j * (1 - j) if 0 < j < 1 else 0)
    return R, y, yaw


def speed(t):
    return 5.0 * sm(.6, 1.0, t) * (1 - sm(3.0, 3.3, t))


def simulate():
    sys.path.insert(0, HERE)
    import vc_pack
    gi, sex, out = int(sys.argv[2]), sys.argv[3], sys.argv[4]
    gear = vc_pack.PACK["gears"][gi]
    ids = [gear[k] for k in ("body", "head", "hands", "feet") if gear.get(k)]
    ids += [i for i, it in vc_pack.items().items() if it.get("merge_into") and set(ids) & set(vc_pack.merge_targets(i))]
    nodes = json.load(open(os.path.join(vc_pack.BASE_WORK, f"body_{sex}.json")))["nodes"]
    names = [n["name"] for n in nodes]; par = [n["parent"] for n in nodes]; ix = {n: i for i, n in enumerate(names)}
    REST = np.array([n["world"] for n in nodes], float)
    LOC = np.array([np.linalg.inv(REST[p]) @ REST[i] if p >= 0 else REST[i] for i, p in enumerate(par)])
    parts, swings, panels = [], [], []
    for it in ids:
        for p in json.load(open(os.path.join(vc_pack.OUT, f"{it}_{sex}.json")))["parts"]:
            if p.get("swing"):
                swings.append(p["swing"])
            panels += [q for q in p.get("panels", []) if q["name"] not in [x["name"] for x in panels]]
            parts.append(dict(p, item=it))
    if "head" not in vc_pack.items()[gear["body"]].get("excludes", ""):
        face = os.environ.get("BG_FACE", "white04")
        smrs = {s["node"]: s for s in json.load(open(os.path.join(vc_pack.BASE_WORK, "heads", f"{sex}_{face}.json")))["smrs"]}
        if face != "white04":           # the head piece's shape for this face, as the DLL turns it on
            import pack_unity
            hp = [p for p in parts if p["item"] in [gear["head"]] + [i for i, it in vc_pack.items().items() if it.get("merge_into") and gear["head"] in vc_pack.merge_targets(i)]]
            at = np.concatenate([np.array(p["verts"], float) for p in hp]); cache = os.path.join(os.path.dirname(vc_pack.OUT), f"faces_{gear['head']}_{sex}.npz")      # not in out: deploy.py compares that with the bundle
            old = dict(np.load(cache)) if os.path.exists(cache) else None      # dict: reads it all and lets go of the file
            if old is None or old["at"].shape != at.shape or not np.allclose(old["at"], at):
                off = np.cumsum([0] + [len(p["verts"]) for p in hp]); tr = np.concatenate([np.array(p["tris"]).reshape(-1, 3) + o for p, o in zip(hp, off)])
                nm, dl = pack_unity.shapes_for(vc_pack.items()[gear["head"]], at.ravel().tolist(), sex, tr.ravel().tolist())
                tmp = f"{cache}.{os.getpid()}.npz"; np.savez(tmp, at=at, names=np.array(nm), D=np.array(dl).reshape(len(nm), -1, 3)); os.replace(tmp, cache); old = dict(np.load(cache))
            D = old["D"][list(old["names"]).index(face)]; a = 0
            for p in hp:
                p["verts"] = (np.array(p["verts"], float) + D[a:a + len(p["verts"])]).tolist(); a += len(p["verts"])
        for q in ("head", "eyes"):
            s = smrs[q]; V = np.array(s["verts"], float); T = np.array(s["tris"]).reshape(-1, 3); low = V[T][:, :, 1].mean(1) < 1.585
            for nm, tt in ((q, T[~low]), ("neck", T[low])):
                if len(tt):
                    parts.append(dict(item="skin:" + nm, part="skin", texture="", verts=s["verts"], normals=s["normals"], uv=s["uv"], tris=tt.tolist(),
                                      weights=[[[s["bones"][b], w] for b, w in zip(bi_, bw_) if w > 0] for bi_, bw_ in zip(s["bi"], s["bw"])]))
    bones = names + [s["name"] for s in swings] + [s["name"] for s in panels]
    bi = {n: i for i, n in enumerate(bones)}
    inv = [np.linalg.inv(m) for m in REST]
    for s in swings + panels:
        M = np.eye(4); up, fw = np.array(s["up"]), np.array(s["fwd"]); M[:3, :3] = np.stack([np.cross(up, fw), up, fw], 1); M[:3, 3] = s["pos"]
        s["rest"] = M; inv.append(np.linalg.inv(M))
    pan = {q["side"]: q for q in panels}
    for s in swings + panels:
        s["on"] = pan[s["parent"][6:]] if s["parent"].startswith("Panel ") else None        # a strap hanging from the coat's front
        s["M"] = np.linalg.inv(s["on"]["rest"] if s["on"] else REST[ix[s["parent"]]]) @ s["rest"]
    inv = np.array(inv)
    for p in parts:
        W = np.zeros((len(p["verts"]), 4)); B = np.zeros((len(p["verts"]), 4), int)
        for i, ws in enumerate(p["weights"]):
            for k, (b, w) in enumerate(ws[:4]):
                W[i, k], B[i, k] = w, bi[b]
        p["W"], p["B"] = W / np.maximum(W.sum(1, keepdims=True), 1e-9), B
        p["V"] = np.c_[np.array(p["verts"], float), np.ones(len(W))]; p["N"] = np.array(p["normals"], float)

    def worlds(t):
        R, y, yaw = pose(t); Wd = np.empty_like(REST); Y = np.eye(4); Y[:3, :3] = rot((0, 1, 0), yaw); Y[1, 3] = y
        for i, q in enumerate(par):
            Wd[i] = (Wd[q] if q >= 0 else np.eye(4)) @ LOC[i]
            if names[i] in R:      # the rotation is given in the character's axes at rest: turn about the joint
                j = Wd[i][:3, 3].copy(); Rp = (Wd[q][:3, :3] @ REST[q][:3, :3].T) if q >= 0 else np.eye(3); T = Rp @ R[names[i]] @ Rp.T
                Wd[i][:3, :3] = T @ Wd[i][:3, :3]; Wd[i][:3, 3] = j
        return np.array([Y @ w for w in Wd])

    def skin(p, S):
        M = (S[p["B"]] * p["W"][..., None, None]).sum(1)
        return np.einsum("nij,nj->ni", M, p["V"])[:, :3], np.einsum("nij,nj->ni", M[:, :3, :3], p["N"])

    cloths = [p for p in parts if p["part"] == "drape"]
    whole = None
    if cloths:       # several cloth pieces move on their own; here they share one solver
        n0 = np.cumsum([0] + [len(p["verts"]) for p in cloths])
        whole = dict(V=np.concatenate([p["V"] for p in cloths]), W=np.concatenate([p["W"] for p in cloths]), B=np.concatenate([p["B"] for p in cloths]),
                     N=np.concatenate([p["N"] for p in cloths]), tris=np.concatenate([np.array(p["tris"]) + a for p, a in zip(cloths, n0)]),
                     cloth=np.concatenate([np.array(p["cloth"]) * p["cloth_max"] for p in cloths]), cloth_max=1.0)
        for p, a in zip(cloths, n0): p["at"] = slice(a, a + len(p["verts"]))
    cloth = whole
    caps = [c for c in ([FEMALE_HIPS] + CAPS[1:] if sex == "female" else CAPS) if c[0] in gear.get("cloth_colliders", "").split(",")]
    if cloth is not None:                                     # particles = distinct positions, as in Unity
        P0 = cloth["V"][:, :3]; _, first, wid = np.unique(np.round(P0, 6), axis=0, return_index=True, return_inverse=True); wid = wid.reshape(-1)
        fr = np.array(cloth["cloth"])[first]; lim = fr * cloth["cloth_max"]; T = wid[np.array(cloth["tris"])]
        E = np.unique(np.sort(np.concatenate([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]]), 1), axis=0); X0 = P0[first]
        nb = [[] for _ in X0]; [(nb[a].append(b), nb[b].append(a)) for a, b in E]
        E2 = np.unique(np.sort(np.array([(a, b) for c in nb for a in c for b in c if a < b]), 1), axis=0)
        C = np.r_[E, E2]; st = np.r_[np.full(len(E), .95), np.full(len(E2), .3)]; L = np.linalg.norm(X0[C[:, 0]] - X0[C[:, 1]], axis=1)
        cnt = np.bincount(C.ravel(), np.repeat(st, 2), len(X0)) + 1e-9
    NF, SUB, G = int(END * FPS), 6, np.array([0, -9.81, 0])
    dt = 1 / FPS / SUB; frames = {i: [] for i in range(len(parts))}; root = np.zeros(3); p_ = q_ = None; stats = []; tips = {}; swmax = {s["name"]: [] for s in swings}
    last = None; rootx = 0.0
    for f in range(-8, NF):
        for s_ in range(SUB):
            t = max(0., (f + (s_ + 1) / SUB) / FPS); Wd = worlds(t); rootx += speed(t) * dt; yaw = math.radians(pose(t)[2]) if t > 3.5 else 0
            fwd = np.array([0, 0, 1.])
            S = np.empty((len(bones), 4, 4)); S[:len(names)] = Wd @ inv[:len(names)]
            for k, pn in enumerate(panels):
                M2 = panel_lift(Wd[ix[pn["parent"]]] @ pn["M"], Wd[ix[pn["side"] + "UpLeg"]][:3, 3], Wd[ix[pn["side"] + "Leg"]][:3, 3], pn)
                pn["now"] = M2; S[len(names) + len(swings) + k] = M2 @ inv[len(names) + len(swings) + k]
            for k, sw in enumerate(swings):                   # GearSwingRig in src/BiomeGear.cs
                M = (sw["on"]["now"] if sw["on"] else Wd[ix[sw["parent"]]]) @ sw["M"]
                if sw["on"]: M = strap(M, (Wd[ix["Hips"]] @ inv[ix["Hips"]] @ sw["rest"])[:3, 3], sw["len"])
                o = M[:3, 3] + fwd * rootx; up, out_ = M[:3, 1], M[:3, 2]; ln = sw["len"]; ma = float(sw["name"][3:5])
                free = ma >= 30; tip, vel, o0 = tips.get(sw["name"], (o + up * ln, np.zeros(3), o)); n = max(1, math.ceil(dt * 240)); h = dt / n
                for a in range(1, n + 1):
                    ok = o0 + (o - o0) * a / n; vel = vel + ((G if free else 0) + (40. if free else 1600.) * (o0 + (o - o0) * (a - 1) / n + up * ln - tip) - (2.2 if free else 12.) * (vel - (o - o0) / dt) - .35 * vel) * h
                    d = tip + vel * h - ok; d /= np.linalg.norm(d); into = (up - d) @ out_
                    if into > .01: d = d + out_ * (into - .01); d /= np.linalg.norm(d)
                    c_ = np.clip(d @ up, -1, 1)
                    if c_ < math.cos(math.radians(ma)): ax = np.cross(up, d); d = rot(ax, ma) @ up
                    new = ok + d * ln; vel = (new - tip) / h; tip = new
                tips[sw["name"]] = (tip, vel, o); swmax[sw["name"]].append(math.degrees(math.acos(np.clip(d @ up, -1, 1))))
                ax = np.cross(up, d); sn = np.linalg.norm(ax); Q = np.eye(4)
                if sn > 1e-6: Q[:3, :3] = rot(ax, math.degrees(math.atan2(sn, d @ up)))
                M2 = M.copy(); M2[:3, :3] = Q[:3, :3] @ M[:3, :3]; S[len(names) + k] = M2 @ inv[len(names) + k]
            if cloth is None: continue
            tg, tn = skin(cloth, S); tgt = tg[first] + fwd * rootx * INERTIA; nn = tn[first]; nn /= np.linalg.norm(nn, axis=1, keepdims=True) + 1e-9
            if p_ is None: p_, q_ = tgt.copy(), tgt.copy()
            v = (p_ - q_) * (1 - .35 * dt * 10); q_ = p_.copy(); p_ = p_ + v + G * dt * dt
            capw = []
            for b, r, hh, ax, c in caps:
                M = Wd[ix[b]]; ce = M[:3, :3] @ np.array(c) + M[:3, 3] + fwd * rootx * INERTIA; u = M[:3, ax] * max(hh / 2 - r, 0); capw.append((ce - u, ce + u, r))
            for _ in range(8):
                d = p_[C[:, 1]] - p_[C[:, 0]]; l = np.linalg.norm(d, axis=1) + 1e-12; c = d * ((l - L) / l * .5 * st)[:, None]
                p_ = p_ + np.stack([np.bincount(C[:, 0], c[:, a], len(X0)) - np.bincount(C[:, 1], c[:, a], len(X0)) for a in range(3)], 1) / cnt[:, None] * 1.5
                for a, b, r in capw:
                    ab = b - a; k = np.clip(((p_ - a) @ ab) / (ab @ ab + 1e-12), 0, 1); w = p_ - a - k[:, None] * ab; dd = np.linalg.norm(w, axis=1) + 1e-9; p_ = p_ + w / dd[:, None] * np.maximum(0, r - dd)[:, None]
                e = p_ - tgt; w = (e * nn).sum(1); e = e - nn * np.minimum(0, w + .002)[:, None]; l = np.linalg.norm(e, axis=1); p_ = tgt + e * np.minimum(1, lim / (l + 1e-12))[:, None]
        if f < 0: continue
        for i, p in enumerate(parts):
            Vf = (p_ - fwd * rootx * INERTIA)[wid][p["at"]] if p["part"] == "drape" else skin(p, S)[0]
            frames[i].append(Vf.astype(np.float32))
        if cloth is not None: stats.append(np.linalg.norm(p_ - tgt, axis=1).max())
    print(f"{sex}: {NF} frames, cloth moves up to {max(stats) * 100 if stats else 0:.1f} cm; swings:", ", ".join(f"{k} median {np.median(v):.0f} p95 {np.percentile(v, 95):.0f} max {max(v):.0f} deg" for k, v in swmax.items()))
    o = dict(n=len(parts))
    for i, p in enumerate(parts):
        o[f"T{i}"], o[f"UV{i}"], o[f"F{i}"], o[f"tex{i}"], o[f"item{i}"], o[f"part{i}"] = np.array(p["tris"]), np.array(p["uv"]), np.array(frames[i]), p["texture"], p["item"], p["part"]
    np.savez(out, out_dir=vc_pack.OUT, **o)


def draw():
    import bpy
    from mathutils import Vector
    from mathutils.bvhtree import BVHTree
    a = sys.argv[sys.argv.index("--") + 2:]
    D = np.load(a[0]); out = a[1]; part, parts_ = map(int, a[2].split("/")); every = int(a[3]) if len(a) > 3 else 1; spp = int(a[4]) if len(a) > 4 else 8
    LEAKS = bool(os.environ.get("BG_LEAKS"))
    os.makedirs(out, exist_ok=True); bpy.ops.wm.read_factory_settings(use_empty=True); sc = bpy.context.scene; obs, mats = [], {}
    b = lambda V: np.asarray(V)[:, [0, 2, 1]]            # Unity -> Blender: faces +Y, left = -X
    for i in range(int(D["n"])):
        me = bpy.data.meshes.new(f"p{i}"); T = D[f"T{i}"][:, [0, 2, 1]]; me.from_pydata(b(D[f"F{i}"][0]).tolist(), [], T.tolist()); uv = D[f"UV{i}"][T.ravel()]
        me.uv_layers.new(name="UV").data.foreach_set("uv", uv.astype(np.float32).ravel()); me.polygons.foreach_set("use_smooth", [True] * len(T)); tex = str(D[f"tex{i}"])
        if not tex:                      # the character's own skin
            tex = str(D[f"item{i}"])
            m = mats.setdefault(tex, bpy.data.materials.new(tex)); m.use_nodes = True
            next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED").inputs["Base Color"].default_value = (1, 0, 1, 1) if tex.endswith("neck") or LEAKS else (.02, .02, .02, 1) if tex.endswith("eyes") else (.55, .33, .24, 1)
            if tex.endswith("neck") or LEAKS: e = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED"); e.inputs["Emission Color"].default_value = (1, 0, 1, 1); e.inputs["Emission Strength"].default_value = 1
        elif tex not in mats:
            m = mats[tex] = bpy.data.materials.new(tex); m.use_nodes = True; t = m.node_tree; bs = next(n for n in t.nodes if n.type == "BSDF_PRINCIPLED"); stem = os.path.join(str(D["out_dir"]), tex[:-4])
            for sfx, cs in ((".png", "sRGB"), ("_n.png", "Non-Color"), ("_rmoe.png", "Non-Color")):
                glass = sfx == ".png" and os.path.exists(stem + "_glass.png")
                if not os.path.exists(stem + sfx): continue
                n = t.nodes.new("ShaderNodeTexImage"); n.image = bpy.data.images.load(stem + ("_glass" if glass else "") + sfx); n.image.colorspace_settings.name = cs
                if sfx == ".png":
                    t.links.new(n.outputs[0], bs.inputs["Base Color"])
                    if glass and not LEAKS: t.links.new(n.outputs[1], bs.inputs["Alpha"])
                elif sfx == "_n.png": q = t.nodes.new("ShaderNodeNormalMap"); t.links.new(n.outputs[0], q.inputs["Color"]); t.links.new(q.outputs[0], bs.inputs["Normal"])
                else: q = t.nodes.new("ShaderNodeSeparateColor"); n.image.alpha_mode = "CHANNEL_PACKED"; t.links.new(n.outputs[0], q.inputs[0]); t.links.new(q.outputs[0], bs.inputs["Roughness"]); t.links.new(q.outputs[1], bs.inputs["Metallic"])
        me.materials.append(mats[tex]); o = bpy.data.objects.new(f"p{i}", me); sc.collection.objects.link(o); obs.append(o)
    sc.render.engine = "CYCLES"; sc.cycles.device = "CPU"; sc.render.threads_mode = "FIXED"; sc.render.threads = int(os.environ.get("BG_THREADS", "10")); sc.cycles.samples = spp; sc.cycles.use_denoising = True; sc.cycles.max_bounces = 3
    sc.view_settings.view_transform = "AgX"; sc.view_settings.look = "AgX - Medium High Contrast"; w = bpy.data.worlds.new("w"); sc.world = w; w.use_nodes = True; bg = w.node_tree.nodes["Background"]; bg.inputs[0].default_value = (.32, .34, .37, 1); bg.inputs[1].default_value = .9
    for l, e, s in (((2.2, 2.6, 2.9), 190, 1.4), ((-2.6, 1.6, 1.8), 80, 1.8), ((-.6, -2.8, 2.6), 170, 1.3)):
        d = bpy.data.lights.new("l", "AREA"); d.energy, d.size = e, s; q = bpy.data.objects.new("l", d); sc.collection.objects.link(q); q.location = l; q.rotation_euler = (Vector((0, 0, 1)) - Vector(l)).to_track_quat("-Z", "Y").to_euler()
    c = bpy.data.objects.new("c", bpy.data.cameras.new("c")); sc.collection.objects.link(c); sc.camera = c; c.data.type = "ORTHO"; cz, c.data.ortho_scale = map(float, os.environ.get("BG_VIEW", "1.0,2.25").split(","))      # BG_VIEW=<height>,<size>: closer
    d = Vector(tuple(map(float, os.environ.get("BG_DIR", "-.62,1,.12").split(",")))).normalized(); c.location = Vector((0, 0, cz)) + d * 5; c.rotation_euler = (-d).to_track_quat("-Z", "Y").to_euler(); sc.render.resolution_x, sc.render.resolution_y = 560, 720
    fr = [int(x) for x in os.environ["BG_FRAMES"].split(",")] if os.environ.get("BG_FRAMES") else range(0, len(D["F0"]), every)
    for f in list(fr)[part::parts_]:
        for i, o in enumerate(obs):
            o.data.vertices.foreach_set("co", b(D[f"F{i}"][f]).astype(np.float32).ravel()); o.data.update()
        sc.render.filepath = f"{out}/f_{f:03d}.png"; bpy.ops.render.render(write_still=True)
        if LEAKS:
            im = bpy.data.images.load(sc.render.filepath); px = np.empty(len(im.pixels), np.float32); im.pixels.foreach_get(px); px = px.reshape(-1, 4)
            print("LEAK", os.path.basename(out), f, "pixels", int(((px[:, 0] > .55) & (px[:, 2] > .55) & (px[:, 1] < .42)).sum()))
    print("DRAWN", part)


if __name__ == "__main__":
    draw() if "--" in sys.argv else simulate()
