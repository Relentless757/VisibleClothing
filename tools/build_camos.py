"""The two small bundles behind dyed gear, built in Unity:

    python tools/build_camos.py painter                 Mod/VisibleClothing/Resources/vc_dye.unity3d (unity/Assets/VCDye), with
                                                        the dye maps of the 12 clothing items (python tools/dye_maps.py clothing)
    python tools/build_camos.py packs/Camos             the camo pack: <pack>/dist/VisibleClothing_Camos/ with
                                                        SonjaArmorDyes.xml (LittleRedSonja's Never Enough Colors reads it) and
                                                        Resources/VisibleClothing_Camos.unity3d
The camo tiles and their list come from packs/Camos/make_camos.py. combine_packs.py puts the camo pack into the armor pack.
"""
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
UNITY = os.environ.get("UNITY", r"C:\Program Files\Unity\Hub\Editor\2022.3.62f2\Editor\Unity.exe")
OUT = os.path.join(ROOT, "unity", "BundleOut")
NAME = "VisibleClothing_Camos"


def unity(method, bundle, *args):
    log = os.path.join(OUT, method + ".log")
    os.makedirs(OUT, exist_ok=True)
    before = os.path.getmtime(os.path.join(OUT, bundle)) if os.path.exists(os.path.join(OUT, bundle)) else 0
    r = subprocess.run([UNITY, "-batchmode", "-nographics", "-quit", "-projectPath", os.path.join(ROOT, "unity"), "-executeMethod",
                        "BuildClothing." + method, *args, "-logFile", log])
    text = open(log, encoding="utf-8", errors="replace").read()
    bad = [ln for ln in text.splitlines() if "error CS" in ln or "Shader error" in ln]
    if r.returncode or bad or not os.path.exists(os.path.join(OUT, bundle)):
        sys.exit(f"Unity failed ({r.returncode}), see {log}\n" + "\n".join(bad[:10]))
    if os.path.getmtime(os.path.join(OUT, bundle)) == before:
        os.utime(os.path.join(OUT, bundle))      # unchanged content: Unity leaves the file alone
    return os.path.join(OUT, bundle)


def main():
    if sys.argv[1:] == ["painter"]:
        subprocess.run([sys.executable, os.path.join(HERE, "dye_maps.py"), "clothing"], check=True)
        src = unity("BuildDyePainter", "vc_dye.unity3d")
        dst = os.path.join(ROOT, "Mod", "VisibleClothing", "Resources", "vc_dye.unity3d")
        shutil.copy2(src, dst)
        print(f"{dst}: {os.path.getsize(dst)} bytes")
        return
    pack = os.path.abspath(sys.argv[1])
    tiles = os.path.join(ROOT, "unity", "Assets", "VC", "Packs", NAME)
    os.makedirs(tiles, exist_ok=True)
    want = {f for f in os.listdir(os.path.join(pack, "textures")) if f.endswith(".png")}
    for f in os.listdir(tiles):
        if f.replace(".meta", "") not in want:
            os.remove(os.path.join(tiles, f))
    for f in want:
        shutil.copy2(os.path.join(pack, "textures", f), os.path.join(tiles, f))
    src = unity("BuildCamos", NAME.lower() + ".unity3d", "-vcRoot", f"Assets/VC/Packs/{NAME}", "-vcBundle", NAME.lower() + ".unity3d")
    dist = os.path.join(pack, "dist", NAME)
    shutil.rmtree(dist, ignore_errors=True)
    os.makedirs(os.path.join(dist, "Resources"))
    shutil.copy2(src, os.path.join(dist, "Resources", NAME + ".unity3d"))
    shutil.copy2(os.path.join(pack, "SonjaArmorDyes.xml"), dist)
    version = open(os.path.join(pack, "VERSION"), encoding="utf-8").read().strip()
    open(os.path.join(dist, "ModInfo.xml"), "w", encoding="utf-8").write(
        f'<?xml version="1.0" encoding="UTF-8"?>\n<xml>\n\t<Name value="{NAME}" />\n\t<DisplayName value="Camo Patterns" />\n\t<Version value="{version}" />\n'
        '\t<Description value="Camo patterns as colors for LittleRedSonja\'s Never Enough Colors." />\n\t<Author value="Elisk" />\n\t<Website value="" />\n</xml>\n')
    print(f"{dist}: {len(want)} camos, {os.path.getsize(src) // 1024} KB")


if __name__ == "__main__":
    main()
