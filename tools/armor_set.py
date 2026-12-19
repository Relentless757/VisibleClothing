"""Armor sets in a clothing pack: turn pack items into vanilla-style ARMOR pieces (armor slots, armor stats, mod slots,
a full-set bonus, crafting, loot and traders) instead of clothing. Called by tools/make_mod.py when pack.json has an
"armor_set" block; nothing else changes (models, fitting and the bundle are the same as for clothing).

pack.json:
  "armor_set": {
    "group": "groupMilitary",          // ArmorGroup shared by the pieces (the full-set bonus counts it)
    "class": "medium",                 // light | medium | heavy: base stats, penalties, tags, recipe copied from
                                       //   the vanilla template piece of the same slot (TEMPLATE below)
    "set_name": "Military",            // buff name "<set_name> Full Set Bonus"
    "set_text": "Issued to soldiers sent to hold the line.",
    "set_bonus": "recoil",             // a key of SET_BONUS
    "loot_prob": 0.3, "trader_prob": 0.3,
    "pieces": {"MilitaryHelmet": {"bonus": "stun"}, ...}   // pack item id -> piece bonus (a key of BONUS)
  }
  Each piece's item: "game_item" (the new armor item's name) and "new_item": {"name", "description"}.

The class template (base stats, penalties, tags, recipe) is read from YOUR game's Data/Config (GAME_DIR), so it
follows game updates and no game data lives in this repository.
"""
import os
import re
from xml.sax.saxutils import quoteattr

GAME_DIR = os.environ.get("GAME_DIR", r"F:\SteamLibrary\steamapps\common\7 Days To Die")
CONFIG = os.path.join(GAME_DIR, "Data", "Config")

TEMPLATE = {"light": "armorLumberjack", "medium": "armorCommando", "heavy": "armorRaider"}
MASTER = {"light": "armorLightMaster", "medium": "armorMediumMaster", "heavy": "armorHeavyMaster"}
SLOT = {"head": ("Helmet", "Head"), "outfit": ("Outfit", "Chest"), "shirt": ("Outfit", "Chest"),
        "hands": ("Gloves", "Hands"), "feet": ("Boots", "Feet")}
SOUNDS = {"Helmet": ("headwear_cloth_grab", "headwear_cloth_place"), "Outfit": ("outfit_cloth_grab", "outfit_cloth_place"),
          "Gloves": ("gloves_leather_grab", "gloves_leather_place"), "Boots": ("footwear_leather_grab", "footwear_leather_place")}

Q = 'tier="1,2,3,4,5,6"'
# piece bonuses: (effect group XML, display_value, ui_display entry) - all effects / display keys exist in vanilla
BONUS = {
    "stun": ('<passive_effect name="BuffResistance" operation="base_add" value=".02,.04,.061,.08,.1,.2" ' + Q +
             ' tags="buffInjuryStunned01"/>',
             '<display_value name="dStunResist" value=".02,.04,.06,.08,.1,.2" ' + Q + '/>',
             '<display_entry name="dStunResist" title_key="statStunResist" display_type="Percent" display_leading_plus="true"/>'),
    "carry": ('<passive_effect name="CarryCapacity" operation="base_add" value="1,2,3,4,5,10" ' + Q + '/>',
              '<display_value name="dCarryCapacity" value="1,2,3,4,5,10" ' + Q + '/>',
              '<display_entry name="dCarryCapacity" title_key="statCarryCapacity" display_leading_plus="true"/>'),
    "reload": ('<passive_effect name="ReloadSpeedMultiplier" operation="perc_add" value=".05,.1,.15,.2,.25,.5" ' + Q + '>'
               '<requirement name="HoldingItemHasTags" tags="gun"/></passive_effect>',
               '<display_value name="dReloadSpeedMul" value=".05,.1,.1499,.2,.25,.5" ' + Q + '/>',
               '<display_entry name="dReloadSpeedMul" title_key="xuiSkillReloadSpeed" display_type="Percent" display_leading_plus="true"/>'),
    # the vanilla Raider gloves' bonus: melee weapons and knuckles
    "melee": ('<passive_effect name="EntityDamage" operation="perc_add" value=".1,.2,.3,.4,.5,.6" ' + Q + '>'
              '<requirement name="HoldingItemHasTags" tags="meleeWeapon,knuckleSkill"/></passive_effect>',
              '<display_value name="dEntityDamage" value=".1,.2,.3,.4,.5,.6" ' + Q + '/>',
              '<display_entry name="dEntityDamage" title_key="statEntityMeleeWeaponDamage" display_type="Percent" display_leading_plus="true"/>'),
    "run_stamina": ('<passive_effect name="StaminaChangeOT" operation="perc_add" value=".02,.04,.06,.08,.1,.2" ' + Q +
                    ' tags="running"/>',
                    '<display_value name="dStaminaRegen" value=".02,.04,.06,.08,.1,.2" ' + Q + '/>',
                    '<display_entry name="dStaminaRegen" title_key="statStaminaRegenRunning" display_type="Percent" display_leading_plus="true"/>'),
    # the vanilla Assassin set's four bonuses (items.xml armorAssassin*), word for word
    # helmet: more damage crouched against what hasn't noticed you
    "sneak_damage": ('<requirement name="CVarCompare" cvar="_crouching" operation="Equals" value="1"/>'
                     '<requirement name="CVarCompare" cvar="_notAlerted" operation="GT" value="0" target="other"/>'
                     '<passive_effect name="DamageBonus" operation="base_add" value=".1,.2,.3,.4,.5,.6" ' + Q + '/>'
                     '<passive_effect name="EntityDamage" operation="perc_add" value=".1,.2,.3,.4,.5,.6" ' + Q + '/>',
                     '<display_value name="dEntityDamageSneak" value=".1,.2,.3,.4,.5,.6" ' + Q + '/>',
                     '<display_entry name="dEntityDamageSneak" title_key="statEntityDamageSneak" display_type="Percent" display_leading_plus="true"/>'),
    # outfit: crouched, harder to see (in the dark) and hear, faster, and enemies give up looking sooner
    "sneak": ('<requirement name="CVarCompare" cvar="_crouching" operation="Equals" value="1"/>'
              '<passive_effect name="LightMultiplier" operation="perc_add" value="-.05,-.1,-.14,-.18,-.22,-.3" ' + Q + '>'
              '<requirement name="CVarCompare" cvar="_lightlevel" operation="LTE" value="65"/></passive_effect>'
              '<passive_effect name="NoiseMultiplier" operation="perc_add" value="-.03,-.05,-.07,-.1,-.13,-.2" ' + Q + '/>'
              '<passive_effect name="CrouchSpeed" operation="perc_add" value=".02,.04,.06,.08,.1,.2" ' + Q + '/>'
              '<passive_effect name="EnemySearchDuration" operation="perc_add" value=".05,.1,.14,.18,.22,.3" ' + Q + '/>',
              '<display_value name="dSneakEffectiveness" value=".05,.1,.14,.18,.22,.3" ' + Q + '/>',
              '<display_entry name="dSneakEffectiveness" title_key="statSneakEffectiveness" display_type="Percent" display_leading_plus="true"/>'),
    # gloves: faster attacks with agility weapons and blades, faster fire with agility weapons and guns (vanilla's two
    # effect groups as one, each requirement on its own effect)
    "agility_speed": ('<passive_effect name="AttacksPerMinute" operation="perc_add" value=".02,.04,.06,.08,.1,.2" ' + Q + '>'
                      '<requirement name="HoldingItemHasTags" tags="attAgility,bladeSkill"/></passive_effect>'
                      '<passive_effect name="RoundsPerMinute" operation="perc_add" value=".02,.04,.06,.08,.1,.2" ' + Q + '>'
                      '<requirement name="HoldingItemHasTags" tags="attAgility,gun"/></passive_effect>',
                      '<display_value name="dAttackSpeed" value=".02,.04,.06,.08,.1,.2" ' + Q + '/>',
                      '<display_entry name="dAttackSpeed" title_key="statAttackSpeed" display_type="Percent" display_leading_plus="true"/>'),
    # boots: silent crouch-running, trash piles too. Vanilla shows it as dNoiseMultiplier, but light armor's card
    # (armorLight) already lists dNoiseMultiplier as "Noise Increase", so the value has its own name here
    "silent_crouch_run": ('<requirement name="CVarCompare" cvar="_crouching" operation="Equals" value="1"/>'
                          '<requirement name="EntityHasMovementTag" tags="running"/>'
                          '<passive_effect name="NoiseMultiplier" operation="perc_add" value="-.999"/>'
                          '<passive_effect name="SilenceBlockSteps" operation="base_set" value="1" tags="trashPile"/>',
                          '<display_value name="dSneakSprint" value="-100" ' + Q + '/>',
                          '<display_entry name="dSneakSprint" title_key="statSneakSprint" display_type="Percent" show_inverted="true"/>'),
}

# full-set bonuses: per lowest-quality tier 1..6, the buff's effects (value formatted in), the % shown, the text
SET_BONUS = {
    "recoil": dict(values=[.05, .1, .15, .2, .25, .3], text="Firearms kick {cvar(%s:0)}%% less.", effects=(
        '<passive_effect name="KickDegreesVerticalMin" operation="perc_add" value="-{v}" tags="gun"/>',
        '<passive_effect name="KickDegreesVerticalMax" operation="perc_add" value="-{v}" tags="gun"/>',
        '<passive_effect name="KickDegreesHorizontalMin" operation="perc_add" value="-{v}" tags="gun"/>',
        '<passive_effect name="KickDegreesHorizontalMax" operation="perc_add" value="-{v}" tags="gun"/>')),
    "reload": dict(values=[.05, .1, .15, .2, .25, .5], text="Reload firearms {cvar(%s:0)}%% faster.", effects=(
        '<passive_effect name="ReloadSpeedMultiplier" operation="perc_add" value="{v}"><requirement name="HoldingItemHasTags" tags="gun"/></passive_effect>',)),
    # vanilla's Lumberjack set bonus shape (StaminaLoss perc_add, tags primary + secondary = light and power attacks,
    # not jumping / swimming), for every melee weapon and knuckles
    "melee_stamina": dict(values=[.05, .1, .15, .2, .25, .3], text="Melee attacks use {cvar(%s:0)}%% less stamina.", effects=(
        '<passive_effect name="StaminaLoss" operation="perc_add" value="-{v}" tags="primary,secondary"><requirement name="HoldingItemHasTags" tags="meleeWeapon,knuckleSkill"/></passive_effect>',)),
    # the muffled armor mods' effect (vanilla item_modifiers.xml: NoiseMultiplier perc_add -.05 / -.1): all the noise
    # the player makes
    "stealth": dict(values=[.05, .1, .15, .2, .25, .3], text="Make {cvar(%s:0)}%% less noise.", effects=(
        '<passive_effect name="NoiseMultiplier" operation="perc_add" value="-{v}"/>',)),
    # the same at every quality, done by the Visible Clothing DLL (1.6.1+, StillCamo) for whoever has a buff tagged
    # vcStillCamo: crouched and still for 2 seconds while nothing targets you, nothing sees or hears you (vanilla AI
    # ignores you, your stealth light level is 0) until you move, turn or look around, stand up, make a noise or hurt
    # something; the buff buffVCStillHidden shows it
    "still_camo": dict(values=None, tags="vcStillCamo", effects=(),
                       text="Once nothing is after you, crouch and hold still for 2 seconds: no one can see or hear you "
                            "until you move, look around, stand up, make a noise, hurt something, or something spots "
                            "you."),
}


def _vanilla(file):
    p = os.path.join(CONFIG, file)
    assert os.path.exists(p), f"vanilla {file} not found under {CONFIG}: set GAME_DIR to your game folder"
    return open(p, encoding="utf-8").read()


BASE_DISPLAY = ("dStaminaChangeOT", "dNoiseMultiplier")
# what a vanilla armor class group is made of (rating, mod slots, crit resist, wear, penalties)
BASE_EFFECTS = {"ModSlots", "ModPowerBonus", "PhysicalDamageResist", "ElementalDamageResist", "BuffResistance",
                "DegradationMax", "DegradationPerUse", "Mobility", "StaminaChangeOT", "NoiseMultiplier",
                "HypothermalResist", "HyperthermalResist"}


def _first_group(item_xml):
    """The vanilla piece's class effect group (base stats, mod slots, penalties): its first <effect_group>, without
    the template set's own bonus parts that some pieces keep in it (Commando outfit: crit-healing trigger + its
    display; gloves: the damage display)."""
    m = re.search(r"<effect_group[^>]*>.*?</effect_group>", item_xml, re.S)
    g = re.sub(r'<effect_group name="[^"]*"', "<effect_group", m.group(0))
    g = re.sub(r"\s*<!--.*?-->", "", g, flags=re.S)
    g = re.sub(r"\s*<triggered_effect\b[^>]*/>", "", g)                       # self-closing first, then blocks
    g = re.sub(r"\s*<triggered_effect\b[^>]*[^/]>.*?</triggered_effect>", "", g, flags=re.S)
    g = re.sub(r'\s*<display_value name="(\w+)"[^>]*/>',
               lambda m_: m_.group(0) if m_.group(1) in BASE_DISPLAY else "", g)

    def keep(m_):
        """Class stats only: a whitelisted effect, and no tiered BuffResistance (the Raider helmet's own stun
        bonus sits in this group; the class one is untiered)."""
        name = re.search(r'name="(\w+)"', m_.group(0)).group(1)
        if name not in BASE_EFFECTS or (name == "BuffResistance" and "tier=" in m_.group(0)):
            return ""
        return m_.group(0)
    g = re.sub(r"\s*<passive_effect\b[^>]*/>", keep, g)
    g = re.sub(r"\s*<passive_effect\b[^>]*[^/]>.*?</passive_effect>", keep, g, flags=re.S)
    return g


def _template_piece(cls, slot_word):
    name = TEMPLATE[cls] + slot_word
    m = re.search(r'<item name="%s">.*?</item>' % name, _vanilla("items.xml"), re.S)
    assert m, f"vanilla item {name} not found"
    return name, m.group(0)


def _tags(item_xml, group_tag):
    t = re.search(r'<property name="Tags" value="([^"]*)"', item_xml).group(1).split(",")
    t = [x for x in t if not x.endswith("Bonus")]            # drop the template set's own bonus tag
    return ",".join(t + ([group_tag] if group_tag else []))


def item_body(cfg, it, indent="\t\t\t"):
    """Extra XML inside the armor item: armor properties + class effect group + piece bonus."""
    cls = cfg["class"]
    word, equip = SLOT[it["kind"]]
    _, vx = _template_piece(cls, word)
    bonus = BONUS[cfg["pieces"][it["id"]]["bonus"]]
    gi = it["game_item"]
    # the template piece's own sounds (heavy helmets/outfits are metal, and helmets have an impact sound); the table is
    # the fallback
    snd = re.findall(r'<property name="(Sound\w+)" value="([^"]*)"', vx) or \
        [("SoundPickup", SOUNDS[word][0]), ("SoundPlace", SOUNDS[word][1])]
    base = _first_group(vx)
    base = base.replace("</effect_group>", "\t" + bonus[1] + "\n\t</effect_group>")
    rows = [f'<property name="DisplayType" value="{gi}"/>',
            f'<property name="ArmorGroup" value="{cfg["group"]}"/>',
            f'<property name="Tags" value="{_tags(vx, None)}"/>',
            f'<property name="EquipSlot" value="{equip}"/>',
            # in the cosmetics window like vanilla armor: Visible Clothing 1.3.0+ gives VisibleClothingCosmetic items a
            # cosmetic id, so scrapping a piece unlocks it (without an id it would sit there locked forever)
            '<property name="IsCosmetic" value="true"/>',
            '<property name="VisibleClothingCosmetic" value="true"/>'] + \
        [f'<property name="{k}" value="{v}"/>' for k, v in snd]
    body = "\n".join(indent + r for r in rows) + "\n"
    body += "\n".join(indent + ln.strip() if ln.strip().startswith("<") else ln for ln in base.splitlines()) + "\n"
    body += f"{indent}<effect_group>\n{indent}\t{bonus[0]}\n{indent}</effect_group>\n"
    return body


def master(cfg):
    return MASTER[cfg["class"]]


def config_files(cfg, items):
    """{file name: XML} for the add-on's Config: buffs, recipes, progression, loot, traders, ui_display."""
    group, setn = cfg["group"], cfg["set_name"]
    buff = f"buff{group[0].upper()}{group[1:]}SetBonus".replace("buffGroup", "buff")
    cv = f".{setn.lower()}FSBDisplay"
    sb = SET_BONUS[cfg["set_bonus"]]
    pieces = [it for it in items if it["id"] in cfg["pieces"]]
    out = {}
    # ---- buffs: the set trigger (vanilla shape, appended to buffStatusCheck02) + the bonus buff
    groups = []
    for q, v in enumerate(sb["values"] or [], 1):
        eff = "\n".join("\t\t\t\t" + e.format(v=v) for e in sb["effects"])
        groups.append(
            f'\t\t<effect_group>\n\t\t\t<requirement name="ArmorGroupLowestQuality" group_name="{group}" operation="Equals" value="{q}"/>\n'
            f'\t\t\t\t<triggered_effect trigger="onSelfBuffStart" action="ModifyCVar" cvar="{cv}" operation="set" value="{round(v * 100)}"/>\n'
            f'\t\t\t\t<triggered_effect trigger="onSelfBuffUpdate" action="ModifyCVar" cvar="{cv}" operation="set" value="{round(v * 100)}"/>\n'
            f'\t\t\t\t<triggered_effect trigger="onSelfBuffRemove" action="RemoveCVar" cvar="{cv}"/>\n{eff}\n\t\t</effect_group>')
    tags = f'\n\t\t\t<tags value="{sb["tags"]}"/>' if sb.get("tags") else ""   # a child element, not an attribute
    out["buffs.xml"] = f"""<configs>
\t<!-- generated by Visible Clothing's tools/armor_set.py -->
\t<append xpath="/buffs/buff[@name='buffStatusCheck02']">
\t\t<!-- *** {setn.upper()}_FULL_SET_BONUS -->
\t\t<effect_group>
\t\t\t<triggered_effect trigger="onSelfBuffUpdate" action="RemoveBuff" buff="{buff}">
\t\t\t\t<requirement name="ArmorGroupCount" group_name="{group}" operation="LTE" value="{len(pieces) - 1}"/>
\t\t\t\t<requirement name="HasBuff" buff="{buff}"/>
\t\t\t</triggered_effect>
\t\t\t<triggered_effect trigger="onSelfBuffUpdate" action="AddBuff" buff="{buff}">
\t\t\t\t<requirement name="ArmorGroupCount" group_name="{group}" operation="Equals" value="{len(pieces)}"/>
\t\t\t\t<requirement name="!HasBuff" buff="{buff}"/>
\t\t\t</triggered_effect>
\t\t</effect_group>
\t</append>
\t<append xpath="/buffs">
\t\t<buff name="{buff}" name_key="{buff}Name" description_key="{buff}Desc" tooltip_key="{buff}Tooltip" icon="ui_game_symbol_armor_iron" icon_color="255,255,255">
\t\t\t<stack_type value="ignore"/>{tags}
\t\t\t<display_value_key value="Bonus"/>
\t\t\t<display_value value="xxx"/>
{''.join('	' + g.replace(chr(10), chr(10) + '	') + chr(10) for g in groups)}\t\t</buff>
\t</append>
</configs>
"""
    # ---- recipes: the vanilla template piece's recipe, renamed
    rx = _vanilla("recipes.xml")
    recs = []
    for it in pieces:
        word, _ = SLOT[it["kind"]]
        tname = TEMPLATE[cfg["class"]] + word
        m = re.search(r'<recipe name="%s".*?</recipe>' % tname, rx, re.S)
        assert m, f"vanilla recipe {tname} not found"
        recs.append("\t" + m.group(0).replace(f'name="{tname}"', f'name="{it["game_item"]}"').replace("\n", "\n\t"))
    out["recipes.xml"] = "<configs>\n\t<append xpath=\"/recipes\">\n" + "\n".join("\t" + r.replace("\n", "\n\t") for r in recs) + \
                         "\n\t</append>\n</configs>\n"
    # ---- progression: unlocked with the vanilla armor of the same class (craftingArmor, Armor 11+), quality tiers
    names = ",".join(it["game_item"] for it in pieces)
    icon = pieces[0]["game_item"]
    out["progression.xml"] = f"""<configs>
\t<insertBefore xpath="/progression/crafting_skills/crafting_skill[@name='craftingArmor']/effect_group">
\t\t<display_entry icon="{icon}" name_key="{group}Craft" has_quality="true" unlock_level="11,20,40,60,80,100">
\t\t\t<unlock_entry item="{",".join(it["game_item"] for it in pieces if SLOT[it["kind"]][0] == "Outfit") or icon}" unlock_tier="1" recipes="{names}"/>
\t\t</display_entry>
\t</insertBefore>
\t<append xpath="/progression/crafting_skills/crafting_skill[@name='craftingArmor']/effect_group">
\t\t<passive_effect name="RecipeTagUnlocked" operation="base_set" level="11,100" value="1" tags="{names}"/>
\t\t<passive_effect name="CraftingTier" operation="base_add" level="20,40,60,80,100" value="1,2,3,4,5" tags="{names}"/>
\t</append>
</configs>
"""
    # ---- loot + traders: items next to vanilla armor (each keeps groupAllArmor's quality template)
    lp, tp = cfg.get("loot_prob", 0.3), cfg.get("trader_prob", 0.3)
    out["loot.xml"] = "<configs>\n\t<append xpath=\"/lootcontainers/lootgroup[@name='groupAllArmor']\">\n" + \
        "".join(f'\t\t<item name="{it["game_item"]}" prob="{lp}"/>\n' for it in pieces) + "\t</append>\n</configs>\n"
    tg = {"light": "groupArmorLight", "medium": "groupArmorMedium", "heavy": "groupArmorHeavy"}[cfg["class"]]
    out["traders.xml"] = f"<configs>\n\t<append xpath=\"/traders/trader_item_groups/trader_item_group[@name='{tg}']\">\n" + \
        "".join(f'\t\t<item name="{it["game_item"]}" quality="1,6" prob="{tp}"/>\n' for it in pieces) + "\t</append>\n</configs>\n"
    # ---- item cards: the class display + the piece bonus line
    base_disp = {"light": "armorLight", "medium": "armorMediumNew", "heavy": "armorHeavy"}[cfg["class"]]
    out["ui_display.xml"] = "<configs>\n\t<append xpath=\"/ui_display_info/item_display\">\n" + "".join(
        f'\t\t<item_display_info display_type="{it["game_item"]}" display_group="groupAttire" extends="{base_disp}">\n'
        f'\t\t\t{BONUS[cfg["pieces"][it["id"]]["bonus"]][2]}\n\t\t</item_display_info>\n' for it in pieces) + "\t</append>\n</configs>\n"
    return out


def localization_rows(cfg):
    group, setn = cfg["group"], cfg["set_name"]
    buff = f"buff{group[0].upper()}{group[1:]}SetBonus".replace("buffGroup", "buff")
    sb = SET_BONUS[cfg["set_bonus"]]
    cv = f".{setn.lower()}FSBDisplay"
    esc = lambda s: '"' + s.replace("\r\n", "\n").replace("\n", "\\n").replace('"', '""') + '"'
    line = sb["text"] % cv if "%s" in sb["text"] else sb["text"].replace("%%", "%")
    text = (cfg.get("set_text", "") + "\n\n" if cfg.get("set_text") else "") + line
    return [f"{buff}Name,buffs,Buff,,,{esc(setn + ' Full Set Bonus')}",
            f"{buff}Desc,buffs,Buff,,,{esc(text)}",
            f"{buff}Tooltip,buffs,Buff,,,{esc(setn + ' Full Set Bonus Active')}",
            f"{group}Craft,progression,Crafting,,,{esc(setn + ' Armor')}"]
