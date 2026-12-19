"""AI upscale of a texture map with a spandrel model (ESRGAN family, e.g. 4x-UltraSharp), tiled on the GPU.

Runs under a Python that has torch + spandrel: ComfyUI's own venv on this machine (see UPSCALE_PY in
tools/prep_textures.py). prep_textures.py calls it as a subprocess, so the normal build Python needs no torch.

    <venv python> tools/ai_upscale.py <model.safetensors> <in.png> <out.png> <size>

The map is upscaled by the model's factor (4x) in overlapping tiles, then resized to <size> x <size> with Lanczos.
Tiles overlap by PAD pixels on every side and only their centers are kept, so there are no tile seams.
Only .safetensors models are accepted (a .pth is a pickle, which can run code when loaded).
"""
import sys
import numpy as np
import torch
from PIL import Image
from spandrel import ModelLoader

TILE, PAD = 512, 32


def upscale(model_path, src, dst, size):
    if not model_path.lower().endswith(".safetensors"):
        sys.exit("only .safetensors upscale models are loaded")
    desc = ModelLoader().load_from_file(model_path)
    s = desc.scale
    net = desc.model.cuda().eval().half()
    im = Image.open(src).convert("RGB")
    x = torch.from_numpy(np.asarray(im, np.float32) / 255).permute(2, 0, 1)[None]
    _, _, H, W = x.shape
    out = torch.zeros(1, 3, H * s, W * s)
    xp = torch.nn.functional.pad(x, (PAD, PAD, PAD, PAD), mode="reflect")
    with torch.no_grad():
        for y0 in range(0, H, TILE):
            for x0 in range(0, W, TILE):
                h, w = min(TILE, H - y0), min(TILE, W - x0)
                t = xp[:, :, y0:y0 + h + 2 * PAD, x0:x0 + w + 2 * PAD].cuda().half()
                r = net(t).float().cpu()
                out[:, :, y0 * s:(y0 + h) * s, x0 * s:(x0 + w) * s] = r[:, :, PAD * s:(PAD + h) * s, PAD * s:(PAD + w) * s]
    a = (out[0].permute(1, 2, 0).clamp(0, 1).numpy() * 255 + 0.5).astype(np.uint8)
    res = Image.fromarray(a)
    if res.size != (size, size):
        res = res.resize((size, size), Image.LANCZOS)
    res.save(dst)
    print(f"{src} {im.size[0]} -> x{s} -> {size}")


if __name__ == "__main__":
    upscale(sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4]))
