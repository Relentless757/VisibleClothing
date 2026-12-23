"""Collect each item's Tripo PBR maps from `7D2D Clothing models/<Item>.fbm/` and write what Unity's Standard
game's character shader (Game/Character) wants into _work/out/:
    <Item>.png       albedo (source size, at most 4096)
    <Item>_n.png     normal map (same size, OpenGL / +Y like Unity)
    <Item>_rmoe.png  R = roughness, G = metallic, B = occlusion (an <Item>_occlusion map if the folder has one,
                     else 1), A = emission (0)  (half that; low-frequency data)
The size each map is built at in the bundle is set per item by tools/pack_unity.py (TEX_SIZE): like vanilla gear,
outfits 4096 and head / hands / feet 2048, roughness-metallic at half.
                     -- the same packing as vanilla gear's _RMOE maps

python tools/prep_textures.py [Item ...]

Tripo names the maps inconsistently between exports, so they are found by pattern:
  albedo : *_basecolor*  | tripo_rgb_*    | tripo_image_*_0_0*
  normal : *_normal*     | tripo_normal_* | tripo_image_*_0_3*
  rough  : *_roughness*      metal : *_metallic*      opacity : *_opacity* (optional: see-through texels' alpha)
A metallic map that is mostly bright is a bad export for cloth (it would make wool look like chrome): zeroed.

Per-item options (OVERRIDE below, or the item's entry in a pack's pack.json):
  rough_min  roughness floor (default 0.7)          no_metal  zero the metallic map
  metal_ok   keep a mostly metal map (a hard piece baked in Blender)
  grain      surface grain, see tools/surface_grain.py: {"mm", "strength", "rough_floor"}
  upscale    target size (e.g. 4096) for an albedo / normal map smaller than that: AI-upscaled with
             tools/ai_upscale.py (4x-UltraSharp under ComfyUI's Python on this machine; VC_UPSCALE_PY and
             VC_UPSCALE_MODEL override the paths). Results are cached in <out>/../upscaled by source + script md5, model and size.
             Tripo's whole-outfit maps are 2048: about 1000 px/m on the body, vanilla body gear is 1750-2650.

Material map (pack items): <pack>/materials/<Item>_material.png (tools/material_map.py) sets, per texel, the material's
roughness and metallic (Tripo's own roughness only varies it a little within the material), an albedo gain (metal), and
how much fabric grain it gets (none on plastic or metal). "glass" texels also get <Item>_glass.png: an RGBA albedo
for the see-through submesh pack_unity splits off.
"""
import os, sys, glob, re, hashlib, subprocess
import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vc_pack
import material_map
ROOT = vc_pack.ROOT
MODELS = vc_pack.MODELS          # base mod or the selected clothing pack (VC_PACK)
OUT = vc_pack.OUT
PATS = {
    "albedo": [r"_basecolor", r"^tripo_rgb_", r"^tripo_image_.*_0_0"],
    "normal": [r"_normal", r"^tripo_normal_", r"^tripo_image_.*_0_3"],
    "rough": [r"_roughness"],
    "metal": [r"_metallic"],
    "opacity": [r"_opacity"],
    "occlusion": [r"_occlusion"],
}


# per item: Tripo sometimes bakes a glossy / metal-speckled map onto plain fabric (the T2 beanie shone in game)
OVERRIDE = {
    "ClothingHeadT1": dict(rough_min=0.85, no_metal=True),   # knit hats / balaclava: wool, no metal
    "ClothingHeadT2": dict(rough_min=0.85, no_metal=True),
    "ClothingHeadT3": dict(rough_min=0.85, no_metal=True),
    # flat color + an almost empty normal map: read as plastic in game -> surface grain (tools/surface_grain.py)
    "ClothingHandsT3": dict(grain=dict(mm=1.2, strength=1.0)),
}


def find(folder):
    files = os.listdir(folder)
    got = {}
    for k, pats in PATS.items():
        for pat in pats:
            hit = [f for f in files if re.search(pat, f, re.I)]
            if hit:
                got[k] = os.path.join(folder, sorted(hit)[0])
                break
    return got


MAX_SIZE = 4096
HERE = os.path.dirname(os.path.abspath(__file__))
UPSCALE_PY = os.environ.get("VC_UPSCALE_PY",
                            r"F:\Game Related Programs\Creation Stuff\ComfyUI\ComfyUI\.venv\Scripts\python.exe")
UPSCALE_MODEL = os.environ.get("VC_UPSCALE_MODEL", r"F:\Game Related Programs\Creation Stuff\ComfyUI\ComfyUI\models"
                               r"\upscale_models\4x-UltraSharp.safetensors")


def ai_upscaled(src, size, normal=False):
    """src AI-upscaled to size x size (cached). A normal map is renormalized afterwards."""
    for p in (UPSCALE_PY, UPSCALE_MODEL):
        if not os.path.exists(p):
            sys.exit(f"upscale asked for {os.path.basename(src)} but {p} is missing (set VC_UPSCALE_PY / VC_UPSCALE_MODEL)")
    # the key covers the source, the upscaler script (tiling, precision) and the model, so a change to either re-runs it
    tag = hashlib.md5(open(src, "rb").read() + open(os.path.join(HERE, "ai_upscale.py"), "rb").read()).hexdigest()[:12]
    model = os.path.splitext(os.path.basename(UPSCALE_MODEL))[0]
    cache = os.path.join(os.path.dirname(os.path.abspath(OUT)), "upscaled")
    os.makedirs(cache, exist_ok=True)
    dst = os.path.join(cache, f"{os.path.splitext(os.path.basename(src))[0]}_{tag}_{model}_{size}.png")
    if not os.path.exists(dst):
        tmp = dst[:-4] + ".tmp.png"
        subprocess.run([UPSCALE_PY, "-I", os.path.join(HERE, "ai_upscale.py"), UPSCALE_MODEL, src, tmp, str(size)], check=True)
        os.replace(tmp, dst)
    im = Image.open(dst).convert("RGB")
    if normal:
        n = np.asarray(im, np.float32) / 127.5 - 1
        n /= np.maximum(np.linalg.norm(n, axis=2, keepdims=True), 1e-6)
        im = Image.fromarray(((n + 1) * 127.5 + 0.5).clip(0, 255).astype(np.uint8))
    return im


def load(p, mode, size=None):
    """size None: the source size, capped at MAX_SIZE."""
    im = Image.open(p).convert(mode)
    size = size or min(max(im.size), MAX_SIZE)
    return im.resize((size, size), Image.LANCZOS) if im.size != (size, size) else im


def glass_texture(alb, sel, opacity=None):
    """RGBA albedo for see-through texels: a faint cool tint that keeps the model's scuffs and edges (where Tripo's
    albedo is brighter or darker than the clear middle) a bit more opaque. With an opacity map (0-1, e.g. the RIOT
    visor's scuff mask) its value is the alpha instead, kept between 0.10 and 0.65 (never invisible, never solid)."""
    A = np.asarray(alb, np.float32) / 255
    lum = A @ np.array([0.299, 0.587, 0.114], np.float32)
    med = np.median(lum[sel])
    dirt = np.abs(lum - med)
    rgb = 0.35 * A + 0.65 * np.array([0.80, 0.86, 0.90], np.float32)
    if opacity is not None:
        a = np.clip(np.asarray(opacity, np.float32) / 255, 0.10, 0.65)
    else:
        a = np.clip(0.14 + 1.6 * dirt, 0.14, 0.55)
    out = np.dstack([rgb, a])
    out[~sel] = (0.8, 0.86, 0.9, 0.14)
    return Image.fromarray((out * 255 + 0.5).clip(0, 255).astype(np.uint8), "RGBA")


def prep(item):
    if vc_pack.texture_item(item) != item:
        print(f"{item}: drawn with {vc_pack.texture_item(item)}'s texture (texture_from)"); return
    folder = vc_pack.texture_dir(item)
    m = find(folder) if folder else {}
    o = dict(OVERRIDE.get(item, {}), **{k_: v for k_, v in ((vc_pack.items() or {}).get(item) or {}).items()
                                         if k_ in ("rough_min", "no_metal", "metal_ok", "grain", "upscale")})
    up = int(o.get("upscale") or 0)
    note = []
    size = None
    mat_png = material_map.map_path(vc_pack.PACK_DIR, item) if vc_pack.PACK_DIR else None
    mat_png = mat_png if mat_png and os.path.exists(mat_png) else None
    glass_png = os.path.join(OUT, f"{item}_glass.png")
    if os.path.exists(glass_png):
        os.remove(glass_png)
    if "albedo" in m:
        if up and max(Image.open(m["albedo"]).size) < up:
            alb = ai_upscaled(m["albedo"], up)
            note.append(f"AI upscale {Image.open(m['albedo']).size[0]} -> {up}")
        else:
            alb = load(m["albedo"], "RGB")
        size = alb.size[0]
        if mat_png:
            ids_a = material_map.load_ids(mat_png, size)
            gain = np.array([material_map.PALETTE[n][4] for n in material_map.NAMES] + [1.0], np.float32)[ids_a]
            if (gain != 1).any():
                alb = Image.fromarray((np.asarray(alb, np.float32) * gain[..., None]).clip(0, 255).astype(np.uint8))
            gi = material_map.NAMES.index("glass")
            if (ids_a == gi).any():
                op = load(m["opacity"], "L", size) if "opacity" in m else None
                if ((vc_pack.items() or {}).get(item) or {}).get("glass_as_painted") and op is not None:
                    Image.merge("RGBA", (*alb.split(), op.point(lambda x: min(max(x, 25), 217)))).save(glass_png)   # smoked glass
                else:
                    glass_texture(alb, ids_a == gi, op).save(glass_png)
                note.append("glass" + (" (opacity map)" if op is not None else ""))
        alb.save(os.path.join(OUT, f"{item}.png"))
    elif os.path.exists(os.path.join(OUT, f"{item}.png")):
        print(f"{item}: no PBR maps ({folder or 'no texture folder'}); keeping the fitting file's albedo, matte default")
    else:
        print(f"{item}: no albedo found ({folder or 'no texture folder'})"); return
    if "normal" in m:
        if up and size == up and max(Image.open(m["normal"]).size) < up:
            ai_upscaled(m["normal"], up, normal=True).save(os.path.join(OUT, f"{item}_n.png")); note.append("normal (AI upscale)")
        else:
            load(m["normal"], "RGB", size).save(os.path.join(OUT, f"{item}_n.png")); note.append("normal")
    elif os.path.exists(os.path.join(OUT, f"{item}_n.png")):
        os.remove(os.path.join(OUT, f"{item}_n.png"))
    S = max(1024, (size or 2048) // 2)
    rough = np.asarray(load(m["rough"], "L", S), np.float32) / 255 if "rough" in m else np.full((S, S), 0.8, np.float32)
    metal = np.asarray(load(m["metal"], "L", S), np.float32) / 255 if "metal" in m else np.zeros((S, S), np.float32)
    if o.get("no_metal"):
        metal[:] = 0
    if metal.mean() > 0.25 and not o.get("metal_ok"):
        note.append(f"metallic ignored (mean {metal.mean():.2f})")
        metal[:] = 0
    ids_s = material_map.load_ids(mat_png, S) if mat_png else None
    floor = np.maximum(rough, o.get("rough_min", 0.7))   # cloth/leather is never glossy; some Tripo roughness maps are
    if ids_s is None:
        rough = floor
    else:
        # each material's own roughness / metallic; Tripo's roughness only adds a little variation inside it
        r0 = rough.copy()
        rough = np.where(ids_s < 0, floor, rough)
        for i, n in enumerate(material_map.NAMES):
            sel = ids_s == i
            if not sel.any():
                continue
            # glass draws with its own see-through material: the opaque texture's glass texels are only sampled by
            # the rim triangles next to it, so give them plastic's sheen instead of a mirror (0.04) speck
            _, rc, mc, _, _ = material_map.PALETTE["plastic" if n == "glass" else n]
            var = 0.0 if n in ("glass", "lens") else 0.12
            rough[sel] = np.clip(rc + 0.5 * (r0[sel] - np.median(r0[sel])), rc - var, rc + var)
            metal[sel] = mc
        rough = rough.clip(0.02, 1)
        cov = {n: (ids_s == i).mean() for i, n in enumerate(material_map.NAMES) if (ids_s == i).any()}
        note.append("materials " + " ".join(f"{n} {v * 100:.0f}%" for n, v in sorted(cov.items(), key=lambda kv: -kv[1])))
    rmoe = np.zeros((S, S, 4), np.uint8)
    rmoe[..., 0] = (rough * 255).astype(np.uint8)
    rmoe[..., 1] = (metal * 255).astype(np.uint8)
    rmoe[..., 2] = np.asarray(load(m["occlusion"], "L", S)) if "occlusion" in m else 255
    Image.fromarray(rmoe, "RGBA").save(os.path.join(OUT, f"{item}_rmoe.png"))
    old_ms = os.path.join(OUT, f"{item}_ms.png")
    if os.path.exists(old_ms):
        os.remove(old_ms)
    note.append(f"rough {rough.mean():.2f} metal {metal.mean():.2f}")
    if o.get("grain"):
        fitted = os.path.join(OUT, f"{item}_male.json")
        if os.path.exists(fitted):
            import surface_grain
            g = dict(o["grain"])
            smap = None
            if mat_png:   # grain per material: full on cloth, a little on nylon, none on plastic / metal / glass
                mult = np.array([material_map.PALETTE[n][3] for n in material_map.NAMES] + [1.0], np.float32)
                smap = mult[material_map.load_ids(mat_png, size or 2048)]   # surface_grain resizes it
            surface_grain.apply(fitted, os.path.join(OUT, f"{item}.png"), os.path.join(OUT, f"{item}_n.png"),
                                os.path.join(OUT, f"{item}_rmoe.png"), mm=g.get("mm", 1.2), strength=g.get("strength", 1.0),
                                one_hand=vc_pack.kind_of(item) == "hands", rough_floor=g.get("rough_floor", 0.86),
                                strength_map=smap)
            note.append(f"surface grain {g.get('mm', 1.2)} mm x{g.get('strength', 1.0)}")
        else:
            note.append("grain skipped: fit it first (no fitted mesh)")
    print(f"{item}: albedo + {', '.join(note) or 'nothing else'}")


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    items = sys.argv[1:] or list(vc_pack.items() or []) or         sorted(os.path.basename(f)[:-4] for f in glob.glob(os.path.join(MODELS, "Clothing*.fbm")))
    for it in items:
        prep(it)
