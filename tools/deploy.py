r"""Install the base mod or a built clothing pack into a 7DTD test install. Run only after the user says "deploy".

python tools/deploy.py <base | packs/<Pack> | packs> [...] [--to 3.5|3.4]          dry run (default 3.5)
python tools/deploy.py <base | packs/<Pack> | packs> [...] [--to 3.5|3.4] --go     copies, in the order given

  base           Mod/VisibleClothing (DLL, ModInfo, Config, Resources)
  packs/<Pack>   the pack's dist/<name> from `bash tools/vcpack.sh build packs/<Pack>`
  packs          a folder with a combined.json: its dist/<name> from `python tools/combine_packs.py packs`, several
                 packs as one mod. Each member pack gets its own checks below, and the combine must be newer than
                 every member's build. The member packs installed as separate mods are moved aside to
                 <install>\_backup_<member>\<timestamp> in the same run (left in, every item would be defined twice).

Every target is checked before anything is copied:
- refuses while a 7DaysToDie.exe / 7DaysToDie_EAC.exe / 7DaysToDieServer.exe from that install is running (checked
  by executable path, through junctions), or one whose path can't be read;
- refuses a stale build: a pack whose build/out is newer than its bundle, or whose pack.json or Config/ was edited after
  its mod folder was written; a DLL older than a src/*.cs;
- refuses a pack when Visible Clothing is missing, or older than the pack needs (1.3.0 for packs whose armor sets
  VisibleClothingCosmetic: older versions leave those pieces locked in the cosmetics window; 1.4.0 for items with
  VisibleClothingSkin: older versions ignore it and skin can poke through; 1.5.0 for packs with a "cloth" item: older
  versions let the game hide the cloth piece whenever cloth is off, e.g. in a vehicle; 1.6.0 for packs with jute or
  the still-crouch camouflage: older versions draw jute with Unity's Standard shader, black in the shade, leave its
  swing bones still and have no camouflage; 1.6.1 for the camouflage: 1.6.0 hides a player who is being chased and
  one who looks around, which the pack's text says it doesn't; 1.7.0 for helmet mods with a model: older versions
  neither draw them nor apply their radiation resistance; 1.8.0 for biome gear: older versions always draw its body over
  the armor, without head, gloves and boots; 1.11.1 for coats with "panel_gap": older versions leave their fronts hanging, and
  legs come through), counting a base install given earlier in the same command;
- refuses a mod whose bundle another installed mod already carries (a pack that is already part of a combined mod,
  or the other way round), other than the members a combined mod replaces;
- refuses if the game drive has less free space than everything plus MARGIN (a full disk mid-copy = a half install).
Each mod is copied to <install>\_deploy_<name>_<timestamp> first (same drive, outside Mods) and md5-checked there; only
then is the installed copy renamed to <install>\_backup_<name>\<timestamp> and the new one renamed into Mods. Renames
only (os.rename never falls back to copy + delete): if one fails, the old copies are put back and the run stops.
"""
import hashlib, json, os, re, shutil, subprocess, sys, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INSTALLS = {"3.4": r"F:\7 Days to Die Version Control\3.4", "3.5": r"F:\7 Days to Die Version Control\3.5"}
DYE_LIST = "SonjaArmorDyes.xml"      # in a mod's root folder: colors for LittleRedSonja's Never Enough Colors
MARGIN = 100 * 2**20   # left free after the copy: the game still writes logs and saves to this drive
COSMETIC_VC = (1, 3, 0)
SKIN_VC = (1, 4, 0)        # VisibleClothingSkin (skin under garments)
CLOTH_VC = (1, 5, 0)       # pack item "cloth" (a drape): kept drawn while the game has cloth off
JUTE_VC = (1, 6, 0)        # jute (the game's shader, swing bones)
CAMO_VC = (1, 6, 1)        # the vcStillCamo set bonus: not while anything targets you, looking around ends it
HELMET_MOD_VC = (1, 7, 0)  # item_modifiers.xml with SDCS models (gas masks), radiation resistance
GEAR_VC = (1, 8, 0)        # VisibleClothingGear (biome gear shown as an outfit), VCS swing bones
VISOR_VC = (1, 13, 0)      # VisibleClothingUnmasked: a helmet's visor goes up with a gas mask
HIDES_VC = (1, 9, 0)       # hides_attached: a worn backpack model isn't drawn while the gear shows
PANEL_VC = (1, 11, 1)      # pack item "panel_gap": the front of a coat lies on the raised thigh (VCP hinge bones), 1.11.1: straps in front stay on the belt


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
    """(name, staged folder, needs VC version or None, separate mods it replaces) after the staleness checks."""
    if target == "base":
        st = os.path.join(ROOT, "Mod", "VisibleClothing")
        dll, src = os.path.join(st, "VisibleClothing.dll"), os.path.join(ROOT, "src")
        newer = [f for f in os.listdir(src) if f.endswith(".cs")
                 and os.path.getmtime(os.path.join(src, f)) > os.path.getmtime(dll)]
        if newer:
            sys.exit(f"ABORT: src/{newer[0]} is newer than the DLL: cd src && dotnet build -c Release")
        painter, shader = os.path.join(st, "Resources", "vc_dye.unity3d"), os.path.join(ROOT, "unity", "Assets", "VCDye", "VCDye.shader")
        zones = os.path.join(ROOT, "clothing_dyes")
        for f in [shader] + [os.path.join(zones, f) for f in os.listdir(zones)]:
            if not os.path.isfile(painter) or os.path.getmtime(f) > os.path.getmtime(painter):
                sys.exit(f"ABORT: Resources/vc_dye.unity3d is missing or older than {os.path.basename(f)}: python tools/build_camos.py painter")
        return "VisibleClothing", st, None, []
    combined = os.path.join(ROOT, target, "combined.json")
    if os.path.isfile(combined):
        cfg = json.load(open(combined, encoding="utf-8"))
        members = [stage(os.path.join(target, p)) for p in cfg["packs"]]
        st = os.path.join(ROOT, target, "dist", cfg["name"])
        mi = os.path.join(st, "ModInfo.xml")
        if not os.path.isfile(mi):
            sys.exit(f"ABORT: nothing combined in {st} (python tools/combine_packs.py {target})")
        stale = [f for _, mst, _, _ in members for d, _, fs in os.walk(mst) for f in fs
                 if os.path.getmtime(os.path.join(d, f)) > os.path.getmtime(mi)]
        if os.path.getmtime(combined) > os.path.getmtime(mi):
            stale.append("combined.json")
        if stale:   # a member was rebuilt (or the list changed) after the combine: the combined mod is out of date
            sys.exit(f"ABORT: changed after the combine ({', '.join(stale[:3])}): python tools/combine_packs.py {target}")
        # every member's bundle and icons must be in the combined mod as they are in the member, and nothing else:
        # deploying moves the separate members aside, so a member missing from the combine would vanish from the game
        want = {}
        for _, mst, _, _ in members:
            for d, _, fs in os.walk(mst):
                for f in fs:
                    rel = os.path.relpath(os.path.join(d, f), mst)
                    if rel.split(os.sep)[0] in ("Resources", "UIAtlases", DYE_LIST):
                        want[rel] = os.path.join(d, f)
        have = {os.path.relpath(os.path.join(d, f), st) for d, _, fs in os.walk(st) for f in fs
                if os.path.relpath(os.path.join(d, f), st).split(os.sep)[0] in ("Resources", "UIAtlases", DYE_LIST)}
        wrong = sorted(set(want) ^ have) or [r for r in sorted(want) if md5(want[r]) != md5(os.path.join(st, r))]
        if wrong:
            sys.exit(f"ABORT: the combined mod doesn't match its packs ({', '.join(wrong[:3])}): "
                     f"python tools/combine_packs.py {target}")
        return cfg["name"], st, max(m[2] for m in members), [m[0] for m in members]
    pack = os.path.join(ROOT, target)
    dist = os.path.join(pack, "dist")
    names = [n for n in os.listdir(dist)] if os.path.isdir(dist) else []
    if len(names) != 1 or not os.path.isfile(os.path.join(dist, names[0], "ModInfo.xml")):
        sys.exit(f"ABORT: nothing built in {dist} (bash tools/vcpack.sh build {target})")
    name, st = names[0], os.path.join(dist, names[0])
    bundle = os.path.join(st, "Resources", name + ".unity3d")
    if not os.path.isfile(bundle):
        sys.exit(f"ABORT: {name} has no bundle (Resources/{name}.unity3d)")
    # the pack's settings and own XML, edited after the mod folder was written: not in it yet
    built = os.path.getmtime(os.path.join(st, "ModInfo.xml"))
    cdir = os.path.join(pack, "Config")
    tdir = os.path.join(pack, "textures")
    camos = os.path.isfile(os.path.join(pack, DYE_LIST))      # the camo pack (tools/build_camos.py): tiles and their list, no items
    edited = [f for f in [os.path.join(pack, "pack.json")] +
              ([os.path.join(cdir, f) for f in os.listdir(cdir)] if os.path.isdir(cdir) else []) +
              ([os.path.join(pack, DYE_LIST), os.path.join(pack, "VERSION")] + [os.path.join(tdir, f) for f in os.listdir(tdir)] if camos else [])
              if os.path.isfile(f) and os.path.getmtime(f) > built]
    if edited:
        sys.exit(f"ABORT: {os.path.relpath(edited[0], ROOT)} was edited after the last build: "
                 + (f"python tools/build_camos.py {target}" if camos else f"bash tools/vcpack.sh build {target}"))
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
    if 'class="VisibleClothingUnmasked"' in xml:
        need = max(need, VISOR_VC)
    if 'class="VisibleClothingGear"' in xml:
        need = max(need, HIDES_VC if 'name="hides_attached"' in xml else GEAR_VC)
    mods = os.path.join(st, "Config", "item_modifiers.xml")
    if os.path.isfile(mods) and 'class="SDCS"' in open(mods, encoding="utf-8").read():
        need = max(need, HELMET_MOD_VC)
    pj = os.path.join(pack, "pack.json")
    its = json.load(open(pj, encoding="utf-8")).get("items", []) if os.path.isfile(pj) else []
    if any(it.get("cloth") for it in its):
        need = max(need, CLOTH_VC)
    if any(it.get("panel_gap") for it in its):
        need = max(need, PANEL_VC)
    buffs = os.path.join(st, "Config", "buffs.xml")
    camo = os.path.isfile(buffs) and 'value="vcStillCamo"' in open(buffs, encoding="utf-8").read()
    if os.path.isdir(out) and any(f.endswith("_jute.png") for f in os.listdir(out)):
        need = max(need, JUTE_VC)
    if camo:
        need = max(need, CAMO_VC)
    return name, st, need, []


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
    mods = os.path.join(game, "Mods")
    carried = {}   # bundle -> target of this command that installs it
    for name, st, needs, replaces in plan:
        res = os.path.join(st, "Resources")
        bundles = [f for f in os.listdir(res) if f.endswith(".unity3d")] if os.path.isdir(res) else []
        for b in bundles:
            if b in carried:
                sys.exit(f"ABORT: {carried[b]} and {name} both carry {b}: give only one of them")
            carried[b] = name
        for other in (sorted(os.listdir(mods)) if os.path.isdir(mods) else []):
            if other == name or other in replaces:
                continue
            clash = [b for b in bundles if os.path.isfile(os.path.join(mods, other, "Resources", b))]
            if clash:
                sys.exit(f"ABORT: {other} in {ver} already carries {clash[0]}: {name} would define its items twice "
                         "(deploy that mod instead, or take it out first)")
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
        old = [r for r in replaces if os.path.isdir(os.path.join(mods, r))]
        if old:
            print(f"{name}: replaces the separate mods {', '.join(old)} (each moved to <install>\\_backup_<its name>)")
    free = shutil.disk_usage(game).free
    print(f"needs {need_total / 2**20:.1f} MB; free on the game drive: {free / 2**20:.0f} MB")
    if free < need_total + MARGIN:   # a copy that runs out of space leaves a half-installed mod
        sys.exit(f"ABORT: not enough free space on the game drive (needs {need_total / 2**20:.0f} MB + "
                 f"{MARGIN // 2**20} MB to spare): free some space first")
    if not go:
        print("dry run: add --go to install")
        return
    for name, st, _, replaces in plan:
        dest = os.path.join(game, "Mods", name)
        ts = time.strftime("%Y%m%d_%H%M%S")
        files = [os.path.relpath(os.path.join(d, f), st) for d, _, fs in os.walk(st) for f in fs]
        tmp = os.path.join(game, f"_deploy_{name}_{ts}")
        shutil.copytree(st, tmp)   # a failure here leaves Mods untouched
        bad = [f for f in files if md5(os.path.join(st, f)) != md5(os.path.join(tmp, f))]
        if bad:
            sys.exit(f"MD5 MISMATCH in {name} (installed copy untouched; partial copy left in {tmp}): " + ", ".join(bad))
        moved = []   # (installed path, backup path), put back in reverse if a later step fails

        def fail(why):
            """Put every moved folder back (trying all of them), then stop with where everything is."""
            stuck = []
            for a, b in reversed(moved):
                try:
                    os.rename(b, a)
                except OSError as e:
                    stuck.append(f"{a} is still at {b} ({e})")
            state = ("everything is back as it was" if not stuck else
                     "NOT everything could be put back, move these by hand before playing: " + "; ".join(stuck))
            sys.exit(f"ABORT: {why}; {state}. New copy left in {tmp}")

        for r in replaces:   # the separate mods a combined mod replaces
            rd = os.path.join(game, "Mods", r)
            if not os.path.isdir(rd):
                continue
            rbk = os.path.join(game, "_backup_" + r, ts)
            try:
                os.makedirs(os.path.dirname(rbk), exist_ok=True)
                os.rename(rd, rbk)
            except OSError as e:
                fail(f"could not move {r} aside ({e})")
            moved.append((rd, rbk))
            print(f"{name}: moved the separate mod {r} to {rbk}")
        if os.path.isdir(dest):
            bk = os.path.join(game, "_backup_" + name, ts)
            try:
                os.makedirs(os.path.dirname(bk), exist_ok=True)
                os.rename(dest, bk)
            except OSError as e:
                fail(f"could not move the installed {name} aside ({e})")
            moved.append((dest, bk))
            print(f"{name}: backed up the installed copy to {bk}")
        try:
            os.rename(tmp, dest)
        except OSError as e:
            fail(f"could not move the new {name} into Mods ({e})")
        print(f"{name}: deployed {len(files)} files, md5 verified")


if __name__ == "__main__":
    main()
