"""Decimate a closed, textured garment mesh without moving its texture: every surviving vertex keeps its position and
its UVs, so the baked / painted maps still fit as they are.

    python tools/uv_decimate.py <in.npz> <out.npz> --tol 0.001 [--min-ratio 0.3] [--normal 0.5]

in.npz (Blender export): P (nv,3) positions, T (nf,3) triangles, UV (nf,3,2) per-corner UVs, optional MI / SM
(material index / smooth flag per triangle) and G (groups, nv) vertex-group weights. out.npz has the same keys for
the kept triangles, plus KEEP: the original index of every kept vertex.

Repairs first: pairs of triangles folded onto each other (same three vertices, opposite winding: a two-edge vertex
between two quads, triangulated onto itself) are removed, then small closed pockets stuck onto the surface along an
edge it also uses. The result must be a clean closed surface (no open,
non-manifold or same-way edges, no doubled triangles), or the tool stops.

Half-edge collapses only (a vertex merges into a neighbor that stays where it is), ordered by quadric error:
- A vertex inside a UV island merges into any neighbor; its triangles take that neighbor's UV in the island.
- A vertex on a seam between two islands (exactly two UVs, exactly two seam edges) merges only along the seam, into
  the next seam vertex, on both sides at once: the seam stays closed (no cracks) and both islands keep matching edges.
- Corners where three or more islands meet, dart tips, and anything irregular stay.
A collapse is refused if it would break the surface (link condition: no non-manifold edges, no closed holes, the
genus stays; no pocket folded into a doubled triangle), flip or squash a triangle in 3D or in UV space, or move the
texture: every removed vertex is tracked with its position and UV, and after each collapse its UV must lie in (or
within --seam-px texels of) a new triangle, at a point within --tol meters of where it was. So --tol bounds both the
shape error and the texture swim. Where a seam straightens, every original seam vertex of that stretch must stay
within --seam-px texels (default 0.5; --texels: the texture size) of the new edge, so an island neither grows into
the gutter (the triangles would sample other islands' colors) nor shrinks. A texture with clean padding (its gutter
repeats the island's edge) can allow more. Material borders stay. --inward also limits how far the surface may sink against its outward normal (the body would poke
through), and an optional TOLV array in in.npz gives a tighter tolerance per vertex (e.g. a mask over the face).
Inside-out closed pieces are turned the right way out first (volume < 0).
"""
import argparse
import heapq
import math
import time

import numpy as np


def _sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _norm(a):
    return math.sqrt(a[0] * a[0] + a[1] * a[1] + a[2] * a[2])


def _tri_n(P, f):
    a, b, c = P[f[0]], P[f[1]], P[f[2]]
    return _cross(_sub(b, a), _sub(c, a))


def _quality(P, f):
    """4*sqrt(3)*area / sum of squared edges: 1 = equilateral, 0 = degenerate."""
    a, b, c = P[f[0]], P[f[1]], P[f[2]]
    n = _norm(_cross(_sub(b, a), _sub(c, a)))
    s = _dot(_sub(b, a), _sub(b, a)) + _dot(_sub(c, b), _sub(c, b)) + _dot(_sub(a, c), _sub(a, c))
    return 2 * math.sqrt(3) * n / s if s > 0 else 0.0


def _uv_area(U, fw):
    a, b, c = U[fw[0]], U[fw[1]], U[fw[2]]
    return (b[0] - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (b[1] - a[1])


def _bary(U, fw, p):
    a, b, c = U[fw[0]], U[fw[1]], U[fw[2]]
    d = (b[0] - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (b[1] - a[1])
    if d == 0:
        return None
    l1 = ((p[0] - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (p[1] - a[1])) / d
    l2 = ((b[0] - a[0]) * (p[1] - a[1]) - (p[0] - a[0]) * (b[1] - a[1])) / d
    return (1 - l1 - l2, l1, l2)


def _seg_d2(p, a, b):
    """Squared 2D distance from p to the segment a-b."""
    ux, uy = b[0] - a[0], b[1] - a[1]
    wx, wy = p[0] - a[0], p[1] - a[1]
    L = ux * ux + uy * uy
    t = 0.0 if L == 0 else max(0.0, min(1.0, (wx * ux + wy * uy) / L))
    dx, dy = wx - t * ux, wy - t * uy
    return dx * dx + dy * dy


def _tri_uv_d2(U, fw, p, bc):
    """Squared UV distance from p to the triangle fw (0 inside; bc = p's barycentrics in it)."""
    if min(bc) >= 0:
        return 0.0
    a, b, c = U[fw[0]], U[fw[1]], U[fw[2]]
    return min(_seg_d2(p, a, b), _seg_d2(p, b, c), _seg_d2(p, c, a))


def _qeval(q, p):
    x, y, z = p
    return (q[0] * x * x + 2 * q[1] * x * y + 2 * q[2] * x * z + 2 * q[3] * x + q[4] * y * y + 2 * q[5] * y * z
            + 2 * q[6] * y + q[7] * z * z + 2 * q[8] * z + q[9])


class Decimator:
    def __init__(self, P, T, UV, tol, normal_min=0.5, quality_min=0.02, lock=None, inward=None, tolv=None,
                 uv_tol=0.5 / 2048, mi=None):
        nv = len(P)
        self.uvtol2 = float(uv_tol) ** 2
        self.MI = None if mi is None else [int(x) for x in mi]
        tv = np.full(nv, float(tol)) if tolv is None else np.minimum(np.asarray(tolv, float), tol)
        self.tolv2 = (tv * tv).tolist()
        self.inward = float("inf") if inward is None else float(inward)
        self.normal_min = normal_min
        self.quality_min = quality_min
        self.P = [tuple(map(float, p)) for p in P]
        # wedges: one per (vertex, UV) pair
        key = np.round(UV.reshape(-1, 2) * (1 << 22)).astype(np.int64)
        k = np.column_stack([T.reshape(-1), key])
        uniq, inv = np.unique(k, axis=0, return_inverse=True)
        inv = inv.reshape(-1)
        wuv = np.zeros((len(uniq), 2))
        wuv[inv] = UV.reshape(-1, 2)
        self.U = [tuple(map(float, u)) for u in wuv]
        self.F = T.tolist()
        self.FW = inv.reshape(-1, 3).tolist()
        self.alive = [True] * len(self.F)
        self.nfaces = len(self.F)
        self.vf = [set() for _ in range(nv)]
        for i, f in enumerate(self.F):
            for v in f:
                self.vf[v].add(i)
        self.dead = [False] * nv
        self.locked = [False] * nv if lock is None else [bool(x) for x in lock]
        # area-weighted plane quadrics
        Pn = np.asarray(P, float)
        Tn = np.asarray(T)
        n = np.cross(Pn[Tn[:, 1]] - Pn[Tn[:, 0]], Pn[Tn[:, 2]] - Pn[Tn[:, 0]])
        ln = np.linalg.norm(n, axis=1)
        area = ln / 2
        nu = n / np.maximum(ln, 1e-30)[:, None]
        d = -np.einsum("ij,ij->i", nu, Pn[Tn[:, 0]])
        a, b, c = nu[:, 0], nu[:, 1], nu[:, 2]
        q = np.column_stack([a * a, a * b, a * c, a * d, b * b, b * c, b * d, c * c, c * d, d * d]) * area[:, None]
        Q = np.zeros((nv, 10))
        A = np.zeros(nv)
        for j in range(3):
            np.add.at(Q, Tn[:, j], q)
            np.add.at(A, Tn[:, j], area)
        self.Q = Q.tolist()
        self.A = A.tolist()
        # outward vertex normals (area-weighted), for the inward limit
        N = np.zeros((nv, 3))
        for j in range(3):
            np.add.at(N, Tn[:, j], n)
        N /= np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-30)
        self.N = [tuple(x) for x in N.tolist()]
        # removed vertices, one point per wedge: original position, UV, normal, tolerance; kept on the face whose UV
        # holds it
        self.PP, self.PU, self.PN, self.PT, self.PS = [], [], [], [], []   # PS: the point was on a seam
        self.fp = [[] for _ in self.F]
        self.ver = [0] * nv
        self.heap = []
        self.stats = dict(collapses=0, link=0, kind=0, flip=0, uvflip=0, quality=0, swim=0, uvout=0, seam=0,
                          inward=0, stale=0)

    # --- neighborhood -------------------------------------------------------------------------------------------
    def ring(self, v):
        r = set()
        for f in self.vf[v]:
            r.update(self.F[f])
        r.discard(v)
        return r

    def kind(self, v):
        """('m', wedge) inside an island, ('s', seam neighbors, per-neighbor edge info) on a plain seam, None: stays."""
        if self.locked[v]:
            return None
        if self.MI is not None and len({self.MI[f] for f in self.vf[v]}) > 1:   # a material border stays
            return None
        edges, ws = {}, set()
        for f in self.vf[v]:
            F, FW = self.F[f], self.FW[f]
            i = F.index(v)
            ws.add(FW[i])
            for j in (1, 2):
                edges.setdefault(F[(i + j) % 3], []).append((f, FW[i], FW[(i + j) % 3]))
        seam = []
        for x, lst in edges.items():
            if len(lst) != 2:
                return None
            (_, a1, b1), (_, a2, b2) = lst
            if a1 != a2 or b1 != b2:
                seam.append(x)
        if not seam:
            return ("m", next(iter(ws))) if len(ws) == 1 else None
        if len(ws) == 2 and len(seam) == 2:
            for x in seam:
                (_, a1, b1), (_, a2, b2) = edges[x]
                if a1 == a2 or b1 == b2:
                    return None
            return ("s", seam, edges)
        return None

    # --- the heap -----------------------------------------------------------------------------------------------
    def push(self, v, u):
        if self.locked[v] or self.dead[v] or self.dead[u]:
            return
        pu = self.P[u]
        qv, qu = self.Q[v], self.Q[u]
        e = (_qeval(qv, pu) + _qeval(qu, pu)) / max(self.A[v] + self.A[u], 1e-30)
        heapq.heappush(self.heap, (e, self.ver[v], self.ver[u], v, u))

    def seed(self):
        for v in range(len(self.P)):
            for u in self.ring(v):
                self.push(v, u)

    # --- one collapse -------------------------------------------------------------------------------------------
    def plan(self, v, u):
        k = self.kind(v)
        if k is None:
            self.stats["kind"] += 1
            return None
        fv, fu = self.vf[v], self.vf[u]
        shared = fv & fu
        if len(shared) != 2:
            self.stats["link"] += 1
            return None
        opp = set()
        for f in shared:
            for x in self.F[f]:
                if x != v and x != u:
                    opp.add(x)
        if (self.ring(v) & self.ring(u)) != opp or len(opp) != 2:
            self.stats["link"] += 1
            return None
        if k[0] == "m":
            f0 = next(iter(shared))
            wmap = {k[1]: self.FW[f0][self.F[f0].index(u)]}
        else:
            if u not in k[1]:
                self.stats["kind"] += 1
                return None
            (_, a1, b1), (_, a2, b2) = k[2][u]
            wmap = {a1: b1, a2: b2}
            # the seam straightens on both sides: v's wedge a sits between u's wedge and the other seam neighbor's
            s2 = next(x for x in k[1] if x != u)
            other = {wv: ws2 for _, wv, ws2 in k[2][s2]}
            sides = [(self.U[wmap[a]], self.U[a], self.U[other[a]]) for a in (a1, a2)]
        P, U = self.P, self.U
        mods = []
        for f in fv - shared:
            F, FW = list(self.F[f]), list(self.FW[f])
            i = F.index(v)
            n0 = _tri_n(P, F)
            F[i] = u
            FW[i] = wmap[FW[i]]
            n1 = _tri_n(P, F)
            l0, l1 = _norm(n0), _norm(n1)
            if l1 < 1e-14 or _dot(n0, n1) < self.normal_min * l0 * l1:
                self.stats["flip"] += 1
                return None
            if _quality(P, F) < self.quality_min:
                self.stats["quality"] += 1
                return None
            a0, a1_ = _uv_area(U, self.FW[f]), _uv_area(U, FW)
            if a0 * a1_ <= 0 or abs(a1_) < 1e-14:
                self.stats["uvflip"] += 1
                return None
            mods.append((f, F, FW))
        # a closed pocket (tetrahedron-like) would fold into two copies of one triangle: a non-manifold fin
        have = {frozenset(self.F[f]) for f in fu - shared}
        for f, F, FW in mods:
            s = frozenset(F)
            if s in have:
                self.stats["link"] += 1
                return None
            have.add(s)
        # every removed point (and v itself) must find its UV on the new faces, close to where it was
        on_seam = k[0] == "s"
        pts = [(self.PP[p], self.PU[p], self.PN[p], self.PT[p], p, self.PS[p]) for f in fv for p in self.fp[f]]
        pts += [(P[v], U[w], self.N[v], self.tolv2[v], None, on_seam) for w in wmap]
        uv2 = self.uvtol2
        assign = []
        for pos, uv, nrm, t2, pid, sp in pts:
            # an island's outline may move at most uv_tol at any original seam vertex along the chain being
            # straightened, outward (the triangles would sample the gutter) or inward
            if sp and on_seam:
                for a_uv, v_uv, b_uv in sides:
                    if min(_seg_d2(uv, a_uv, v_uv), _seg_d2(uv, v_uv, b_uv)) <= uv2 * 1.0001 + 1e-18 \
                            and _seg_d2(uv, a_uv, b_uv) > uv2:
                        self.stats["seam"] += 1
                        return None
            best, bb = None, None
            for f, F, FW in mods:
                bc = _bary(U, FW, uv)
                if bc is None:
                    continue
                m = min(bc)
                if bb is None or m > min(bb):
                    best, bb = (f, F), bc
                    if m >= -1e-9:
                        break
            if best is None:
                self.stats["swim"] += 1
                return None
            f, F = best
            if _tri_uv_d2(U, next(FW for g, _, FW in mods if g == f), uv, bb) > uv2:   # no new triangle holds its UV
                self.stats["uvout"] += 1
                return None
            bc = [max(x, 0.0) for x in bb]
            s = sum(bc)
            bc = [x / s for x in bc]
            q = [sum(bc[j] * P[F[j]][c] for j in range(3)) for c in range(3)]
            dq = (q[0] - pos[0], q[1] - pos[1], q[2] - pos[2])
            if _dot(dq, dq) > t2:
                self.stats["swim"] += 1
                return None
            if _dot(dq, nrm) < -self.inward:   # sinking in (toward the body, for an outer wall)
                self.stats["inward"] += 1
                return None
            assign.append((pid, pos, uv, nrm, t2, f, sp))
        return mods, shared, assign

    def apply(self, v, u, mods, shared, assign):
        for f in self.vf[v]:
            self.fp[f] = []
        for f, F, FW in mods:
            self.F[f], self.FW[f] = F, FW
        for f in shared:
            self.alive[f] = False
            for x in self.F[f]:
                self.vf[x].discard(f)
        self.vf[u] |= set(f for f, _, _ in mods)
        self.vf[v] = set()
        self.dead[v] = True
        self.nfaces -= 2
        for pid, pos, uv, nrm, t2, f, sp in assign:
            if pid is None:
                pid = len(self.PP)
                self.PP.append(pos)
                self.PU.append(uv)
                self.PN.append(nrm)
                self.PT.append(t2)
                self.PS.append(sp)
            self.fp[f].append(pid)
        self.Q[u] = [a + b for a, b in zip(self.Q[u], self.Q[v])]
        self.A[u] += self.A[v]
        self.stats["collapses"] += 1
        hit = self.ring(u) | {u}
        for x in hit:
            self.ver[x] += 1
        for x in hit:
            for y in self.ring(x):
                self.push(x, y)
                if y not in hit:
                    self.push(y, x)

    def run(self, min_faces=0, log_every=5.0):
        self.seed()
        t0 = last = time.time()
        while self.heap and self.nfaces > min_faces:
            e, sv, su, v, u = heapq.heappop(self.heap)
            if self.dead[v] or self.dead[u] or sv != self.ver[v] or su != self.ver[u]:
                self.stats["stale"] += 1
                continue
            r = self.plan(v, u)
            if r is None:
                continue
            self.apply(v, u, *r)
            if time.time() - last > log_every:
                last = time.time()
                print(f"  {self.stats['collapses']} collapses, {self.nfaces} faces, heap {len(self.heap)}, "
                      f"{last - t0:.0f}s", flush=True)
        return self

    def result(self):
        keep_f = [i for i, a in enumerate(self.alive) if a]
        used = sorted(set(v for i in keep_f for v in self.F[i]))
        remap = {o: i for i, o in enumerate(used)}
        T = np.array([[remap[v] for v in self.F[i]] for i in keep_f], np.int64)
        UV = np.array([[self.U[w] for w in self.FW[i]] for i in keep_f])
        P = np.array([self.P[v] for v in used])
        return P, T, UV, np.array(keep_f), np.array(used)


def weld(P, T, eps=1e-5):
    """The build's weld (from_fitting_blend: Blender's Merge by Distance at 0.01 mm) done here first, so the closed
    surface this tool guarantees survives it: vertices within eps become one (the lowest index), and triangles that
    lose a corner to it are dropped. Returns the new T and the mask of triangles kept."""
    from scipy.spatial import cKDTree
    pairs = cKDTree(P).query_pairs(eps, output_type="ndarray")
    rep = np.arange(len(P))
    if len(pairs):
        par = list(range(len(P)))

        def find(a):
            while par[a] != a:
                par[a] = par[par[a]]
                a = par[a]
            return a
        for a, b in pairs.tolist():
            ra, rb = find(a), find(b)
            if ra != rb:
                par[max(ra, rb)] = min(ra, rb)
        rep = np.array([find(i) for i in range(len(P))])
    T = rep[T]
    ok = (T[:, 0] != T[:, 1]) & (T[:, 1] != T[:, 2]) & (T[:, 0] != T[:, 2])
    return T, ok, int((rep != np.arange(len(P))).sum())


def orient(P, T):
    """Closed pieces wound inside out (negative volume: e.g. a mirrored copy whose faces weren't reversed): a mask of
    the triangles to reverse."""
    n = len(T)
    par = list(range(n))

    def find(a):
        while par[a] != a:
            par[a] = par[par[a]]
            a = par[a]
        return a
    first = {}
    for i, t in enumerate(T.tolist()):
        for j in range(3):
            e = (min(t[j], t[(j + 1) % 3]), max(t[j], t[(j + 1) % 3]))
            if e in first:
                par[find(i)] = find(first[e])
            else:
                first[e] = i
    root = np.array([find(i) for i in range(n)])
    vol = np.einsum("ij,ij->i", P[T[:, 0]], np.cross(P[T[:, 1]], P[T[:, 2]])) / 6
    out = np.zeros(n, bool)
    for r in np.unique(root):
        m = root == r
        if vol[m].sum() < 0:
            out[m] = True
    return out


def fins(T):
    """Pairs of triangles on the same three vertices wound opposite ways (a vertex with two edges folded between two
    quads, triangulated onto each other): both of each pair, as a mask."""
    from collections import defaultdict
    by = defaultdict(list)
    for i, t in enumerate(T.tolist()):
        by[frozenset(t)].append(i)
    out = np.zeros(len(T), bool)
    for ids in by.values():
        if len(ids) == 2:
            a, b = T[ids[0]].tolist(), T[ids[1]].tolist()
            k = b.index(a[0])
            if [b[k], b[(k + 2) % 3], b[(k + 1) % 3]] == a:   # same cycle backwards
                out[ids] = True
    return out


def pockets(T, max_faces=64):
    """Small closed bubbles stuck onto the surface along a shared edge (e.g. four triangles of a folded n-gon closing
    into a tetrahedron on an edge the surface also uses): split the triangles into pieces across edges that exactly
    two triangles share, and mark each piece of at most max_faces triangles that is closed on its own and touches an
    edge with more than two triangles."""
    from collections import defaultdict
    edges = defaultdict(list)
    for i, t in enumerate(T.tolist()):
        for j in range(3):
            a, b = t[j], t[(j + 1) % 3]
            edges[(min(a, b), max(a, b))].append(i)
    comp = -np.ones(len(T), np.int64)
    out = np.zeros(len(T), bool)
    tl = T.tolist()
    c = 0
    for s in range(len(T)):
        if comp[s] >= 0:
            continue
        stack, mem, touches = [s], [s], False
        comp[s] = c
        while stack:
            i = stack.pop()
            t = tl[i]
            for j in range(3):
                e = (min(t[j], t[(j + 1) % 3]), max(t[j], t[(j + 1) % 3]))
                fs = edges[e]
                if len(fs) != 2:
                    touches = True
                    continue
                for g in fs:
                    if comp[g] < 0:
                        comp[g] = c
                        stack.append(g)
                        mem.append(g)
            if len(mem) > max_faces:
                break
        if touches and len(mem) <= max_faces and not stack:
            from collections import Counter
            own = Counter()
            for i in mem:
                t = tl[i]
                for j in range(3):
                    own[(min(t[j], t[(j + 1) % 3]), max(t[j], t[(j + 1) % 3]))] += 1
            if all(v == 2 for v in own.values()):
                out[mem] = True
        c += 1
    return out


def edge_check(T):
    """(open edges, edges with more than two triangles, edges walked the same way by both triangles, doubled triangles)"""
    from collections import Counter
    und = Counter()
    dirs = Counter()
    for t in T.tolist():
        for i in range(3):
            a, b = t[i], t[(i + 1) % 3]
            und[(min(a, b), max(a, b))] += 1
            dirs[(a, b)] += 1
    tri = Counter(frozenset(t) for t in T.tolist())
    return (sum(1 for c in und.values() if c == 1), sum(1 for c in und.values() if c > 2),
            sum(1 for c in dirs.values() if c > 1), sum(c - 1 for c in tri.values() if c > 1))


def seam_split_count(T, UV):
    key = np.round(UV.reshape(-1, 2) * (1 << 22)).astype(np.int64)
    return len(np.unique(np.column_stack([T.reshape(-1), key]), axis=0))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("src")
    ap.add_argument("dst")
    ap.add_argument("--tol", type=float, default=0.001, help="max shape / texture error of any removed vertex (m)")
    ap.add_argument("--min-ratio", type=float, default=0.0, help="stop at this fraction of the triangles")
    ap.add_argument("--normal", type=float, default=0.5, help="min cosine between a triangle's old and new normal")
    ap.add_argument("--inward", type=float, default=0.0005,
                    help="max sinking of the surface against its outward normal (m): keeps the body from poking through")
    ap.add_argument("--texels", type=int, default=2048, help="texture size (for --seam-px)")
    ap.add_argument("--seam-px", type=float, default=0.5,
                    help="how far (texels) an island outline may move where a seam straightens: 0.5 for a tight atlas "
                         "whose gutter holds other islands' colors, more where the texture's padding repeats the "
                         "island's edge (measure it: README 'Slimming')")
    ap.add_argument("--lock-group", type=int, default=-1, help="vertex group index whose vertices (weight > 0.5) stay")
    a = ap.parse_args()
    d = dict(np.load(a.src))
    T, ok, merged = weld(d["P"], d["T"])
    if merged or not ok.all():
        d["T"] = T
        for k in ("T", "UV", "MI", "SM"):
            if k in d:
                d[k] = d[k][ok]
        print(f"  welded {merged} vertices within 0.01 mm of another (as the build does), "
              f"{int((~ok).sum())} triangles dropped")
    fin = fins(d["T"])
    if fin.any():   # repair first: a folded pair of triangles is a fin, not surface
        for k in ("T", "UV", "MI", "SM"):
            if k in d:
                d[k] = d[k][~fin]
        print(f"  removed {int(fin.sum()) // 2} folded triangle pairs (fins)")
    pk = pockets(d["T"])
    if pk.any():
        for k in ("T", "UV", "MI", "SM"):
            if k in d:
                d[k] = d[k][~pk]
        print(f"  removed {int(pk.sum())} triangles of closed pockets stuck on a shared edge")
    inv = orient(d["P"], d["T"])
    if inv.any():
        d["T"][inv] = d["T"][inv][:, ::-1]
        d["UV"][inv] = d["UV"][inv][:, ::-1]
        print(f"  turned {int(inv.sum())} inside-out triangles the right way out")
    lock = None
    if a.lock_group >= 0:
        lock = d["G"][a.lock_group] > 0.5
    t0 = time.time()
    dec = Decimator(d["P"], d["T"], d["UV"], a.tol, normal_min=a.normal, lock=lock, inward=a.inward, tolv=d.get("TOLV"),
                    uv_tol=a.seam_px / a.texels, mi=d.get("MI"))
    dec.run(min_faces=int(len(d["T"]) * a.min_ratio))
    P, T, UV, keep_f, keep_v = dec.result()
    out = dict(P=P, T=T, UV=UV, KEEP=keep_v)
    for k in ("MI", "SM"):
        if k in d:
            out[k] = d[k][keep_f]
    if "G" in d:
        out["G"] = d["G"][:, keep_v]
    e0, e1 = edge_check(d["T"]), edge_check(T)
    if e1 != e0 or any(e1):
        raise SystemExit(f"{a.src}: not a clean closed surface (open, non-manifold, same-way edges, doubled "
                         f"triangles): {e0} before, {e1} after")
    np.savez(a.dst, **out)
    s0, s1 = seam_split_count(d["T"], d["UV"]), seam_split_count(T, UV)
    print(f"DECIMATED {a.src}: verts {len(d['P'])} -> {len(P)}, tris {len(d['T'])} -> {len(T)}, "
          f"game verts (seam-split) {s0} -> {s1} ({s1 / s0:.0%}), {time.time() - t0:.0f}s")
    print("  stats", dec.stats)


if __name__ == "__main__":
    main()
