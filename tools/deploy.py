r"""Install the base mod or a built clothing pack into a 7DTD test install. Run only after the user says "deploy".

python tools/deploy.py <base | packs/<Pack>> [...] [--to 3.5|3.4]          dry run (default 3.5, the newest game)
python tools/deploy.py <base | packs/<Pack>> [...] [--to 3.5|3.4] --go     copies, in the order given

  base           Mod/VisibleClothing (DLL, ModInfo, Config, Resources)
  packs/<Pack>   the pack's dist/<name> from `bash tools/vcpack.sh build packs/<Pack>`

Every target is checked before anything is copied:
- refuses while a 7DaysToDie.exe / 7DaysToDie_EAC.exe / 7DaysToDieServer.exe from that install is running (checked
  by executable path, through junctions), or one whose path can't be read;
- refuses a stale build: a pack whose build/out is newer than its bundle, a DLL older than src/VisibleClothing.cs;
- refuses a pack when Visible Clothing is missing, or older than the pack needs (1.3.0 for packs whose armor sets
  VisibleClothingCosmetic: older versions leave those pieces locked in the cosmetics window; 1.4.0 for items with
  VisibleClothingSkin: older versions ignore it and skin can poke through; 1.5.0 for packs with a "cloth" item: older
  versions let the game hide the cloth piece whenever cloth is off, e.g. in a vehicle; 1.6.0 for packs with jute or
  the still-crouch camouflage: older versions draw jute with Unity's Standard shader, black in the shade, leave its
  swing bones still and have no camouflage; 1.6.1 for the camouflage: 1.6.0 hides a player who is being chased and
  one who looks around, which the pack's text says it doesn't), counting a base install given earlier in the same
  command;
- refuses if the game drive has less free space than everything plus MARGIN (a full disk mid-copy = a half install).
Each mod is copied to <install>\_deploy_<name>_<timestamp> first (same drive, outside Mods) and md5-checked there; only
then is the installed copy renamed to <install>\_backup_<name>\<timestamp> and the new one renamed into Mods. Renames
only (os.rename never falls back to copy + delete): if one fails, the old copy is put back and the run stops.
"""
import hashlib, json, os, re, shutil, subprocess, sys, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INSTALLS = {"3.4": r"F:\7 Days to Die Version Control\3.4", "3.5": r"F:\7 Days to Die Version Control\3.5"}
MARGIN = 100 * 2**20   # left free after the copy: the game still writes logs and saves to this drive
COSMETIC_VC = (1, 3, 0)
SKIN_VC = (1, 4, 0)        # VisibleClothingSkin (skin under garments)
CLOTH_VC = (1, 5, 0)       # pack item "cloth" (a drape): kept drawn while the game has cloth off
JUTE_VC = (1, 6, 0)        # jute (the game's shader, swing bones)
CAMO_VC = (1, 6, 1)        # the vcStillCamo set bonus: not while anything targets you, looking around ends it


def real(p):
    return os.path.normcase(os.path.realpath(p))   # through junctions / subst, so one folder has one spelling


def game_running(game):
    """(running from this install, every running game process as 'pid path'). Fails closed: a game process whose path
    this shell can't read (started elevated) counts as this install."""
    ps = ("Get-CimInstance Win32_Process -Filter \"Name='7DaysToDie.exe' OR Name='7DaysToDie_EAC.exe' OR "
          "Name='7DaysToDieServer.exe'\" | "
          "ForEach-Object { \"$($_.ProcessId)|$($_.ExecutablePath)\" }")
    r = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True)
    if r.returncode != 0:   # fail closed: if the check can't run, don't assume the game is closed
        sys.exit("ABORT: could not check for a running game: " + (r.stderr or "").strip()[:300])
    procs = [l.strip().split("|", 1) for l in r.stdout.splitlines() if "|" in l]
    g = real(game) + os.sep
    mine = [f"{pid} {path or '(path unreadable)'}" for pid, path in procs if not path or real(path).startswith(g)]
    return mine, [f"{pid} {path or '(path unreadable)'}" for pid, path in procs]


def md5(p):
    h = hashlib.md5()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def version(modinfo):
    m = re.search(r'<Version value="([\d.]+)"', open(modinfo, encoding="utf-8").read()) if os.path.isfile(modinfo) else None
    return tuple(int(x) for x in m.group(1).split(".")) if m else None


def stage(target):
    """(name, staged folder, needs VC version or None) after the staleness checks."""
    if target == "base":
        st = os.path.join(ROOT, "Mod", "VisibleClothing")
        dll, src = os.path.join(st, "VisibleClothing.dll"), os.path.join(ROOT, "src", "VisibleClothing.cs")
        if os.path.getmtime(src) > os.path.getmtime(dll):
            sys.exit("ABORT: src/VisibleClothing.cs is newer than the DLL: cd src && dotnet build -c Release")
        return "VisibleClothing", st, None
    pack = os.path.join(ROOT, target)
    dist = os.path.join(pack, "dist")
    names = [n for n in os.listdir(dist)] if os.path.isdir(dist) else []
    if len(names) != 1 or not os.path.isfile(os.path.join(dist, names[0], "ModInfo.xml")):
        sys.exit(f"ABORT: nothing built in {dist} (bash tools/vcpack.sh build {target})")
    name, st = names[0], os.path.join(dist, names[0])
    bundle = os.path.join(st, "Resources", name + ".unity3d")
    if not os.path.isfile(bundle):
        sys.exit(f"ABORT: {name} has no bundle (Resources/{name}.unity3d)")
    out = os.path.join(pack, "build", "out")
    newer = [f for f in os.listdir(out) if os.path.getmtime(os.path.join(out, f)) > os.path.getmtime(bundle)] \
        if os.path.isdir(out) else []
    if newer:   # garment data rebuilt after the bundle: the dist is stale
        sys.exit(f"ABORT: {target}/build/out is newer than the built bundle ({', '.join(newer[:3])}): run the full build")
    items = os.path.join(st, "Config", "items.xml")
    xml = open(items, encoding="utf-8").read() if os.path.isfile(items) else ""
    need = (1, 0, 0)
    if 'name="VisibleClothingCosmetic" value="true"' in xml:
        need = max(need, COSMETIC_VC)
    if 'class="VisibleClothingSkin"' in xml:
        need = max(need, SKIN_VC)
    pj = os.path.join(pack, "pack.json")
    if os.path.isfile(pj) and any(it.get("cloth") for it in json.load(open(pj, encoding="utf-8")).get("items", [])):
        need = max(need, CLOTH_VC)
    buffs = os.path.join(st, "Config", "buffs.xml")
    camo = os.path.isfile(buffs) and 'value="vcStillCamo"' in open(buffs, encoding="utf-8").read()
    if os.path.isdir(out) and any(f.endswith("_jute.png") for f in os.listdir(out)):
        need = max(need, JUTE_VC)
    if camo:
        need = max(need, CAMO_VC)
    return name, st, need


def main():
    args = sys.argv[1:]
    go = "--go" in args
    ver = args[args.index("--to") + 1] if "--to" in args else "3.5"
    if ver not in INSTALLS:
        sys.exit(f"--to must be one of {sorted(INSTALLS)}")
    targets = [a for i, a in enumerate(args) if not a.startswith("--") and (i == 0 or args[i - 1] != "--to")]
    if not targets:
        sys.exit(__doc__)
    game = INSTALLS[ver]
    plan = [stage(t) for t in targets]
    mine, every = game_running(game)
    print("7DaysToDie.exe running:", every or "none")
    if mine:
        sys.exit(f"ABORT: the {ver} game is running (or a game whose folder can't be read): " + mine[0])
    vc = version(os.path.join(game, "Mods", "VisibleClothing", "ModInfo.xml"))
    need_total = 0
    for name, st, needs in plan:
        if needs is None:
            vc = version(os.path.join(st, "ModInfo.xml"))   # installing base first counts for the packs after it
        elif vc is None or vc < needs:
            have = ".".join(map(str, vc)) if vc else "not installed"
            sys.exit(f"ABORT: {name} needs Visible Clothing {'.'.join(map(str, needs))}+ in {ver} ({have}): "
                     "put base before it in this command")
        files = [os.path.relpath(os.path.join(d, f), st) for d, _, fs in os.walk(st) for f in fs]
        need_total += sum(os.path.getsize(os.path.join(st, f)) for f in files)
        print(f"{name}: {len(files)} files -> {os.path.join(game, 'Mods', name)}"
              + (f" (replaces {'.'.join(map(str, version(os.path.join(game, 'Mods', name, 'ModInfo.xml')) or ())) or 'a copy'})"
                 if os.path.isdir(os.path.join(game, "Mods", name)) else " (new)"))
    free = shutil.disk_usage(game).free
    print(f"needs {need_total / 2**20:.1f} MB; free on the game drive: {free / 2**20:.0f} MB")
    if free < need_total + MARGIN:   # a copy that runs out of space leaves a half-installed mod
        sys.exit(f"ABORT: not enough free space on the game drive (needs {need_total / 2**20:.0f} MB + "
                 f"{MARGIN // 2**20} MB to spare): free some space first")
    if not go:
        print("dry run: add --go to install")
        return
    for name, st, _ in plan:
        dest = os.path.join(game, "Mods", name)
        ts = time.strftime("%Y%m%d_%H%M%S")
        files = [os.path.relpath(os.path.join(d, f), st) for d, _, fs in os.walk(st) for f in fs]
        tmp = os.path.join(game, f"_deploy_{name}_{ts}")
        shutil.copytree(st, tmp)   # a failure here leaves Mods untouched
        bad = [f for f in files if md5(os.path.join(st, f)) != md5(os.path.join(tmp, f))]
        if bad:
            sys.exit(f"MD5 MISMATCH in {name} (installed copy untouched; partial copy left in {tmp}): " + ", ".join(bad))
        bk = None
        if os.path.isdir(dest):
            bk = os.path.join(game, "_backup_" + name, ts)
            os.makedirs(os.path.dirname(bk), exist_ok=True)
            try:
                os.rename(dest, bk)
            except OSError as e:
                sys.exit(f"ABORT: could not move the installed {name} aside ({e}); it is untouched. New copy left in {tmp}")
            print(f"{name}: backed up the installed copy to {bk}")
        try:
            os.rename(tmp, dest)
        except OSError as e:
            if bk:
                os.rename(bk, dest)
            sys.exit(f"ABORT: could not move the new {name} into Mods ({e}); the old copy is back. New copy left in {tmp}")
        print(f"{name}: deployed {len(files)} files, md5 verified")


if __name__ == "__main__":
    main()
