"""Repair spots where a closed garment's inner wall pokes out through its outer wall.

blender -b <fitting.blend> -P tools/shell_repair.py -- <out.blend> <object>=<male|female> ... [--dry]

For TWO-SIDED garments (pack_unity's default inward copy) only. Where a closed shell's walls cross the wrong way
round, the inner wall (normals toward the body) lies outside the outer wall, and the thin lens between them has
winding number -1. Drawn two-sided, the inner wall's inward copy shows there. Drawn single-sided (pack.json
"single_sided"), culling it reveals the outer wall behind, which is already right: a closed, outward-wound mesh
never shows the background. So don't run this on single-sided garments. Typical cause: a shape carried over from
another fit.

Found by the winding number just in front of every vertex (0 is right; -1 is a spot). Fixed by moving only
inner-wall vertices (normal against the normal of the nearest body skin, vc_blender.load_body) along their own
normal to GAP behind the outer wall, feathered onto inner-wall neighbors, and repeated until no spot is left. The outer
surface, the UVs and the topology stay as they are; the inner wall is never seen from outside. Deeper crossings than
MAX_PUSH are left alone and reported. --dry only reports.
"""
import bpy, sys, os
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vc_blender as vb

EPS = 0.0005       # query point in front of the vertex (m)
GAP = 0.001        # the inner wall ends up this far behind the outer one
MAX_PUSH = 0.02    # deeper crossings are reported, not moved
ROUNDS = 8
DIRS = [Vector(d).normalized() for d in ((0.31, 0.47, 0.83), (-0.62, 0.22, -0.75), (0.53, -0.81, 0.24))]


def garment_bvh(o):
    me = o.data
    me.calc_loop_triangles()
    V = [o.matrix_world @ v.co for v in me.vertices]
    return BVHTree.FromPolygons(V, [tuple(t.vertices) for t in me.loop_triangles], all_triangles=True), V


def winding(bvh, p):
    """Generalized winding number at p by signed ray crossings (median of three directions)."""
    votes = []
    for d in DIRS:
        w, o = 0, p
        for _ in range(400):
            loc, n, i, dist = bvh.ray_cast(o, d)
            if loc is None:
                break
            w += 1 if n.dot(d) > 0 else -1     # leaving through a front face: p was inside that layer
            o = loc + d * 1e-6
        votes.append(w)
    return sorted(votes)[1]


def spots(o, bvh, V):
    me = o.data
    N = [(o.matrix_world.to_3x3() @ v.normal).normalized() for v in me.vertices]
    bad = [i for i, (v, n) in enumerate(zip(V, N)) if winding(bvh, v + n * EPS) < 0]
    return bad, N


def neighbors(me):
    nb = [set() for _ in me.vertices]
    for e in me.edges:
        a, b = e.vertices
        nb[a].add(b)
        nb[b].add(a)
    return nb


def repair(o, body, dry=False):
    me = o.data
    nb = neighbors(me)
    report = []
    for rnd in range(ROUNDS + 1):
        me.update()
        bvh, V = garment_bvh(o)
        bad, N = spots(o, bvh, V)
        report.append(len(bad))
        if not bad or dry or rnd == ROUNDS:
            break
        inner = {}
        for i in bad:
            loc, nbody, _, _ = body.find_nearest(V[i])
            if loc is not None and N[i].dot(nbody) < 0:      # faces the body: inner wall
                inner[i] = N[i]
        D = {}
        deep = 0
        for i, n in inner.items():
            o_, t = V[i] + n * 1e-5, None
            for _ in range(50):
                loc, nh, _, dist = bvh.ray_cast(o_, n, MAX_PUSH + 0.01)
                if loc is None:
                    break
                if nh.dot(n) < 0:                         # the outer wall, seen from the lens
                    t = (loc - V[i]).length
                    break
                o_ = loc + n * 1e-6
            if t is None or t > MAX_PUSH:
                deep += 1
                continue
            D[i] = n * (t + GAP)
        # feather two rings onto inner-wall neighbors, half each ring, so no single vertex spikes in
        ring = dict(D)
        for _ in range(2):
            nxt = {}
            for i, d in ring.items():
                for j in nb[i]:
                    if j in D or j in nxt:
                        continue
                    loc, nbody, _, _ = body.find_nearest(V[j])
                    if loc is not None and N[j].dot(nbody) < 0:
                        nxt[j] = d * 0.5
            D.update(nxt)
            ring = nxt
        if not D:
            break
        inv = o.matrix_world.inverted()
        for i, d in D.items():
            me.vertices[i].co = inv @ (V[i] + d)
        print(f"  {o.name} round {rnd + 1}: {len(bad)} spot vertices, {len(inner)} on the inner wall, "
              f"moved {len(D)} (feathered), {deep} too deep / no outer wall found")
    return report


def main():
    a = sys.argv[sys.argv.index("--") + 1:]
    dry = "--dry" in a
    a = [x for x in a if x != "--dry"]
    out, jobs = a[0], [x.split("=") for x in a[1:]]
    bodies = {}
    for name, sex in jobs:
        if sex not in bodies:
            before = set(bpy.data.objects)
            parts, _, _ = vb.load_body(sex, head="env")
            V, T = [], []
            for p in parts.values():
                me = p.data
                me.calc_loop_triangles()
                base = len(V)
                V += [p.matrix_world @ v.co for v in me.vertices]
                T += [tuple(base + k for k in t.vertices) for t in me.loop_triangles]
            bodies[sex] = BVHTree.FromPolygons(V, T, all_triangles=True)
            for ob in set(bpy.data.objects) - before:       # not saved with the garments
                bpy.data.objects.remove(ob, do_unlink=True)
        o = bpy.data.objects[name]
        r = repair(o, bodies[sex], dry)
        print(f"SHELL {name}: spot vertices per round {r}{' (dry run)' if dry else ''}")
    if not dry:
        bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(out), copy=True)
        print("SAVED", out)


main()
