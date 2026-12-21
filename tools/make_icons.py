"""Item icons for a clothing pack, rendered from the pack's fitting.blend (the user's fitted pieces, their textures).

    bash: "$BLENDER" -b <pack>/fitting.blend --factory-startup -P tools/make_icons.py -- <pack folder> [Item ...]
          python tools/make_icons.py <pack folder>          (then: 160 px icons + a contact sheet)

Blender step: one 480 px render per item into <pack>/build/icons/<game_item>.png (Workbench, studio light, texture
colors, transparent background, orthographic). Python step: <pack>/UIAtlases/ItemIconAtlas/<game_item>.png at 160 px
(the size vanilla's armor icons use) and <pack>/icons_sheet.png.

Camera per item: pack.json "icon": [yaw, pitch, side, roll] (degrees; yaw 0 = from the front, the fitting frame faces
-Y; side +1 / -1 keeps only that half of a pair (one glove, one boot), 0 = all). Defaults per kind below are the
angles the SWAT icons were picked from.
"""
import json
import math
import os
import sys

DEFAULT_VIEW = {"head": (-35, 15, 0, 0), "outfit": (-20, 5, 0, 0), "shirt": (-20, 5, 0, 0), "pants": (-20, 5, 0, 0),
                "hands": (-90, 40, 1, 155), "feet": (-90, 10, -1, 0)}


def pack_items(pack):
    d = json.load(open(os.path.join(pack, "pack.json"), encoding="utf-8"))
    return {it["id"]: it for it in d["items"]}


def render(pack, only):
    import bmesh
    import bpy
    import numpy as np
    from mathutils import Matrix, Vector
    out = os.path.join(pack, "build", "icons")
    os.makedirs(out, exist_ok=True)
    sc = bpy.context.scene
    sc.render.engine = "BLENDER_WORKBENCH"
    sc.display.shading.light = "STUDIO"
    sc.display.shading.color_type = "TEXTURE"
    sc.display.shading.show_cavity = True
    sc.render.film_transparent = True
    sc.render.resolution_x = sc.render.resolution_y = 480
    sc.view_settings.view_transform = "Standard"
    cam = bpy.data.objects.new("vc_icon_cam", bpy.data.cameras.new("vc_icon_cam"))
    sc.collection.objects.link(cam)
    sc.camera = cam
    cam.data.type = "ORTHO"
    # every collection into the view layer the file opens on, in memory only (the file isn't saved): an object in an
    # unticked collection doesn't render and has a stale world matrix (a pack's fitting.blend may open on a view layer
    # with "Clothing Male" unticked, as the Ghillie one does)
    def include(lc):
        lc.exclude = False
        for c in lc.children:
            include(c)
    for lc in bpy.context.view_layer.layer_collection.children:
        include(lc)
    bpy.context.view_layer.update()
    visible = set(o.name for o in bpy.context.view_layer.objects)
    shown = {o.name for o in bpy.data.objects if not o.hide_render}     # before the loop hides all but one item
    # Workbench's texture colors come from the material's ACTIVE image node: make it the base color's
    for m in bpy.data.materials:
        if m.node_tree:
            for l in m.node_tree.links:
                if l.to_socket.name == "Base Color" and l.from_node.type == "TEX_IMAGE":
                    m.node_tree.nodes.active = l.from_node
    its = pack_items(pack)
    for item, it in its.items():
        if only and item not in only or it.get("merge_into"):   # merged into an outfit: no item, no icon of its own
            continue
        # items merged into this one's prefab (pack.json "merge_into": pants, a shared shirt) are drawn with it
        merged = [bpy.data.objects.get(k) for k, x in its.items()
                  if item in ([x["merge_into"]] if isinstance(x.get("merge_into"), str) else x.get("merge_into") or [])]
        merged = [o for o in merged if o is not None and o.name in visible]
        ob = bpy.data.objects.get(item)
        if ob is None or ob.name not in visible:
            print(f"!! {item}: no object of that name in the fitting file's active view layer, skipped")
            continue
        yaw, pitch, side, roll = it.get("icon") or DEFAULT_VIEW[it["kind"]]
        # a ghillie piece's strand cards (tools/jute_cards.py) are part of its look: the male's, next to the garment
        jute = bpy.data.objects.get(item + "_Jute")
        jute = jute if jute is not None and jute.name in visible and jute.name in shown else None
        for o in bpy.data.objects:
            o.hide_render = o.name != item and o is not jute and o not in merged
        me = ob.data.copy()          # a copy: the side cut must not touch a mesh other objects share
        ob.data = me
        if side:
            bm = bmesh.new(); bm.from_mesh(me)
            bmesh.ops.delete(bm, geom=[v for v in bm.verts if (ob.matrix_world @ v.co).x * side < 0], context="VERTS")
            bm.to_mesh(me); bm.free()
        G = np.array([(ob.matrix_world @ v.co)[:] for v in me.vertices])
        if jute is not None:            # frame the strands too (they hang past hems and cuffs)
            G = np.vstack([G, [(jute.matrix_world @ v.co)[:] for v in jute.data.vertices]])
        for o in merged:
            G = np.vstack([G, [(o.matrix_world @ v.co)[:] for v in o.data.vertices]])
        c = (G.min(0) + G.max(0)) / 2
        y, p = math.radians(yaw), math.radians(pitch)
        d = Vector((-math.sin(y) * math.cos(p), -math.cos(y) * math.cos(p), math.sin(p)))
        cam.location = Vector(c) + d * 5
        rot = (-d).to_track_quat("-Z", "Y") @ Matrix.Rotation(math.radians(roll), 4, "Z").to_quaternion()
        cam.rotation_euler = rot.to_euler()
        R = np.array(cam.rotation_euler.to_matrix())
        P = (G - c) @ R
        cam.data.ortho_scale = float(max(np.ptp(P[:, 0]), np.ptp(P[:, 1]))) * 1.08
        cam.data.shift_x = float((P[:, 0].min() + P[:, 0].max()) / 2) / cam.data.ortho_scale
        cam.data.shift_y = float((P[:, 1].min() + P[:, 1].max()) / 2) / cam.data.ortho_scale
        sc.render.filepath = os.path.join(out, f"{it['game_item']}.png")
        bpy.ops.render.render(write_still=True)
        print(f"icon {item}: {sc.render.filepath}")


def finish(pack):
    from PIL import Image
    src = os.path.join(pack, "build", "icons")
    dst = os.path.join(pack, "UIAtlases", "ItemIconAtlas")
    os.makedirs(dst, exist_ok=True)
    names = [it["game_item"] for it in pack_items(pack).values() if not it.get("merge_into")]
    fs = [n for n in names if os.path.exists(os.path.join(src, n + ".png"))]
    sheet = Image.new("RGBA", (160 * max(1, len(fs)), 160), (60, 60, 60, 255))
    for i, n in enumerate(fs):
        im = Image.open(os.path.join(src, n + ".png")).convert("RGBA").resize((160, 160), Image.LANCZOS)
        im.save(os.path.join(dst, n + ".png"))
        sheet.alpha_composite(im, (i * 160, 0))
        print(f"{n}.png 160 px")
    sheet.convert("RGB").save(os.path.join(pack, "icons_sheet.png"))
    missing = sorted(set(names) - set(fs))
    if missing:
        print("!! no render for", missing)


if __name__ == "__main__":
    if "--" in sys.argv:            # inside Blender
        a = sys.argv[sys.argv.index("--") + 1:]
        render(os.path.abspath(a[0]), a[1:])
    else:
        finish(os.path.abspath(sys.argv[1]))
