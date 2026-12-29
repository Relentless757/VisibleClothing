"""Write a clothing pack's add-on mod folder: <pack>/dist/<name>/ (see tools/vc_pack.py, docs/MAKING_CLOTHING.md).

VC_PACK=<pack folder> python tools/make_mod.py

  ModInfo.xml
  Config/items.xml          SDCS model data per item; new items are created (Extends an existing clothing item)
  Config/item_modifiers.xml items with a "modifier" block: mods installed in a helmet that show on the character
                            (Visible Clothing 1.7.0+, src/HelmetMods.cs), see modifiers_xml()
  Config/Localization.csv   names / descriptions of new items (a mod's Localization.txt is never loaded)
  Config/<anything>.xml     copied from <pack>/Config/ (recipes, loot, ...)
  Resources/<name>.unity3d  from unity/BundleOut/
  README.txt

The add-on has no DLL: Visible Clothing (installed alongside) hides the clothing under armor, swaps in the game's
shader and fits hats to every head.
"""
import json
import os
import shutil
import sys
from xml.sax.saxutils import quoteattr

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vc_pack

if not vc_pack.PACK:
    sys.exit("set VC_PACK=<pack folder> (the base mod's XML is hand-written: Mod/VisibleClothing/Config/items.xml)")

P = vc_pack.PACK
NAME = vc_pack.NAME
DIST = vc_pack.DIST
BUNDLE_FILE = NAME + ".unity3d"
AS = P.get("armor_set")           # armor pieces instead of clothing (tools/armor_set.py)
if AS:
    import armor_set


def sdcs(it):
    part = vc_pack.PART_OF_KIND[it["kind"]]
    rows = [("Prefab", f"#@modfolder:Resources/{BUNDLE_FILE}?gear{{sex}}{it['id']}"),
            ("TransformName", part),
            ("Excludes", it.get("excludes") or "")]
    if it.get("hair_mask"):
        rows.append(("HairMaskType", it["hair_mask"]))
    if it.get("facial_hair_mask"):
        rows.append(("FacialHairMaskType", it["facial_hair_mask"]))
    body = "\n".join(f'\t\t\t<property name="{k}" value={quoteattr(v)}/>' for k, v in rows)
    return f'\t\t<property class="SDCS">\n{body}\n\t\t</property>'


def skin_xml(it, indent="\t\t"):
    """VisibleClothingSkin: base-body vertices the garment hides (tools/skin_cover.py); Visible Clothing 1.4.0+ drops
    the body triangles under them while the item is drawn, so skin can't poke through. One property per sex and part:
    "<vertex count>:<base64 bitmask>"."""
    if not it.get("hide_skin"):
        return ""
    path = os.path.join(vc_pack.OUT, f"{it['id']}_skin.json")
    if not os.path.exists(path):
        sys.exit(f"{it['id']}: hide_skin is set but {path} is missing (the build runs tools/skin_cover.py)")
    data = json.load(open(path))
    rows = [f'{indent}\t<property name="{sex}_{part}" value="{m["n"]}:{m["bits"]}"/>'
            for sex in ("male", "female") for part, m in sorted(data.get(sex, {}).items())]
    if not rows:
        return ""
    return f'{indent}<property class="VisibleClothingSkin">\n' + "\n".join(rows) + f"\n{indent}</property>\n"


def under_mask_xml(it, indent="\t\t"):
    """Which vertices of a helmet's mesh go away while a gas mask is on (a helmet mod with a model), and which while
    none is:
      "under_mask"      -> VisibleClothingMasked: gives way to a mask (the ghillie hood's balaclava and goggles, a
                           visor in its closed position, a chin strap)
      "only_with_mask"  -> VisibleClothingUnmasked: shows only with a mask (the same visor in its raised position);
                           needs Visible Clothing 1.13.0
    Each is a point [x, y, z] or a list of them (Unity meters, on the male fit's reference head: the nose tip is about
    0, 1.675, 0.13), or {"male": [...], "female": [...]} where small pieces lie close together; the whole connected
    piece nearest to a point goes. The vertex order is the bundle's, from the mesh
    data tools/pack_unity.py wrote for Unity."""
    if not it.get("under_mask"):
        if it.get("only_with_mask"):
            sys.exit(f"{it['id']}: \"only_with_mask\" needs \"under_mask\" too")
        return ""
    import base64
    import numpy as np
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    rows = {"under_mask": [], "only_with_mask": []}
    for sex in ("male", "female"):
        d = json.load(open(os.path.join(vc_pack.UNITY_DIR, "Data", f"{it['id']}_{sex}.json")))
        P = np.array(d["verts"]).reshape(-1, 3)
        T = np.concatenate([np.array(s["tris"]).reshape(-1, 3) for s in d["subs"]])
        _, weld = np.unique(np.round(P, 5), axis=0, return_inverse=True)      # UV seams split vertices
        weld = weld.reshape(-1)
        E = weld[T]
        n = weld.max() + 1
        _, lab = connected_components(coo_matrix((np.ones(2 * len(E)), (np.r_[E[:, 0], E[:, 0]],
                                                                        np.r_[E[:, 1], E[:, 2]])), shape=(n, n)))
        lab = lab[weld]
        gone = {}
        for key, xml in rows.items():
            at = it.get(key)
            if not at:
                continue
            at = np.array(at[sex] if isinstance(at, dict) else at, float).reshape(-1, 3)
            near = [np.linalg.norm(P - a, axis=1) for a in at]
            far = [f"{list(a)} ({d.min() * 1000:.0f} mm)" for a, d in zip(at, near) if d.min() > 0.03]
            if far:
                sys.exit(f"{it['id']}: \"{key}\": nothing of the {sex} mesh near {', '.join(far)}")
            picked = [lab[d.argmin()] for d in near]
            if len(set(picked)) < len(picked):
                sys.exit(f"{it['id']}: \"{key}\": two points pick the same piece of the {sex} mesh")
            hide = gone[key] = np.isin(lab, picked)
            share = hide[T].all(1).mean()
            if share > 0.5:
                sys.exit(f"{it['id']}: \"{key}\" picks {share:.0%} of the {sex} mesh's triangles")
            bits = np.packbits(hide, bitorder="little").tobytes()
            xml.append(f'{indent}\t<property name="{sex}" value="{len(P)}:{base64.b64encode(bits).decode()}"/>')
            print(f"  {it['id']} {sex}: {int(hide.sum())} of {len(P)} vertices ({share:.0%} of the triangles) "
                  + ("give way to a mask" if key == "under_mask" else "show only with a mask"))
        n_gone = {k: int(v.sum()) for k, v in gone.items()}
        if sex == "male":
            n_male = n_gone
        elif n_gone != n_male:
            print(f"  !! {it['id']}: male and female don't drop the same number of vertices ({n_male}, {n_gone}): check the points")
        if len(gone) == 2 and (gone["under_mask"] & gone["only_with_mask"]).any():
            sys.exit(f"{it['id']}: a piece is in both \"under_mask\" and \"only_with_mask\"")
    return "".join(f'{indent}<property class="{cls}">\n' + "\n".join(rows[key]) + f"\n{indent}</property>\n"
                   for key, cls in (("under_mask", "VisibleClothingMasked"), ("only_with_mask", "VisibleClothingUnmasked")) if rows[key])


def modifiers_xml(items):
    """item_modifiers.xml for the items with a "modifier" block:
      "modifier": {"name", "description",                 // docs/MAKING_CLOTHING.md, "Helmet mods"
                   "installable_tags": "gasMaskHelmet",   // item tags it can be installed in (armor_set "tags")
                   "modifier_tags": "gasMask",            // one mod per tag in an item
                   "radiation_resist": [75, 79, 83, 87, 91, 95],   // percent at quality 1 to 6, optional
                   "metro_mask": "text",                  // works as a mask of the GP-9 Gas Mask mod too, see metro_xml()
                   "properties": {...}}                   // more item properties
    The model is the item's SDCS class, as for clothing. radiation_resist writes the game's own stat
    (ElementalDamageResist, tag radiation; Visible Clothing makes it work on radiation buffs, src/RadiationResist.cs)
    and the value shown on the item card, per quality, and makes the mod show its quality like vanilla's quality mods
    (ShowQuality; QualityMin 1 lifts mods from saves made before it had quality to 1). Quality comes from the loot
    container's and the trader's own rules; a crafted mod is quality 1 (6 with Crafting
    Progression off), as in vanilla."""
    out = ["<configs>",
           f"\t<!-- {P.get('display_name', NAME)}: generated by Visible Clothing's tools/make_mod.py. Needs the",
           "\t     VisibleClothing mod 1.7.0 or later (it draws the mods on the character). -->",
           '\t<append xpath="/item_modifiers">']
    for it in items:
        m, gi = it["modifier"], it["game_item"]
        props = [("CustomIcon", gi), ("DescriptionKey", gi + "Desc")] + \
            ([("ShowQuality", "true"), ("QualityMin", "1")] if m.get("radiation_resist") else []) + \
            [(k, str(v)) for k, v in (m.get("properties") or {}).items()]
        out += [f'\t\t<item_modifier name={quoteattr(gi)} installable_tags={quoteattr(m["installable_tags"])} '
                f'modifier_tags={quoteattr(m["modifier_tags"])} blocked_tags="noMods" type="attachment">',
                '\t\t\t<property name="Extends" value="modGeneralMaster" param1="CustomIcon"/>']
        out += [f'\t\t\t<property name="{k}" value={quoteattr(v)}/>' for k, v in props]
        out += ["\t" + sdcs(it).replace("\n", "\n\t")]
        r = m.get("radiation_resist")
        if r:
            assert isinstance(r, list) and len(r) == 6 and all(0 < x <= 100 for x in r) and r == sorted(r), \
                f"{it['id']}: radiation_resist {r!r} is not six percentages, quality 1 to 6"
            q = 'tier="1,2,3,4,5,6"'
            out += ['\t\t\t<effect_group>',
                    f'\t\t\t\t<passive_effect name="ElementalDamageResist" operation="base_add" value="{",".join(f"{x:g}" for x in r)}" {q} tags="radiation"/>',
                    f'\t\t\t\t<display_value name="dRadiationResist" value="{",".join(f"{x / 100:g}" for x in r)}" {q}/>',
                    "\t\t\t</effect_group>"]
        out.append("\t\t</item_modifier>")
    return "\n".join(out + ["\t</append>"] + metro_xml(items) + ["</configs>"]) + "\n"


METRO_VC = "1.12.0"      # the first Visible Clothing that knows the GP-9 Gas Mask mod (src/MetroMaskLink.cs)
METRO_IF = f"\t<if cond=\"mod_loaded('MetroGasMask') and mod_version('VisibleClothing') &gt;= version({METRO_VC.replace('.', ',')})\">"


def metro_xml(items):
    """Helmet mods with "metro_mask" work like Brotteil's GP-9 Gas Mask when that mod is installed: put on and taken off in the
    radial menu (hold F), a filter that runs out, a visor that cracks. Its DLL does the work, with the actions its own mask has;
    Visible Clothing tells it about masks in helmets (the property MetroMask). Without that mod nothing changes.
    "metro_mask" is the text added to the description. The visor's 50 hits are for the mask alone: an installed mod's effects also
    count for the helmet, so they are tied to a tag only the mask has. Radiation is only kept out while
    this mask is on, with a filter that has air left and a visor that isn't shattered."""
    out = []
    for it in items:
        m = it["modifier"]
        if not m.get("metro_mask"):
            continue
        x = f"/item_modifiers/item_modifier[@name='{it['game_item']}']"
        act = lambda trigger, mode, sound="": f'\t\t\t\t<triggered_effect trigger="{trigger}" action="MetroMask, MetroGasMask" mode="{mode}"' + \
            (f' sound="{sound}"' if sound else "") + "/>"
        out += [f'\t\t<set xpath="{x}/property[@name=\'DescriptionKey\']/@value">{it["game_item"]}MetroDesc</set>',
                f'\t\t<append xpath="{x}">',
                '\t\t\t<property name="MetroMask" value="true"/>',
                '\t\t\t<property name="Tags" value="vcGasMask"/>',
                '\t\t\t<property name="RepairTools" value="resourceRepairKit"/>',
                '\t\t\t<property name="DegradationBreaksAfter" value="false"/>',
                '\t\t\t<effect_group tiered="false">',
                '\t\t\t\t<passive_effect name="DegradationMax" operation="base_set" value="50" tags="vcGasMask"/>',
                act("onSelfItemActivate", "on", "metroMaskOn"), act("onSelfItemDeactivate", "off", "metroMaskOff"),
                act("onSelfEquipStart", "equip"), act("onSelfEquipStop", "unequip"),
                "\t\t\t</effect_group>",
                '\t\t\t<effect_group>',
                '\t\t\t\t<display_value name="dMetroFramingResist" value=".1,.2,.3,.4,.5,.6" tier="1,2,3,4,5,6"/>',
                "\t\t\t</effect_group>", "\t\t</append>"]
        if m.get("radiation_resist"):
            out += [f'\t\t<append xpath="{x}/effect_group[passive_effect/@name=\'ElementalDamageResist\']">',
                    '\t\t\t<requirement name="IsItemActive"/>',
                    '\t\t\t<requirement name="CVarCompare" cvar="$MetroFilter" operation="GT" value="0"/>',
                    '\t\t\t<requirement name="CVarCompare" cvar="$MetroMaskBroken" operation="LT" value="1"/>', "\t\t</append>"]
    return ["\t<!-- Brotteil's GP-9 Gas Mask: these masks use its filters -->", "\t<conditional>", METRO_IF] + out + \
        ["\t</if>", "\t</conditional>"] if out else []


def metro_items_xml():
    """items.xml for a pack of nothing but helmet mods: its filters can also be used from the toolbelt with such a mask."""
    return "\n".join(["<configs>", "\t<!-- Brotteil's GP-9 Gas Mask: a filter fits a gas mask in the helmet too, not only the GP-9 -->",
                      "\t<conditional>", METRO_IF,
                      "\t\t<setattribute xpath=\"/items/item[@name='metroFilter']//requirement[@name='WornItems' and @tags='metroMask']\" "
                      "name=\"name\">WearsGasMask, VisibleClothing</setattribute>",
                      "\t</if>", "\t</conditional>", "</configs>"]) + "\n"


def gears_xml(gears, items):
    """pack.json "gears": an existing item (the game's biome gear) drawn as a whole outfit when the player shows it (Visible
    Clothing 1.8.0+, src/BiomeGear.cs): right-click its slot on the character screen.
      {"game_item": "biomeWeatherItem4", "body": "<outfit item>", "head": ..., "hands": ..., "feet": ...,
       "cloth_colliders": "Hips,LeftUpLeg,...",      which of the character's capsules push the outfit's cloth (default all)
       "hides_attached": "tempPrefab_gridBackpack"}  something big on its back: models hung on the player whose names start like
                                                     this (RE Inventory's worn backpack) aren't drawn while it shows (1.9.0+)
    The body is the item's SDCS class; the other pieces go in VisibleClothingGear, drawn along with it."""
    if not gears:
        return []
    # Without the DLL the game would draw every worn gear's body and hide the whole character under it: no Visible Clothing,
    # an older one, or EAC on (the game then skips mods with a DLL, not this pack)
    out = ["\t<conditional>", f"\t<if cond=\"mod_version('VisibleClothing') &gt;= version({gear_vc(gears, items).replace('.', ',')})\">"]
    modeled = {g["game_item"] for g in gears}
    if "biomeWeatherItem1" in modeled:
        out += ["\t<!-- the other three extend the Smoke Gear: they must not inherit its outfit -->"] + \
               [f"\t<setattribute xpath=\"/items/item[@name='biomeWeatherItem{i}']/property[@name='Extends']\" name=\"param1\">"
                "SDCS,VisibleClothingGear</setattribute>" for i in (2, 3, 4)]
    for g in gears:
        gi = g["game_item"]
        rows = [(k, f"#@modfolder:Resources/{BUNDLE_FILE}?gear{{sex}}{g[k]}") for k in ("head", "hands", "feet") if g.get(k)]
        if g.get("cloth_colliders"):
            rows.append(("cloth_colliders", g["cloth_colliders"]))
        if g.get("hides_attached"):
            rows.append(("hides_attached", g["hides_attached"]))
        out += [f"\t<append xpath=\"/items/item[@name='{gi}']\">", sdcs(items[g["body"]]),
                '\t\t<property class="VisibleClothingGear">'] + \
               [f'\t\t\t<property name="{k}" value={quoteattr(v)}/>' for k, v in rows] + ["\t\t</property>", "\t</append>"]
    return out + ["\t</if>", "\t</conditional>"]


def gear_vc(gears, items):
    """The oldest Visible Clothing that can show these gears."""
    if any(it.get("panel_gap") for it in items.values()):
        return "1.11.1"         # coat fronts that lift with the thighs (GearSwingRig.Lift), 1.11.1: straps in front of them stay on the belt
    return "1.9.0" if any(g.get("hides_attached") for g in gears) else "1.8.0"


DYE_VC = "1.10.0"      # the first Visible Clothing that paints dyes (src/GearDyes.cs)


def dyes_xml(items):
    """Pieces that take dye (pack.json: "dye_slots" on the item, "dyes" for its textures): the tag Never Enough Colors looks
    for and how many squares its panel shows. Only with that mod and a Visible Clothing that can paint them."""
    by = {}
    for it in items:
        if it.get("dye_slots"):
            assert P.get("dyes"), f"{it['id']}: dye_slots without \"dyes\" in pack.json"
            by.setdefault(int(it["dye_slots"]), []).append(it["game_item"])
    if not by:
        return []
    names = lambda g: " or ".join(f"@name='{x}'" for x in g)
    out = ["\t<!-- LittleRedSonja's Never Enough Colors: these pieces can be dyed -->", "\t<conditional>",
           f"\t<if cond=\"mod_loaded('LittleRedSonja_NeverEnough') and mod_version('VisibleClothing') &gt;= version({DYE_VC.replace('.', ',')})\">",
           f"\t\t<csv xpath=\"/items/item[{names([x for g in by.values() for x in g])}]/property[@name='Tags']/@value\" op=\"add\">SonjaArmor</csv>"]
    for n, g in sorted(by.items()):
        out += [f"\t\t<append xpath=\"/items/item[{names(g)}]\">", f"\t\t\t<property name=\"SonjaDyeSlots\" value=\"{n}\"/>", "\t\t</append>"]
    return out + ["\t</if>", "\t</conditional>"]


def items_xml(items, gears=(), all_items=None):
    out = ["<configs>",
           f"\t<!-- {P.get('display_name', NAME)}: generated by Visible Clothing's tools/make_mod.py. Needs the",
           "\t     VisibleClothing mod (it hides clothing under armor, uses the game's shader, fits hats to each head). -->"]
    for it in items:
        gi = it["game_item"]
        new = it.get("new_item")
        armor = AS and it["id"] in AS["pieces"]
        if new:
            ext = armor_set.master(AS, it) if armor else new["extends"]
            props = [("Extends", ext), ("CustomIcon", new.get("icon", gi if armor else new["extends"]))]
            if new.get("icon_tint"):
                props.append(("CustomIconTint", new["icon_tint"]))
            if new.get("description"):
                props.append(("DescriptionKey", gi + "Desc"))
            for k, v in (new.get("properties") or {}).items():
                props.append((k, str(v)))
            pl = "\n".join(f'\t\t\t<property name="{k}" value={quoteattr(v)}/>' for k, v in props)
            if armor:   # armor slot, stats, mod slots, piece bonus (tools/armor_set.py)
                pl += "\n" + armor_set.item_body(AS, it).rstrip("\n")
            out += [f"\t<append xpath=\"/items\">",
                    f"\t\t<item name={quoteattr(gi)}>",
                    pl,
                    "\t" + sdcs(it).replace("\n", "\n\t"),
                    skin_xml(it, "\t\t\t").rstrip("\n"),
                    under_mask_xml(it, "\t\t\t").rstrip("\n"),
                    "\t\t</item>",
                    "\t</append>"]
        else:
            # an existing clothing item: replace whatever model it had (also Visible Clothing's own, which loads
            # first: keep this mod's folder name sorting after "VisibleClothing")
            sx = skin_xml(it).rstrip("\n")
            # drop an earlier pack's skin mask too (made for that pack's model, not this one). One remove: it always
            # matches (the item has SDCS), and the game logs every remove that matches nothing
            out += [f"\t<remove xpath=\"/items/item[@name='{gi}']/property[@class='SDCS' or @class='VisibleClothingSkin']\"/>"]
            out += [f"\t<append xpath=\"/items/item[@name='{gi}']\">",
                    sdcs(it),
                    sx,
                    "\t</append>"]
    out += gears_xml(gears, all_items)
    out += dyes_xml(items)
    out.append("</configs>")
    return "\n".join(ln for ln in out if ln != "") + "\n"


def localization(items):
    rows = ["Key,File,Type,UsedInMainMenu,NoTranslate,english"]
    # line breaks in a text become the game's literal \n (a raw newline would end the CSV row)
    esc = lambda s: (lambda t: '"' + t.replace('"', '""') + '"' if ("," in t or '"' in t) else t)(
        s.replace("\r\n", "\n").replace("\n", "\\n"))
    for it in items:
        new = it.get("new_item") or it.get("modifier")
        if not new:
            continue
        kind = "item_modifiers,Mod" if it.get("modifier") else "items,Item"
        rows.append(f"{it['game_item']},{kind},,,{esc(new.get('name', it['game_item']))}")
        if new.get("description"):
            rows.append(f"{it['game_item']}Desc,{kind},,,{esc(new['description'])}")
        if new.get("metro_mask"):
            rows.append(f"{it['game_item']}MetroDesc,{kind},,,{esc(new['description'] + chr(10) * 2 + new['metro_mask'])}")
    for key, text in (P.get("localization") or {}).items():     # texts of the pack's own Config files
        rows.append(f"{key},ui_display,Item stat,,,{esc(text)}")
    if AS:
        rows += armor_set.localization_rows(AS)
    return "\n".join(rows) + "\n" if len(rows) > 1 else None


def main():
    its = vc_pack.items()
    gears = P.get("gears", [])
    in_gear = {g[k] for g in gears for k in ("body", "head", "hands", "feet") if g.get(k)}
    for i in in_gear:
        assert i in its and not its[i].get("game_item"), f"gears: {i} must be an item of this pack without a game_item of its own"
    drawn = [it for it in its.values() if not it.get("merge_into") and it["id"] not in in_gear]   # pants merged into an outfit have no item
    for it in drawn:
        assert it.get("game_item"), f"{it['id']}: set game_item (an existing clothing item or a new item's name)"
    for sub in ("Config", "Resources", "UIAtlases"):   # generated output: nothing from an earlier build may linger
        if os.path.isdir(os.path.join(DIST, sub)):
            shutil.rmtree(os.path.join(DIST, sub))
    os.makedirs(os.path.join(DIST, "Config"), exist_ok=True)
    if AS:
        print(f"  armor set: class template and recipes from {armor_set.CONFIG}")
    os.makedirs(os.path.join(DIST, "Resources"), exist_ok=True)
    open(os.path.join(DIST, "ModInfo.xml"), "w", encoding="utf-8").write(
        '<?xml version="1.0" encoding="UTF-8"?>\n<xml>\n'
        f'\t<Name value={quoteattr(NAME)} />\n'
        f'\t<DisplayName value={quoteattr(P.get("display_name", NAME))} />\n'
        f'\t<Version value={quoteattr(P.get("version", "1.0.0"))} />\n'
        f'\t<Description value={quoteattr((P.get("description", "") + " Requires the Visible Clothing mod.").strip())} />\n'
        f'\t<Author value={quoteattr(P.get("author", ""))} />\n'
        f'\t<Website value={quoteattr(P.get("website", ""))} />\n</xml>\n')
    mods = [it for it in drawn if it.get("modifier")]
    wear = [it for it in drawn if not it.get("modifier")]
    if wear or gears:
        open(os.path.join(DIST, "Config", "items.xml"), "w", encoding="utf-8").write(items_xml(wear, gears, its))
    metro = any(it["modifier"].get("metro_mask") for it in mods)
    if metro and (wear or gears):
        sys.exit("metro_mask: a pack with worn items too needs metro_items_xml() merged into items_xml()")
    if metro:
        open(os.path.join(DIST, "Config", "items.xml"), "w", encoding="utf-8").write(metro_items_xml())
    if mods:
        open(os.path.join(DIST, "Config", "item_modifiers.xml"), "w", encoding="utf-8").write(modifiers_xml(mods))
    loc = localization(drawn)
    lp = os.path.join(DIST, "Config", "Localization.csv")   # the only name the game reads from a mod (3.2-3.4)
    if loc:
        open(lp, "w", encoding="utf-8").write(loc)
    elif os.path.exists(lp):
        os.remove(lp)
    extra = os.path.join(vc_pack.PACK_DIR, "Config")   # the pack's own XML (recipes, loot, progression, ...)
    if os.path.isdir(extra):
        for f in os.listdir(extra):
            if f.lower() in ("items.xml", "item_modifiers.xml", "localization.csv", "localization.txt"):
                print(f"  {f} in {extra} ignored: generated from pack.json (put extra items in another file)")
                continue
            shutil.copy2(os.path.join(extra, f), os.path.join(DIST, "Config", f))
    if AS:   # an armor set: buffs, recipes, progression, loot, traders, item cards (tools/armor_set.py)
        for f, xml in armor_set.config_files(AS, list(its.values())).items():
            if os.path.exists(os.path.join(extra, f)):
                sys.exit(f"{f}: both pack Config/{f} and the armor set write it; merge yours into another file")
            open(os.path.join(DIST, "Config", f), "w", encoding="utf-8").write(xml)
    atlas = os.path.join(vc_pack.PACK_DIR, "UIAtlases")   # item icons: <pack>/UIAtlases/ItemIconAtlas/<item>.png
    if os.path.isdir(atlas):
        shutil.copytree(atlas, os.path.join(DIST, "UIAtlases"), dirs_exist_ok=True)
    src = os.path.join(vc_pack.ROOT, "unity", "BundleOut", vc_pack.BUNDLE)
    if os.path.exists(src):
        shutil.copy2(src, os.path.join(DIST, "Resources", BUNDLE_FILE))
    else:
        print(f"  no bundle yet ({src}): run the build first")
    open(os.path.join(DIST, "README.txt"), "w", encoding="utf-8").write(
        f"{P.get('display_name', NAME)} {P.get('version', '1.0.0')} by {P.get('author', '')}\n\n"
        f"A{'n armor' if AS else ' clothing'} pack for Visible Clothing (7 Days to Die V3.2 and later). Requires the "
        f"VisibleClothing mod installed too{f', version {gear_vc(gears, {i['id']: i for i in P['items']})} or later' if gears else ''}.\n"
        f"Install: extract so you have Mods/{NAME}/ModInfo.xml next to Mods/VisibleClothing/.\n")
    print(f"mod written: {DIST} ({len(drawn)} items" + (f", {len(gears)} gear" if gears else "") + ")")


if __name__ == "__main__":
    main()
