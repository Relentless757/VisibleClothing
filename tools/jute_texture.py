"""Jute strand atlas for ghillie strand cards (tools/jute.py): RGBA, alpha = strand coverage (alpha-tested in game).

python tools/jute_texture.py <out.png> [--size 2048] [--columns 16] [--seed 7] [--palette ghillie_us]

The atlas is `columns` vertical cells side by side, each one tuft hanging from the top edge (v = 1 is the root, where
the card is tied to the suit; v = 0 the free end). Most cells are loose twisted jute strands; every fourth is a torn
burlap strip with frayed edges. Drawn at 2x and filtered down, so the alpha has soft edges: the game's cutout shader
cuts at 0.5 and the importer keeps mip coverage (BuildClothing.cs), so thin strands don't vanish at a distance.
"""
import argparse, math, random
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

PALETTES = {
    # Southwest pine forest (the US ghillie concepts): pine green, olive, dry-grass tan, dusty brown
    "ghillie_us": [((62, 74, 46), 2), ((84, 88, 50), 3), ((104, 98, 60), 3), ((150, 132, 90), 4), ((176, 158, 114), 3),
                   ((122, 100, 70), 3), ((86, 70, 50), 2), ((128, 124, 84), 2)],
}


def pick(rng, pal):
    cols, w = zip(*pal)
    return np.array(rng.choices(cols, weights=w)[0], float)


def strand_cell(rng, W, H, pal):
    """One loose tuft: 30-60 twisted jute fibers bunched at the root, spreading a little and swaying as they hang."""
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    dr = ImageDraw.Draw(img)
    n = rng.randint(14, 26)                            # yarns 1-3 mm thick on a ~4 cm card
    base = pick(rng, pal)
    fibers = []
    u = W / 256                                        # px per 1/256 of the cell width
    for _ in range(n):
        col = base * 0.4 + pick(rng, pal) * 0.6
        col *= rng.uniform(0.75, 1.15)
        x0 = W * 0.5 + rng.gauss(0, W * 0.12)
        spread = rng.gauss(0, W * 0.2)
        length = H * rng.uniform(0.5, 1.0)
        width = rng.uniform(9, 20) * u
        amp, freq, ph = rng.uniform(4, 16) * u, rng.uniform(0.8, 2.5), rng.uniform(0, 6.3)
        kinks = [(rng.uniform(0.1, 0.95), rng.gauss(0, 10 * u)) for _ in range(rng.randint(1, 3))]
        fibers.append((rng.random(), col, x0, spread, length, width, amp, freq, ph, kinks, rng.uniform(0, 50)))
    fibers.sort(key=lambda f: f[0])                    # random depth order
    for _, col, x0, spread, length, width, amp, freq, ph, kinks, tph in fibers:
        y0 = rng.uniform(0, H * 0.03)
        steps = max(8, int(length / (3 * u)))
        pts = []
        for i in range(steps + 1):
            t = i / steps
            y = y0 + t * length
            x = x0 + spread * t ** 1.4 + amp * math.sin(ph + freq * 6.283 * t) * t
            x += sum(k * min(1.0, max(0.0, (t - at) / 0.04)) for at, k in kinks)   # a few small kinks
            pts.append((x, y, t))
        twist = width * 1.6                                            # ply twist: one highlight per ~1.6 widths
        for (xa, ya, ta), (xb, yb, tb) in zip(pts, pts[1:]):
            taper = 1.0 if ta < 0.7 else max(0.3, 1 - (ta - 0.7) / 0.3 * 0.7)
            wd = max(1, int(round(width * taper)))
            shade = 0.72 + 0.28 * (0.5 + 0.5 * math.sin((ya + tph) / twist * 6.283))
            root = 0.65 + 0.35 * min(1.0, ta / 0.08)                  # darker where it is tied on
            c = np.clip(col * shade * root, 0, 255).astype(int)
            e = np.clip(col * 0.45 * root, 0, 255).astype(int)        # dark rim keeps yarns apart
            dr.line([(xa, ya), (xb, yb)], fill=(e[0], e[1], e[2], 255), width=wd + max(2, int(3 * u)))
            dr.line([(xa, ya), (xb, yb)], fill=(c[0], c[1], c[2], 255), width=wd)
        if rng.random() < 0.5:                                         # a frayed tip: 2-4 thin hairs
            xe, ye, _ = pts[-1]
            for _ in range(rng.randint(2, 4)):
                dx, dy = rng.gauss(0, W * 0.03), rng.uniform(H * 0.01, H * 0.04)
                c = np.clip(col * 1.05, 0, 255).astype(int)
                dr.line([(xe, ye), (xe + dx, ye + dy)], fill=(c[0], c[1], c[2], 255), width=max(1, int(W / 256)))
    return img


def burlap_cell(rng, W, H, pal):
    """A torn burlap strip: a woven band, ragged sides, a fringe of loose threads at the bottom."""
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    px = np.zeros((H, W, 4), float)
    col = pick(rng, pal) * rng.uniform(0.62, 0.85)                # weathered: darker than loose jute
    sw = W * rng.uniform(0.38, 0.6)
    length = H * rng.uniform(0.6, 0.95)
    yy, xx = np.mgrid[0:H, 0:W].astype(float)
    sway = np.sin(yy / H * rng.uniform(2, 5) + rng.uniform(0, 6)) * W * 0.06
    edge_l = W / 2 - sw / 2 + sway + np.random.default_rng(rng.randint(0, 1 << 30)).normal(0, W * 0.02, (H, 1))
    edge_r = W / 2 + sw / 2 + sway + np.random.default_rng(rng.randint(0, 1 << 30)).normal(0, W * 0.02, (H, 1))
    inside = (xx > edge_l) & (xx < edge_r) & (yy < length)
    p = 9 * W / 256                                                   # weave pitch
    weave = 0.75 + 0.25 * (np.sin(xx / p * 6.283) * np.sin(yy / p * 6.283) > 0)
    gaps = (np.abs(np.sin(xx / p * 3.1416)) < 0.18) | (np.abs(np.sin(yy / p * 3.1416)) < 0.18)
    a = inside & ~(gaps & (np.random.default_rng(rng.randint(0, 1 << 30)).random((H, W)) < 0.8))
    noise = np.random.default_rng(rng.randint(0, 1 << 30)).normal(1, 0.08, (H, W))
    for k in range(3):
        px[..., k] = col[k] * weave * noise
    px[..., 3] = a * 255
    img = Image.fromarray(np.clip(px, 0, 255).astype(np.uint8), "RGBA")
    dr = ImageDraw.Draw(img)
    for _ in range(rng.randint(14, 26)):                              # fringe: loose weft threads below the tear
        x = rng.uniform(W / 2 - sw / 2, W / 2 + sw / 2)
        y0 = length - rng.uniform(0, H * 0.02)
        y1 = y0 + rng.uniform(H * 0.03, H * 0.12)
        c = np.clip(col * rng.uniform(0.85, 1.1), 0, 255).astype(int)
        dr.line([(x, y0), (x + rng.gauss(0, W * 0.04), y1)], fill=(c[0], c[1], c[2], 255), width=max(1, int(3 * W / 256)))
    return img


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--size", type=int, default=2048)
    ap.add_argument("--columns", type=int, default=16)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--palette", default="ghillie_us", choices=sorted(PALETTES))
    a = ap.parse_args()
    rng = random.Random(a.seed)
    pal = PALETTES[a.palette]
    S = 2                                                             # supersample
    W, H = a.size // a.columns * S, a.size * S
    atlas = Image.new("RGBA", (W * a.columns, H), (0, 0, 0, 0))
    for c in range(a.columns):
        cell = burlap_cell(rng, W, H, pal) if c % 4 == 3 else strand_cell(rng, W, H, pal)
        atlas.paste(cell, (c * W, 0))
    atlas = atlas.resize((a.size, a.size), Image.LANCZOS)
    # bleed the strand colors into the transparent texels (no dark halos once mipmapped), keep the alpha
    # (blur of premultiplied color / blur of alpha = the average strand color nearby)
    arr = np.asarray(atlas).astype(float)
    alpha = arr[..., 3:4] / 255.0
    wsum = np.asarray(Image.fromarray((alpha[..., 0] * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(6))).astype(float)[..., None] / 255.0
    pre = Image.fromarray(np.clip(arr[..., :3] * alpha, 0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(6))
    fill = np.where(wsum > 1e-3, np.asarray(pre).astype(float) / np.maximum(wsum, 1e-3), 110.0)
    out = np.where(alpha > 0.5, arr[..., :3], np.clip(fill, 0, 255))
    Image.fromarray(np.concatenate([out, arr[..., 3:4]], -1).astype(np.uint8), "RGBA").save(a.out)
    print(f"jute atlas {a.size}x{a.size}, {a.columns} cells -> {a.out}")


if __name__ == "__main__":
    main()
