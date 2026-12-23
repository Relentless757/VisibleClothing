"""Dye maps for a pack's gear (src/GearDyes.cs, used with LittleRedSonja's Never Enough Colors).

    python tools/dye_maps.py <pack folder> [Texture ...]
    python tools/dye_maps.py clothing [Texture ...]        Visible Clothing's own 12 items: clothing_dyes/dyes.json, from
                                                           unity/Assets/VC/Textures into unity/Assets/VCDye/Clothing (the
                                                           painter's bundle carries them: tools/build_camos.py painter)

For every texture listed under "dyes" in the pack's pack.json it writes next to the built textures (build/out):
    <Texture>_zones.png   which dye slot each spot belongs to (R, G, B, A = slot 1 to 4; none = never dyed)
    <Texture>_tone.png    how bright the cloth is there by itself, printed pattern included (sqrt of linear luminance).
                          The game divides the texture by it: what is left is only wear, folds and weave, so a new
                          color doesn't show the old one, or the old camo, through.

"dyes": {"<Texture>": {"zones": {...}, "camo": [slots], "even": 1.0}}
  zones  {"fabric": 1, "nylon": 2, ...}   slots by the materials of materials/<Texture>_material.png (tools/material_map.py)
         "dyes/<file>.png"                a painted zone map in the texture's UV space: pure red, green, blue or white for
                                          slot 1 to 4, black = never dyed. Edit it in any image editor.
         1 .. 4                           the whole texture is that slot
  camo   slots with a printed pattern: its colors are found and evened out
  even   how much of it, 0 to 1 (default 1). Less keeps more of the dirt and shading in a faint print
"""
import json
import os
import sys

import numpy as np
from PIL import Image
from scipy import ndimage as nd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
SLOT = np.array([(255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 255)], np.int32)
LUMA = np.array([.2126, .7152, .0722], np.float32)
M1 = np.array([[.4122214708, .5363325363, .0514459929], [.2119034982, .6806995451, .1073969566], [.0883024619, .2817188376, .6299787005]], np.float32)
M2 = np.array([[.2104542553, .7936177850, -.0040720468], [1.9779984951, -2.4285922050, .4505937099], [.0259040371, .7827717662, -.8086757660]], np.float32)


def lin(v):
    return np.where(v <= .04045, v / 12.92, ((v + .055) / 1.055) ** 2.4).astype(np.float32)


def oklab(rgb_lin):
    return np.cbrt(np.maximum(rgb_lin @ M1.T, 0)) @ M2.T


def slots_of(spec, pack, tex, n):
    """slot number per texel (0 = none), n x n"""
    z = spec["zones"]
    if isinstance(z, int):
        return np.full((n, n), z, np.int8)
    out = np.zeros((n, n), np.int8)
    if isinstance(z, str):
        im = np.asarray(Image.open(os.path.join(pack, z)).convert("RGB").resize((n, n), Image.NEAREST), np.int32)
        for i, c in enumerate(SLOT):
            out[np.abs(im - c).sum(2) < 90] = i + 1
        return out
    import material_map
    ids = material_map.load_ids(material_map.map_path(pack, tex), n)
    for name, s in z.items():
        out[ids == material_map.NAMES.index(name)] = s
    return out


def palette(lab, k=7, seed=1):
    """the printed colors: k-means, started spread out over the brightness range"""
    r = np.random.default_rng(seed)
    x = lab[r.integers(0, len(lab), min(len(lab), 60000))]
    c = x[np.argsort(x[:, 0])][np.linspace(0, len(x) - 1, k + 2).astype(int)[1:-1]].copy()
    for _ in range(25):
        a = ((x[:, None] - c[None]) ** 2).sum(2).argmin(1)
        for i in range(k):
            if (a == i).any():
                c[i] = np.median(x[a == i], 0)
    return c


def tone_of(L, lab, s, camo, even=1.):
    """brightness to divide by, per texel, for one slot's area s"""
    if not camo:
        return np.full(L.shape, max(float(np.median(L[s])), .002), np.float32)
    w = nd.gaussian_filter(s.astype(np.float32), 1.6)
    bl = np.stack([nd.gaussian_filter(lab[..., i] * s, 1.6) / np.maximum(w, 1e-3) for i in range(3)], 2)      # threads and wear out, print stays
    x = bl[s]
    c = palette(x)
    ll = np.log(np.maximum(L[s], 1e-4))
    near = ((x[:, None] - c[None]) ** 2).sum(2)
    own = near.argmin(1)
    lk = np.array([np.median(ll[own == i]) if (own == i).any() else ll.mean() for i in range(len(c))], np.float32)
    m = np.exp(-(near - near.min(1, keepdims=True)) / (2 * .016 ** 2))
    m /= m.sum(1, keepdims=True)
    out = np.full(L.shape, np.exp(np.median(ll)), np.float32)
    out[s] = np.exp(np.median(ll) * (1 - even) + (m @ lk) * even)
    return out


def run(pack, tex, spec, textures=None, out=None):
    out = out or os.path.join(pack, "build", "out")
    src = os.path.join(textures or out, tex + ".png")
    im = Image.open(src).convert("RGB")
    n = max(512, im.width // 2)
    rgb = lin(np.asarray(im.resize((n, n), Image.BOX), np.float32) / 255)
    L = rgb @ LUMA
    sl = slots_of(spec, pack, tex, n)
    lab = oklab(rgb)
    tone = np.full((n, n), .05, np.float32)
    z = np.zeros((n, n, 4), np.float32)
    info = []
    for i in range(1, 5):
        s = sl == i
        if s.sum() < 50:
            continue
        t = tone_of(L, lab, s, i in spec.get("camo", []), float(spec.get("even", 1)))
        r = L / np.maximum(t, .0015)
        t *= float(np.exp(np.log(np.clip(r[s], .05, 20)).mean()))      # average result = the dye itself
        # printed letters, flags and bare metal are far brighter than their cloth: they keep their own color
        keep = np.clip((L / np.maximum(t, .0015) - spec.get("keep_bright", 3.2)) / 1.2, 0, 1) if spec.get("keep_bright", 3.2) else 0
        z[..., i - 1] = s * (1 - nd.gaussian_filter(np.asarray(keep * s, np.float32), .7))
        tone[s] = t[s]
        info.append(f"{i}: {s.mean() * 100:.0f}% tone {np.median(t[s]):.3f}")
    # grown past the islands' edges, so nothing bleeds in when the texture gets small
    ok = sl > 0
    if ok.any() and not ok.all():
        ix = nd.distance_transform_edt(~ok, return_distances=False, return_indices=True)
        tone = tone[ix[0], ix[1]]
    z = np.stack([nd.gaussian_filter(z[..., i], .6) for i in range(4)], 2)
    Image.fromarray(np.clip(z * 255 + .5, 0, 255).astype(np.uint8), "RGBA").save(os.path.join(out, tex + "_zones.png"))
    Image.fromarray(np.clip(np.sqrt(tone) * 255 + .5, 0, 255).astype(np.uint8), "L").save(os.path.join(out, tex + "_tone.png"))
    print(f"  dye maps {tex}: " + ", ".join(info))


def main():
    own = sys.argv[1] == "clothing"
    root = os.path.dirname(HERE)
    pack = os.path.join(root, "clothing_dyes") if own else os.path.abspath(sys.argv[1])
    where = (os.path.join(root, "unity", "Assets", "VC", "Textures"), os.path.join(root, "unity", "Assets", "VCDye", "Clothing")) if own else (None, None)
    if own:
        os.makedirs(where[1], exist_ok=True)
    dyes = json.load(open(os.path.join(pack, "dyes.json" if own else "pack.json"), encoding="utf-8")).get("dyes", {})
    want = sys.argv[2:]
    todo = [(t, s) for t, s in dyes.items() if not want or t in want]
    from concurrent.futures import ProcessPoolExecutor
    with ProcessPoolExecutor(min(6, max(1, len(todo)))) as ex:
        for f in [ex.submit(run, pack, t, s, *where) for t, s in todo]:
            f.result()


if __name__ == "__main__":
    main()
