"""A gear's cloth as Unity really simulates it. gear_motion.py's own solver keeps its limits exactly; PhysX doesn't, so coat plates
that come through a cape in the game only show up here.

VC_PACK=<pack> python tools/cloth_probe.py <gear index> <male|female> <out.npz>      builds the motion, plays it on the built prefab in Unity
(batch mode, about half a minute; UNITY=<Unity.exe> picks another editor) and writes frames like gear_motion.py sim: its "draw" shows them.
CLOTH_TUNE="back=0,vel=0.2" tries cloth settings without a rebuild (names: ClothProbe.Tune).
BG_MOTION=<routine.npz>: the game's own animations instead of the made-up ones (bones recorded in the running game: _work/ingame_test, command "bones").
Run a pack build first (the prefab under unity/Assets/VC/Packs/<pack>/Gen). Motion: gear_motion's, with shoulder blades, then a run with
aiming, melee swings and raised arms. Prints where the outfit sticks out through each cloth piece.
"""
import json, math, os, struct, subprocess, sys
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import gear_motion as gm      # noqa: E402
import vc_pack                # noqa: E402

FPS, EVERY, END, WARM = 60, 2, 16.0, 45      # WARM: frames standing still first, so the cloth has settled
rot, sm = gm.rot, gm.sm
X, Y, Z = (1, 0, 0), (0, 1, 0), (0, 0, 1)


def upper(tw=0, bend=0, la=(0, -30), ra=(0, 30), lc=(0, 0), rc=(0, 0)):
    """Spine twist and bend, arms (forward, sideways), shoulder blades (forward, up), degrees."""
    R = {b: rot(Y, tw / 3) @ rot(X, bend / 3) for b in ("Spine1", "Spine2", "Spine3")}
    R["LeftArm"], R["RightArm"] = rot(X, -la[0]) @ rot(Z, la[1]), rot(X, -ra[0]) @ rot(Z, ra[1])
    R["LeftShoulder"], R["RightShoulder"] = rot(Y, lc[0]) @ rot(Z, -lc[1]), rot(Y, -rc[0]) @ rot(Z, rc[1])
    return R


ACTS = [(9.0, {}), (9.6, upper(-20, 6, (75, -15), (70, 15), (20, 6), (16, 8))), (10.6, upper(-35, -5, (20, -20), (110, 25), (5, 0), (-15, 25))),
        (10.85, upper(35, 18, (-20, -30), (80, 10), (-10, 0), (25, 10))), (11.4, upper(-35, -5, (20, -20), (110, 25), (5, 0), (-15, 25))),
        (11.65, upper(35, 18, (-20, -30), (80, 10), (-10, 0), (25, 10))), (12.3, upper(0, -5, (150, -10), (150, 10), (0, 28), (0, 28))),
        (13.0, upper(18, 22, (60, -35), (-50, 35), (18, 6), (-14, 6))), (13.35, upper(-18, 22, (-50, -35), (60, 35), (-14, 6), (18, 6))),
        (13.7, upper(18, 22, (60, -35), (-50, 35), (18, 6), (-14, 6))), (14.05, upper(-18, 22, (-50, -35), (60, 35), (-14, 6), (18, 6))), (15.0, {}), (END, {})]


def mix(a, b, k):
    """Between two rotations (k 0..1), along the shortest turn."""
    D = b @ a.T
    c = np.clip((np.trace(D) - 1) / 2, -1, 1)
    if c > 1 - 1e-9:
        return a
    ax = np.array([D[2, 1] - D[1, 2], D[0, 2] - D[2, 0], D[1, 0] - D[0, 1]])
    return rot(ax, math.degrees(math.acos(c)) * k) @ a


def pose(t):
    """-> rotations, height, yaw, forward speed"""
    if t < 9.0:
        R, y, yaw = gm.pose(t)
        run = sm(.6, 1.0, t) * (1 - sm(3.0, 3.3, t))
        s = math.sin(2 * math.pi * 1.35 * (t - .6))
        R["LeftShoulder"], R["RightShoulder"] = rot(Y, -12 * run * s) @ rot(Z, -3 * run), rot(Y, -12 * run * s) @ rot(Z, 3 * run)
        return R, y, yaw, gm.speed(t)
    run = sm(9.0, 9.4, t) * (1 - sm(15.0, 15.4, t))
    R, _, _ = gm.pose(.6 + ((t - 9.0) % (1 / 1.35)) + 1 / 1.35)          # legs of the run, looped
    I = np.eye(3)
    legs = {k: mix(gm.pose(0)[0][k], v, run) for k, v in R.items() if "Leg" in k or "Foot" in k}
    i = max(k for k, (a, _) in enumerate(ACTS) if a <= t)
    a, b = ACTS[i], ACTS[min(i + 1, len(ACTS) - 1)]
    k = sm(0, 1, (t - a[0]) / max(b[0] - a[0], 1e-6))
    st = gm.pose(0)[0]
    R = dict(st)
    for n in ("Spine1", "Spine2", "Spine3", "LeftArm", "RightArm", "LeftShoulder", "RightShoulder"):
        R[n] = mix(a[1].get(n, st.get(n, I)), b[1].get(n, st.get(n, I)), k)
    R.update(legs)
    return R, run * .035 * abs(math.sin(2 * math.pi * 1.35 * (t - 9.0))), 0.0, 5.0 * run


def quat(M):
    q = np.empty(4)
    t = np.trace(M)
    if t > 0:
        s = math.sqrt(t + 1) * 2
        q[:] = (M[2, 1] - M[1, 2]) / s, (M[0, 2] - M[2, 0]) / s, (M[1, 0] - M[0, 1]) / s, s / 4
    else:
        i = int(np.argmax(np.diag(M))); j, k = (i + 1) % 3, (i + 2) % 3
        s = math.sqrt(max(1 + M[i, i] - M[j, j] - M[k, k], 1e-12)) * 2
        q[i], q[j], q[k], q[3] = s / 4, (M[j, i] + M[i, j]) / s, (M[k, i] + M[i, k]) / s, (M[k, j] - M[j, k]) / s
    return q / np.linalg.norm(q)


def recorded(path, names, par, REST):
    """-> per frame (FPS) the bones' matrices relative to the character's place, and that place; frames before WARM stand still"""
    D = np.load(path); at = {n: i for i, n in enumerate(D["names"])}; t = np.arange(0, D["t"][-1], 1 / FPS); k = np.clip(np.searchsorted(D["t"], t), 1, len(D["t"]) - 1)
    u = ((t - D["t"][k - 1]) / np.maximum(D["t"][k] - D["t"][k - 1], 1e-6))[:, None]; A, B = D["b"][k - 1].astype(float), D["b"][k].astype(float)
    W = np.tile(np.eye(4), (len(t), len(names), 1, 1)); have = np.array([n in at for n in names]); j = np.array([at.get(n, 0) for n in names])
    p = A[:, j, :3] * (1 - u[..., None]) + B[:, j, :3] * u[..., None]; q0, q1 = A[:, j, 3:], B[:, j, 3:]; q1 = q1 * np.where((q0 * q1).sum(-1, keepdims=True) < 0, -1, 1); q = q0 * (1 - u[..., None]) + q1 * u[..., None]; q /= np.linalg.norm(q, axis=-1, keepdims=True)
    x, y, z, w = np.moveaxis(q, -1, 0); M = np.stack([1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w), 2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w), 2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)], -1).reshape(*x.shape, 3, 3)
    W[..., :3, :3], W[..., :3, 3] = M, p
    for i in np.flatnonzero(~have):          # helpers the game's rig lacks keep their place on their parent
        W[:, i] = (W[:, par[i]] @ (np.linalg.inv(REST[par[i]]) @ REST[i])) if par[i] >= 0 else np.eye(4)
    root = (D["root"][k - 1] * (1 - u) + D["root"][k] * u).astype(float); root -= root[0]
    return np.concatenate([np.repeat(W[:1], WARM, 0), W]), np.concatenate([np.zeros((WARM, 3)), root])


def main():
    gi, sex, out = int(sys.argv[1]), sys.argv[2], sys.argv[3]
    gear = vc_pack.PACK["gears"][gi]
    nodes = json.load(open(os.path.join(vc_pack.BASE_WORK, f"body_{sex}.json")))["nodes"]
    names = [n["name"] for n in nodes]; par = [n["parent"] for n in nodes]; ix = {n: i for i, n in enumerate(names)}
    REST = np.array([n["world"] for n in nodes], float); INV = np.linalg.inv(REST)
    LOC = np.array([np.linalg.inv(REST[p]) @ REST[i] if p >= 0 else REST[i] for i, p in enumerate(par)])
    NF = WARM + int(END * FPS); W = np.empty((NF, len(names), 4, 4)); root = np.zeros((NF, 3)); x = 0.0
    for f in range(NF):
        t = max(0, f - WARM) / FPS
        R, y, yaw, v = pose(t); x += v / FPS; root[f, 2] = x
        Ym = np.eye(4); Ym[:3, :3] = rot(Y, yaw); Ym[1, 3] = y
        for i, q in enumerate(par):
            Wd = (W[f, q] if q >= 0 else np.eye(4)) @ LOC[i]
            if names[i] in R:
                j = Wd[:3, 3].copy(); Rp = (W[f, q][:3, :3] @ REST[q][:3, :3].T) if q >= 0 else np.eye(3)
                Wd[:3, :3] = Rp @ R[names[i]] @ Rp.T @ Wd[:3, :3]; Wd[:3, 3] = j
            W[f, i] = Wd
        W[f] = Ym @ W[f]
    if os.environ.get("BG_MOTION"):
        W, root = recorded(os.environ["BG_MOTION"], names, par, REST); NF = len(W)
    ids = [gear["body"]] + [i for i, it in vc_pack.items().items() if it.get("merge_into") and gear["body"] in vc_pack.merge_targets(i)]
    pans = {}
    for it in ids:
        for p in json.load(open(os.path.join(vc_pack.OUT, f"{it}_{sex}.json")))["parts"]:
            pans.update({q["name"]: q for q in p.get("panels", [])})
    for pn in pans.values():        # a coat's front, turned up by the thigh (gear_motion.panel_lift)
        up, fw = np.array(pn["up"]), np.array(pn["fwd"]); M0 = np.eye(4); M0[:3, :3] = np.stack([np.cross(up, fw), up, fw], 1); M0[:3, 3] = pn["pos"]
        h, a, b = ix[pn["parent"]], ix[pn["side"] + "UpLeg"], ix[pn["side"] + "Leg"]; P = np.empty((NF, 1, 4, 4))
        for f in range(NF):
            P[f, 0] = gm.panel_lift(W[f, h] @ INV[h] @ M0, W[f, a][:3, 3], W[f, b][:3, 3], pn)
        W = np.concatenate([W, P], 1); ix[pn["name"]] = len(names); names.append(pn["name"]); par.append(h); REST = np.concatenate([REST, M0[None]])
    INV = np.linalg.inv(REST)
    tmp = os.path.join(os.path.dirname(vc_pack.OUT), "probe"); os.makedirs(tmp, exist_ok=True)
    mo, res, log = (os.path.join(tmp, f"{sex}_{gi}_{k}") for k in ("motion.bin", "cloth.bin", "unity.log"))
    with open(mo, "wb") as h:
        h.write(struct.pack("<4i", len(names), NF, EVERY, FPS))
        for n in names:
            h.write(struct.pack("<i", len(n)) + n.encode("ascii"))
        for f in range(NF):
            row = [*root[f]]
            for i, q in enumerate(par):
                L = (np.linalg.inv(W[f, q]) if q >= 0 else np.eye(4)) @ W[f, i]
                row += [*L[:3, 3], *quat(L[:3, :3])]
            h.write(np.array(row, "<f4").tobytes())
    want = [c for c in gear.get("cloth_colliders", "").split(",") if c]
    caps = [c for c in ([gm.FEMALE_HIPS] + gm.CAPS[1:] if sex == "female" else gm.CAPS) if not want or c[0] in want]
    caps = ";".join(":".join([c[0], *map(str, c[1:4]), *map(str, c[4])]) for c in caps)
    prefab = f"Assets/VC/Packs/{vc_pack.NAME}/Gen/gear{sex.capitalize()}{gear['body']}.prefab"
    if os.path.exists(res):
        os.remove(res)
    unity = os.environ.get("UNITY", r"C:\Program Files\Unity\Hub\Editor\2022.3.62f2\Editor\Unity.exe")
    tune = os.environ.get("CLOTH_TUNE", "")      # left out when empty: Unity drops an empty argument and would take the next one
    r = subprocess.run([unity, "-batchmode", "-projectPath", os.path.join(HERE, "..", "unity"), "-executeMethod", "VCPreview.ClothProbeBatch.Run",
                        "-vcPrefab", prefab, "-vcMotion", mo, "-vcOut", res, "-vcCaps", caps, *(["-vcTune", tune] if tune else []), "-logFile", log])
    if r.returncode or not os.path.exists(res):
        sys.exit(f"Unity failed ({r.returncode}), see {log}")
    b = open(res, "rb").read(); o = 4; pieces = []
    for _ in range(struct.unpack("<i", b[:4])[0]):
        n = struct.unpack("<i", b[o:o + 4])[0]; nm = b[o + 4:o + 4 + n].decode(); o += 4 + n
        pieces.append((nm, struct.unpack("<i", b[o:o + 4])[0])); o += 4
    size = 4 + sum(12 * c for _, c in pieces); recs = (len(b) - o) // size
    P, fr = {n: [] for n, _ in pieces}, []
    for k in range(recs):
        q = o + k * size; fr.append(struct.unpack("<i", b[q:q + 4])[0]); q += 4
        for nm, c in pieces:      # particles are relative to the root bone (Hips) of that frame: exact for the pinned ones
            H = W[fr[-1], ix["Hips"]]; V = np.frombuffer(b, "<f4", 3 * c, q).reshape(-1, 3); q += 12 * c
            P[nm].append(V @ H[:3, :3].T + H[:3, 3] + root[fr[-1]])
    # the outfit, skinned here; the cloth particles = distinct mesh positions in first-seen order
    parts = []
    for it in ids:
        for p in json.load(open(os.path.join(vc_pack.OUT, f"{it}_{sex}.json")))["parts"]:
            if not p.get("swing"):
                parts.append(dict(p, item=it))

    def skin(p, f):
        if "WW" not in p:
            WW = np.zeros((len(p["verts"]), 4)); BB = np.zeros((len(p["verts"]), 4), int)
            for i, ws in enumerate(p["weights"]):
                for k, (bn, w) in enumerate(ws[:4]):
                    WW[i, k], BB[i, k] = w, ix[bn]
            p["WW"], p["BB"], p["VV"] = WW / np.maximum(WW.sum(1, keepdims=True), 1e-9), BB, np.c_[np.array(p["verts"], float), np.ones(len(WW))]
        S = W[f] @ INV
        return np.einsum("nij,nj->ni", (S[p["BB"]] * p["WW"][..., None, None]).sum(1), p["VV"])[:, :3] + root[f]

    D = dict(n=len(parts), out_dir=vc_pack.OUT); err = {}
    for i, p in enumerate(parts):
        F = []
        cfg = ((vc_pack.items()[p["item"]].get("cloth") or {}) if p["part"] == "drape" else {})
        nm = next((n for n, c in pieces if n.endswith("_" + (cfg.get("name") or "drape"))), None) if p["part"] == "drape" else None
        if nm:
            seen, wid = {}, []
            for v in map(tuple, np.array(p["verts"], np.float32).tolist()):
                wid.append(seen.setdefault(v, len(seen)))
            wid = np.array(wid); cnt = dict(pieces)[nm]
            if len(seen) != cnt:
                sys.exit(f"{nm}: {cnt} particles in Unity, {len(seen)} positions here")
        for k, f in enumerate(fr):
            if f < WARM:
                continue
            S = skin(p, f)
            if nm:
                C = P[nm][k][wid]; err.setdefault(nm, []).append(np.linalg.norm(C - S, axis=1)); S = C
            F.append((S - root[f]).astype(np.float32))
        D[f"T{i}"], D[f"UV{i}"], D[f"F{i}"], D[f"tex{i}"], D[f"item{i}"], D[f"part{i}"] = np.array(p["tris"]), np.array(p["uv"]), np.array(F), p["texture"], p["item"], p["part"]
    for nm, e in err.items():
        e = np.array(e) * 1000
        print(f"{sex} {nm}: {len(e)} frames, particles off their skinned place: median {np.median(e):.1f}, p95 {np.percentile(e, 95):.1f}, max {e.max():.1f} mm; stillest {e.min(0).min():.2f}")
    np.savez(out, **D)


if __name__ == "__main__":
    main()
