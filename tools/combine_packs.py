"""Merge several built Visible Clothing packs into one mod.

    python tools/combine_packs.py <dir>

<dir>/combined.json says what to make:
    {"name": "VisibleClothing_X", "display_name": "...", "author": "...", "version": "1.0.0",
     "description": "...", "packs": ["PackA", "PackB"]}
"packs" are pack folders relative to <dir>, in the order the game loaded them as separate mods (alphabetical by
folder name), so the merged patches apply in the same order as before. Build each pack first
(bash tools/vcpack.sh build <dir>/<pack>); its dist/<mod>/ is read as it is, after tools/deploy.py's checks for a
single pack (a stale build stops the combine), which also give the Visible Clothing version the README names.

Output, <dir>/dist/<name>/:
- Config/*.xml: one <configs> per file name, holding every pack's patches in pack order;
- Config/Localization.csv: one header, every pack's records (read as CSV: a quoted field may hold a line break;
  blank lines dropped; a key in two packs stops the build);
- Resources/: every pack's bundle, unchanged. Items point at #@modfolder:Resources/<bundle>.unity3d, which resolves
  in the combined folder just as it did in the pack's own;
- UIAtlases/: every pack's icons (a file in two packs stops the build);
- SonjaArmorDyes.xml from the camo pack (tools/build_camos.py), in the mod's root folder, where LittleRedSonja's Never
  Enough Colors looks for it;
- ModInfo.xml (written last: tools/deploy.py treats a pack file newer than it as a stale combine) and README.txt.
A file in a pack's mod folder that isn't one of these stops the build, so nothing is silently dropped.
An armor set's "shared_pieces" (tools/armor_set.py: another pack's piece that also counts toward this set) are checked
against the built items: the piece must exist in another pack, sit in that slot and list this set's ArmorGroup.

tools/deploy.py installs the result and moves the packs it replaces (installed as separate mods) aside.
"""
import csv, io, json, os, re, shutil, sys
import xml.etree.ElementTree as ET

import deploy   # tools/deploy.py: the same staleness and version checks as a single-pack deploy

CONFIGS = re.compile(r"\A\s*<configs>(.*)</configs>\s*\Z", re.S)
CRLF = "\r\n"


def pack_mod(pack):
    """(mod name, built mod folder) of one pack."""
    dist = os.path.join(pack, "dist")
    names = os.listdir(dist) if os.path.isdir(dist) else []
    if len(names) != 1 or not os.path.isfile(os.path.join(dist, names[0], "ModInfo.xml")):
        sys.exit(f"ABORT: nothing built in {dist} (bash tools/vcpack.sh build {pack})")
    return names[0], os.path.join(dist, names[0])


def csv_records(text, where):
    """The file's CSV records as raw text (a record may span lines inside quotes), blank lines dropped."""
    recs, cur = [], None
    for line in text.replace(CRLF, "\n").split("\n"):
        cur = line if cur is None else cur + "\n" + line
        if cur.count('"') % 2 == 0:   # quotes balanced: the record is complete ("" inside a field counts twice)
            if cur.strip():
                recs.append(cur)
            cur = None
    if cur is not None:
        sys.exit(f"ABORT: {where}: a quoted field never closes")
    return recs


def csv_key(rec):
    return next(csv.reader(io.StringIO(rec)))[0]


def version_of(modinfo):
    m = re.search(r'<Version value="([^"]+)"', open(modinfo, encoding="utf-8").read())
    return m.group(1) if m else "?"


def xml_attr(s):
    return (s.replace("&", "&amp;").replace('"', "&quot;").replace("<", "&lt;").replace(">", "&gt;")
            .replace("\n", " "))


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    root = os.path.abspath(sys.argv[1])
    cfg = json.load(open(os.path.join(root, "combined.json"), encoding="utf-8"))
    name = cfg["name"]
    packs = [(p, *pack_mod(os.path.join(root, p))) for p in cfg["packs"]]
    needs = max(deploy.stage(os.path.join(root, p))[2] for p in cfg["packs"])

    xml_parts, loc_header, loc_rows, loc_keys = {}, None, [], {}
    copies = []   # (source file, path in the combined mod)
    for pack, mod, st in packs:
        for d, _, fs in os.walk(st):
            for f in fs:
                src = os.path.join(d, f)
                rel = os.path.relpath(src, st).replace(os.sep, "/")
                if rel in ("ModInfo.xml", "README.txt"):
                    continue
                if rel.startswith("Config/") and rel.count("/") == 1 and rel.endswith(".xml"):
                    text = open(src, encoding="utf-8").read().replace(CRLF, "\n")
                    ET.fromstring(text)   # each pack's file must parse on its own
                    m = CONFIGS.match(text)
                    if not m:
                        sys.exit(f"ABORT: {mod}/{rel} is not one plain <configs> element")
                    xml_parts.setdefault(rel, []).append((mod, m.group(1).strip("\n")))
                elif rel == "Config/Localization.csv":
                    recs = csv_records(open(src, encoding="utf-8").read(), f"{mod}/{rel}")
                    if not recs:
                        sys.exit(f"ABORT: {mod}/{rel} is empty")
                    if loc_header is None:
                        loc_header = recs[0]
                    elif recs[0] != loc_header:
                        sys.exit(f"ABORT: {mod}/{rel} has a different header: {recs[0]!r}")
                    for row in recs[1:]:
                        key = csv_key(row)
                        if key in loc_keys:
                            sys.exit(f"ABORT: localization key {key} is in both {loc_keys[key]} and {mod}")
                        loc_keys[key] = mod
                        loc_rows.append(row)
                elif rel.startswith("Resources/") or rel.startswith("UIAtlases/") or rel == deploy.DYE_LIST:
                    copies.append((src, rel))
                else:
                    sys.exit(f"ABORT: {mod}/{rel}: combine_packs.py doesn't know this file; add it to the tool")

    check_shared(root, packs)

    seen = {}
    for src, rel in copies:
        if rel in seen:
            sys.exit(f"ABORT: {rel} is in two packs ({seen[rel]} and {src})")
        seen[rel] = src

    out = os.path.join(root, "dist", name)
    if os.path.isdir(out):
        shutil.rmtree(out)
    os.makedirs(os.path.join(out, "Config"))
    for rel, parts in sorted(xml_parts.items()):
        body = (CRLF * 2).join(f"\t<!-- ===== {mod} ===== -->{CRLF}" + p.replace("\n", CRLF) for mod, p in parts)
        text = f"<configs>{CRLF}{body}{CRLF}</configs>{CRLF}"
        ET.fromstring(text.replace(CRLF, "\n"))
        open(os.path.join(out, rel), "w", encoding="utf-8", newline="").write(text)
    if loc_header is not None:
        open(os.path.join(out, "Config", "Localization.csv"), "w", encoding="utf-8", newline="").write(
            CRLF.join(r.replace("\n", CRLF) for r in [loc_header] + loc_rows) + CRLF)
    for src, rel in copies:
        dst = os.path.join(out, rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(src, dst)

    worn = [(mod, st) for _, mod, st in packs if os.path.isdir(os.path.join(st, "Config"))]      # not the camo tiles
    sets = [f"- {cfg_name(st)} {version_of(os.path.join(st, 'ModInfo.xml'))} (as a separate mod: {mod})" for mod, st in worn]
    if os.path.isfile(os.path.join(out, deploy.DYE_LIST)):
        n = len(ET.parse(os.path.join(out, deploy.DYE_LIST)).getroot().findall("Color"))
        sets += ["", "Dyes: with LittleRedSonja's Never Enough Colors installed too (not included), every piece of the five sets takes dyes: pick them in the",
                 f"Modify window. Its color list also gets {n} camo patterns from this pack (\"Camo ...\"), which show as real camo on this",
                 "pack's armor and on Visible Clothing's clothing, and as their average color on other armor. Needs Visible Clothing",
                 "1.10.0 or later."]
    readme = [f"{cfg['display_name']} {cfg['version']} by {cfg['author']}", "",
              cfg["description"], "",
              "For 7 Days to Die V3.2 and later. Requires the VisibleClothing mod, "
              f"{'.'.join(map(str, needs))} or later. Install: extract so you have",
              f"Mods/{name}/ModInfo.xml next to Mods/VisibleClothing/. Remove any of these separate pack folders",
              "you have installed: " + ", ".join(mod for mod, _ in worn) + " (otherwise their items are defined twice).", "",
              "Sets:"] + sets + ([""] + cfg["readme"] if cfg.get("readme") else [])
    open(os.path.join(out, "README.txt"), "w", encoding="utf-8", newline="").write(CRLF.join(readme) + CRLF)
    modinfo = (f'<?xml version="1.0" encoding="UTF-8"?>{CRLF}<xml>{CRLF}'
               f'\t<Name value="{xml_attr(name)}" />{CRLF}'
               f'\t<DisplayName value="{xml_attr(cfg["display_name"])}" />{CRLF}'
               f'\t<Version value="{xml_attr(cfg["version"])}" />{CRLF}'
               f'\t<Description value="{xml_attr(cfg["description"])}" />{CRLF}'
               f'\t<Author value="{xml_attr(cfg["author"])}" />{CRLF}'
               f'\t<Website value="{xml_attr(cfg.get("website", ""))}" />{CRLF}</xml>{CRLF}')
    open(os.path.join(out, "ModInfo.xml"), "w", encoding="utf-8", newline="").write(modinfo)
    n = sum(len(fs) for _, _, fs in os.walk(out))
    print(f"{name} {cfg['version']}: {len(packs)} packs, {n} files, {len(loc_rows)} localization rows -> {out}")


SLOT_EQUIP = {"head": "Head", "outfit": "Chest", "hands": "Hands", "feet": "Feet"}


def armor_set_of(root, pack):
    p = os.path.join(root, pack, "pack.json")      # the camo pack has none
    return (json.load(open(p, encoding="utf-8")).get("armor_set") or {}) if os.path.isfile(p) else {}


def check_shared(root, packs):
    """Every pack's armor_set "shared_pieces": built in another pack, in that slot, carrying this set's group."""
    built = {}   # item name -> (mod, EquipSlot, [ArmorGroup...])
    for _, mod, st in packs:
        p = os.path.join(st, "Config", "items.xml")
        if not os.path.exists(p):
            continue
        for it in ET.parse(p).getroot().iter("item"):
            props = {q.get("name"): q.get("value") for q in it.findall("property")}
            if "ArmorGroup" in props:
                built[it.get("name")] = (mod, props.get("EquipSlot"), props["ArmorGroup"].split(","))
    for pack, mod, _ in packs:
        aset = armor_set_of(root, pack)
        for slot, item in (aset.get("shared_pieces") or {}).items():
            got = built.get(item)
            if not got or got[0] == mod:
                sys.exit(f"ABORT: {mod}: shared piece {item} is not an armor piece of another pack in this mod")
            if got[1] != SLOT_EQUIP.get(slot):
                sys.exit(f"ABORT: {mod}: shared piece {item} ({got[0]}) is worn on {got[1]}, not {slot}")
            if aset["group"] not in got[2]:
                sys.exit(f"ABORT: {mod}: shared piece {item} ({got[0]}) has ArmorGroup {','.join(got[2])}, "
                         f"without {aset['group']}: add it to that piece's \"groups\" in its pack.json and rebuild")
            print(f"  {mod}: {item} from {got[0]} counts toward {aset['group']} ({slot})")
    # the other way round: a piece that also counts toward another set must be one of that set's shared_pieces, or
    # the set's ArmorGroupCount goes past its size and the bonus (Equals n) can never come on
    owner = {}   # group -> the shared pieces its set lists
    for pack, mod, _ in packs:
        aset = armor_set_of(root, pack)
        if aset.get("group"):
            owner[aset["group"]] = set((aset.get("shared_pieces") or {}).values())
    for item, (mod, _, groups) in built.items():
        for g in groups[1:]:
            if g not in owner:
                sys.exit(f"ABORT: {mod}: {item} counts toward {g}, which is no set's group in this mod")
            if item not in owner[g]:
                sys.exit(f"ABORT: {mod}: {item} counts toward {g}, but that set's \"shared_pieces\" doesn't list it")


def cfg_name(st):
    m = re.search(r'<DisplayName value="([^"]+)"', open(os.path.join(st, "ModInfo.xml"), encoding="utf-8").read())
    return m.group(1).replace(" (Visible Clothing pack)", "") if m else os.path.basename(st)


if __name__ == "__main__":
    main()
