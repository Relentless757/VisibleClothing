"""Pull the PBR maps out of a Tripo GLB into a folder in the layout tools/prep_textures.py reads.

python tools/glb_textures.py <model.glb> <out folder>

A Tripo GLB carries base color, normal and a glTF metallicRoughness map (G = roughness, B = metallic, linear).
Written as <stem>_basecolor.<ext>, <stem>_normal.<ext>, <stem>_roughness.png and <stem>_metallic.png. glTF normal
maps are OpenGL (+Y), the same as Unity's, so they are copied as they are.
Plain Python: used by vc_pack.texture_dir() whenever an item's model is a .glb.
"""
import io
import json
import os
import struct
import sys

from PIL import Image


def read_glb(path):
    b = open(path, "rb").read()
    assert b[:4] == b"glTF", f"{path}: not a GLB"
    off, js, binc = 12, None, None
    while off < len(b):
        n, kind = struct.unpack("<I4s", b[off:off + 8])
        chunk = b[off + 8:off + 8 + n]
        if kind == b"JSON":
            js = json.loads(chunk)
        elif kind == b"BIN\x00":
            binc = chunk
        off += 8 + n
    return js, binc


def image_bytes(js, binc, index):
    img = js["images"][index]
    bv = js["bufferViews"][img["bufferView"]]
    start = bv.get("byteOffset", 0)
    return binc[start:start + bv["byteLength"]], img.get("mimeType", "image/png")


def extract(glb, out_dir):
    """Write the maps; returns the list of files written."""
    js, binc = read_glb(glb)
    stem = os.path.splitext(os.path.basename(glb))[0]
    os.makedirs(out_dir, exist_ok=True)
    mats = js.get("materials") or []
    assert mats, f"{glb}: no material"
    m = mats[0]
    pbr = m.get("pbrMetallicRoughness", {})
    tex_img = lambda t: js["textures"][t["index"]]["source"]
    written = []

    def save_raw(t, suffix):
        data, mime = image_bytes(js, binc, tex_img(t))
        ext = ".jpg" if "jpeg" in mime else ".png"
        p = os.path.join(out_dir, f"{stem}_{suffix}{ext}")
        open(p, "wb").write(data)
        written.append(p)

    if "baseColorTexture" in pbr:
        fac = pbr.get("baseColorFactor", [1, 1, 1, 1])[:3]
        if any(abs(f - 1.0) > 1e-4 for f in fac):
            # the factor multiplies the map (glTF; Blender's import shows it so): bake it in, or the albedo ships
            # brighter than authored (Tripo writes 0.8 on some models)
            data, _ = image_bytes(js, binc, tex_img(pbr["baseColorTexture"]))
            im = Image.open(io.BytesIO(data)).convert("RGB")
            im = Image.merge("RGB", [ch.point(lambda v, f=f: min(255, int(v * f + 0.5))) for ch, f in zip(im.split(), fac)])
            p = os.path.join(out_dir, f"{stem}_basecolor.png")
            im.save(p)
            written.append(p)
        else:
            save_raw(pbr["baseColorTexture"], "basecolor")
    if "normalTexture" in m:
        save_raw(m["normalTexture"], "normal")
    if "metallicRoughnessTexture" in pbr:
        data, _ = image_bytes(js, binc, tex_img(pbr["metallicRoughnessTexture"]))
        im = Image.open(io.BytesIO(data)).convert("RGB")
        r, g, b = im.split()
        rf, mf = pbr.get("roughnessFactor", 1.0), pbr.get("metallicFactor", 1.0)
        g = g.point(lambda v: min(255, int(v * rf + 0.5))) if rf != 1.0 else g
        b = b.point(lambda v: min(255, int(v * mf + 0.5))) if mf != 1.0 else b
        for ch, name in ((g, "roughness"), (b, "metallic")):
            p = os.path.join(out_dir, f"{stem}_{name}.png")
            ch.save(p)
            written.append(p)
    return written


def ensure(glb, out_dir):
    """Extract once; again only when the GLB is newer than what was extracted."""
    marker = os.path.join(out_dir, ".from_glb")
    if os.path.exists(marker) and os.path.getmtime(marker) >= max(os.path.getmtime(glb), os.path.getmtime(__file__)):
        return out_dir
    if os.path.isdir(out_dir):   # re-extract from scratch (a map's format may change, e.g. .jpg -> baked .png)
        for f in os.listdir(out_dir):
            os.remove(os.path.join(out_dir, f))
    extract(glb, out_dir)
    open(marker, "w").write(os.path.abspath(glb))
    return out_dir


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    for p in extract(sys.argv[1], sys.argv[2]):
        print(p)
