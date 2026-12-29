# Making your own visible clothing

Visible Clothing is also a framework. With it installed, **any** item in a clothing slot (head, chest, hands, feet)
that has a model gets the same treatment as the built-in clothing:

- hidden while armor in the matching slot is drawn; shown when that slot is empty or the armor is set to **Hidden**
  in the cosmetics menu;
- materials named `VC_*` are switched to the game's own character shader (vanilla lighting, every graphics API,
  vanilla first-person collar clipping);
- hats that carry per-head blend shapes are fitted to the character's head (16 faces per sex);
- while a visible outfit is drawn, vanilla boots switch to their short-shaft variant so pants can go over them;
- full gloves can hide the hand underneath (`Excludes` = `hands`).

Your add-on is a normal mod folder (XML + an asset bundle) that **requires Visible Clothing**. It has no DLL of its
own. Name it `VisibleClothing_<Something>` so it loads after Visible Clothing (mods load in folder-name order).

There are three ways to make one.

| Route | You need | Good for |
|---|---|---|
| [A. XML only](#a-xml-only-reuse-a-model) | a text editor | new items that reuse a Visible Clothing model |
| [B. Clothing pack tools](#b-clothing-pack-tools-recommended) | Blender, Unity, this repository, your game | your own 3D models |
| [C. Your own pipeline](#c-your-own-unity-pipeline-the-conventions) | Unity + your own tools | experienced modders |

---

## A. XML only: reuse a model

See [`examples/XmlOnlyExample`](../examples/XmlOnlyExample) (a ready mod: copy `VisibleClothing_XmlExample` into
`Mods`). A new item `Extends` an existing clothing item (so it sits in that clothing slot) and points its `SDCS`
model at Visible Clothing's bundle:

```xml
<append xpath="/items">
  <item name="clothingHeadXmlExampleBalaclava">
    <property name="Extends" value="clothingHeadT1"/>
    <property name="CustomIcon" value="clothingHeadT3"/>
    <property class="SDCS">
      <property name="Prefab" value="#@modfolder(VisibleClothing):Resources/VisibleClothing.unity3d?gear{sex}ClothingHeadT3"/>
      <property name="TransformName" value="head"/>
      <property name="Excludes" value=""/>
      <property name="HairMaskType" value="None"/>
      <property name="FacialHairMaskType" value="None"/>
    </property>
  </item>
</append>
```

Models in Visible Clothing's bundle (`{sex}` becomes `Male` / `Female`):

| Slot | Prefab | TransformName |
|---|---|---|
| Head | `gear{sex}ClothingHeadT1` (beanie), `T2` (beanie), `T3` (balaclava) | `head` |
| Chest | `gear{sex}ClothingOutfitT1`, `T2`, `T3` (shirt + pants) | `bodyVC` |
| Hands | `gear{sex}ClothingHandsT1` (fingerless), `T2`, `T3` | `handsVC` |
| Feet | `gear{sex}ClothingFeetT1`, `T2`, `T3` | `feetVC` |

---

## B. Clothing pack tools (recommended)

A **pack** is a folder with a `pack.json`, your models and a fitting file. The tools fit your models to the game's
body, skin them, make the female versions, build the asset bundle and write the add-on mod for you.
See [`examples/ExamplePack`](../examples/ExamplePack).

### One-time setup

1. Install Blender 5.x, Unity **2022.3.62f2** (Unity Hub), Git for Windows (Git Bash), Python 3 with
   `pip install numpy scipy pillow UnityPy`.
2. Clone this repository. If Blender, Unity or the game are not at the default paths, set `BLENDER`, `UNITY` and
   `GAME_DIR` (see the top of `tools/vcpack.sh`).
3. Read the vanilla bodies, the 32 heads and the boots from **your own** game install (nothing from the game is in
   this repository; this writes `_work/`, which is never committed):
   ```bash
   bash tools/extract_game_data.sh
   ```

### Workflow

All commands run in **Git Bash** from the repository folder, with the game closed when installing.

1. **Create a pack**
   ```bash
   bash tools/vcpack.sh new packs/MyPack VisibleClothing_MyPack
   ```
   Put your models in `packs/MyPack/models/`: `<id>.fbx`, textures in `<id>.fbm/` (the layout Tripo and most
   exporters produce: base color, normal, roughness, metallic are found by name). Edit `pack.json` (see below).
2. **Make the fitting file**
   ```bash
   bash tools/vcpack.sh fitting packs/MyPack
   ```
   Open `packs/MyPack/fitting.blend`. Every item is in the **Clothing Male** collection, roughly placed on its body
   slot. Fit each one onto the body: move, rotate, scale, sculpt, proportional-edit, modifiers (applied on build).
   - The head is **White 04**. Fit hats to it: every other face gets the hat morphed onto its own shape.
   - Keep a few millimetres between cloth and skin.
   - Gloves: one glove on the **left** hand is enough; the right one is mirrored automatically. Both is fine too.
   - Female versions are made automatically from the male fit. To fit one yourself, show *Body Female*, put a copy
     of the item (same name) in **Clothing Female**.
   - Running `fitting` again later only adds items that are not in the file yet.
3. **Build**
   ```bash
   bash tools/vcpack.sh build packs/MyPack --raw            # --raw: exactly your shape
   bash tools/vcpack.sh build packs/MyPack                  # or: plus automatic clean-up and layering
   bash tools/vcpack.sh build packs/MyPack MyHat --raw      # only some items
   ```
   The add-on mod is written to `packs/MyPack/dist/<name>/`.
4. **Install and test**: `bash tools/vcpack.sh install packs/MyPack` (or add `--install` to `build`). New items are in
   the creative menu; give them recipes / loot with your own XML in `packs/MyPack/Config/` (copied into the mod).
5. Optional checks without the game: `tools/pose_test.py` (posed renders: fist, arms up, stride, ...).
6. Optional, several packs as one mod: write `packs/combined.json` (`name`, `display_name`, `author`, `version`,
   `description`, and `packs`: the pack folders in the order the game loaded them as separate mods),
   build each pack, then `python tools/combine_packs.py packs`. It writes `packs/dist/<name>/` with every pack's XML
   patches in that order, one Localization.csv, and every pack's bundle and icons unchanged (items keep pointing at
   `#@modfolder:Resources/<pack bundle>`). `python tools/deploy.py packs --go` installs it and moves the separately
   installed packs aside; deploy.py refuses a single pack while a combined mod carrying its bundle is installed.

Without `--raw` the build also: pushes cloth out of the skin, keeps layering (shirts over the head and their pants,
pants over boots and shoes, shirt sleeves over every glove, `under` garments pulled under), closes slits between separate shirt panels, and adds
fist clearance to gloves. Hats always skip the seam closing; gloves only get pushed out where they are inside the skin. Even with `--raw`, shirt
sleeve ends that are inside a glove are pushed out over it (`over_gloves`).

### `pack.json`

```jsonc
{
  "name": "VisibleClothing_MyPack",   // mod folder + bundle name (keep the VisibleClothing_ prefix)
  "display_name": "My Pack", "author": "you", "version": "1.0.0", "description": "...", "website": "",
  "items": [ { ...item... } ]
}
```

| Item key | Meaning |
|---|---|
| `id` | unique name, letters / digits; the prefabs are `gearMale<id>` / `gearFemale<id>` |
| `kind` | `head`, `outfit` / `shirt` (chest), `pants`, `hands`, `feet` |
| `model` | model file, default `models/<id>.fbx`; several meshes are joined |
| `textures` | texture folder, default `models/<id>.fbm` (else the fitting file's image, matte). Maps found by name: `*_basecolor`, `*_normal`, `*_roughness`, `*_metallic`, `*_opacity`, and `*_occlusion` (ambient occlusion, into the RMOE map's B; without it, none) |
| `texture_size` | the largest size its textures are imported at (e.g. `2048` for small pouches merged into an outfit, which would otherwise get the outfit's 4096). Headgear, gloves and boots get 2048 unless this says otherwise (`4096` for gloves with fine detail) |
| `texture_from` | the `id` of another item of the pack whose texture this one is drawn with (a reshaped copy of it with the same UVs, e.g. the Army Combat light carrier's shirt, tucked under its straps). The texture is stored once; this item gets no `textures` of its own |
| `game_item` | the item this model is for: an existing clothing item, or the name of a new one |
| `new_item` | create `game_item`: `{"extends": "clothingHeadT1", "name": "...", "description": "...", "icon": "...", "icon_tint": "ff0000", "properties": {"EconomicValue": "300"}}` |
| `hair_mask` | `Full` (all hair), `Hat` (the game's hat hair), `None` (no hair, e.g. balaclava) |
| `facial_hair_mask` | `Full` or `None` |
| `excludes` | body parts to hide while worn, e.g. `hands` for full gloves (vanilla gloves do this) |
| `merge_into` | the outfit `id` this item's mesh is drawn with (one chest-slot model), or a list of ids: pants under a shirt, or one shirt + pants shared by several outfits that differ only in what is worn over them (the Army Combat carriers). The item gets no game item or icon of its own; its texture is stored once in the bundle and its mesh is added to each outfit's prefab, also for `hide_skin`. Without it pants are their own chest item |
| `over` | items this one is fitted over (e.g. a shirt over its pants): `["MyPants"]`, base items work too (`ClothingPantsT2`) |
| `under` | items this one is pulled under (e.g. a tucked shirt under its pants, a balaclava under shirts) |
| `over_gloves` | shirts and outfits: `false` = don't push the sleeve ends out over the gloves (a vest or plate carrier with no sleeves). Default `true`: Visible Clothing's three glove liners, the pack's own gloves and those of the packs in `"worn_with"` (pack.json top level: `["../OtherPack"]`, other pack folders whose built gloves are worn with this pack's outfits; their `build/out` is read, not rebuilt, so rebuild this pack after refitting those gloves) |
| `strings` | `true`: small loose pieces at the front of the waist get cloth physics (drawstrings) |
| `cloth` | fitting-file pieces (`from_fitting_blend.py`): part of the mesh swings as Unity Cloth, e.g. a helmet's nape drape: `{"group": "<vertex group: the faces to simulate>", "freedom": "<vertex group: 0 = fixed .. 1 = loose>", "max_distance": 0.06}` (m a freedom-1 vertex may move), optional `"outer": "<vertex group: the outer side only>"`. A modeled flap with thickness (outer side, inner side, rim) keeps only its outer side, drawn two-sided (in 3.5 only with Visible Clothing 1.8.0+: older versions show its inside as a hole there); the rest of the mesh stays skinned. `"name": "cape"`: a further cloth piece of the same outfit gets its own renderer and `max_distance` (merge it in as an item of its own; the first one needs no name). `"sheet": true`: the piece is modeled as one layer (a coat's skirt, a cape), so every face of the group is simulated. `"solver": 240` (steps per second, default 120) and `"inertia": [0.2, 0.5]` (how much of the player's speed and acceleration it feels, default 0.5 and 0.8) calm a piece that clips. **Unity's cloth overshoots these limits, sideways too**, so leave about 2 cm of room under a loose piece and check it with `tools/cloth_probe.py`, which plays the built outfit with the real cloth. Without `outer` or `sheet` the build works the sides out from the shape (each face and the face behind it go to opposite sides, smooth neighbors to the same side) and stops if more than 1% of the triangles come out doubled or a hole opens: then paint `outer`. Needs Visible Clothing 1.5.0+ (keeps the piece drawn when the game turns cloth off, e.g. in a vehicle). Each particle gets `maxDistance = freedom x max_distance` and a backstop along its normal, so the flap swings out but can't sag in. Unity Cloth ignores blend shapes: the per-head hat shapes don't move the flap, so keep its fixed edge away from the head (RIOT: at most 3.8 mm off). See `packs/RIOTArmor/README.md` |
| `swing` | fitting-file pieces merged into an outfit: a hard piece that hangs from its object's origin and swings there, `{"parent": "Hips", "max_angle": 40}`. 30 or more hangs freely, less is clipped on and only wobbles. Needs Visible Clothing 1.8.0+ |
| `first_person_top` | outfits with bulky shoulders: height in m (e.g. `1.42`) above which everything out to the shoulder caps is marked to be left out in first person, as vanilla marks its gear. Default: only what is near the neck. Since 1.11.1 the top of a sleeve stays all the same (see First person below) |
| `fixed_shape` | heads that hide the character's own head (`excludes` head): no per-head blend shapes |
| `neck_tight`, `neck_gap` | hats: the neck below `Neck + neck_tight` m hugs the skin at `neck_gap` m (so collars cover it) |
| `rough_min`, `no_metal`, `metal_ok` | texture: minimum roughness (default 0.7), ignore the metallic map, keep a metallic map that is mostly metal (ignored otherwise) |
| `grain` | texture came out smooth / plastic: add fabric grain on the 3D surface, `{"mm": 1.2, "strength": 1.0}` |
| `upscale` | maps smaller than this (e.g. `4096`, for a whole outfit on one 2048 Tripo map) are AI-upscaled (albedo + normal; `tools/ai_upscale.py`, needs a Python with torch + spandrel and an upscale model: `VC_UPSCALE_PY`, `VC_UPSCALE_MODEL`). `grain` also takes `"rough_floor": null` to keep the map's own roughness |
| `hide_skin` | `true` (outfits, gloves, boots that enclose the skin): the build marks the base-body vertices the garment fully encloses (`tools/skin_cover.py`, writes `build/out/<id>_skin.json`) and the item gets a `VisibleClothingSkin` property; Visible Clothing 1.4.0+ then drops those body triangles while the item is drawn, so skin can't poke through when a joint bends. Skin near openings (collar, cuffs, a vest hem) stays; visible patches the garment encloses (an armpit crease, a gap between shells) are filled in, but so is any opening narrower than about 4-8 cm (slit, lacing, a small cutout or tear), so set `"skin_fill": false` on an item with deliberate openings like that. Check it with `blender -b --factory-startup -P tools/skin_cover.py -- --preview <folder>` (hidden vertices red) |
| `single_sided` | `true`: draw the garment's faces once instead of adding an inward copy of each (the default, since a Tripo garment can be an open shell). Halves its vertices and triangles. Only for a **closed** shell wound outward: the build checks every edge (shared by exactly two triangles walking it opposite ways) and every piece's volume, and stops if either fails, since an open edge or an inside-out piece would show as a hole. `tools/uv_decimate.py` leaves meshes in that state. Cloth parts stay two-sided; jute cards are always drawn from both sides by their material. Not with a glass material map: splitting the glass off opens the rest of the part, and the check stops the build. An item merged into an outfit (`merge_into`) goes by its own setting. `"unchecked"`: drawn once without the check, for small hard models whose faces are known to look outward but that aren't closed. See "Slimming a dense garment" |
| `skin_fill` | default `true`; `false` keeps every patch some ray sees out of (no enclosed-patch filling, see `hide_skin`) |
| `gap` | build without `--raw`: minimum distance from the skin (m) |
| `model` | also a Tripo **GLB** (`models/<id>.glb` is found on its own when there is no `.fbx`): its maps are pulled out of the GLB (`tools/glb_textures.py`) |
| `clip_z` | `[zmin, zmax]`: keep only the model's faces whose center lies in that raw height range. One model split into two items, e.g. a jumpsuit into a shirt (`clip_z: [0.515, 9]`, `over` the pants) and pants (`clip_z: [-9, 0.565]`, `merge_into` the shirt); overlap the ranges a little |
| `one_boot` | feet: the model is one boot (toe along X); its mirror image is added as the other foot (the model's own boot goes on the right foot) |
| `helmet` | head: a rigid helmet instead of a cap fitted by box: `{"shell_z": raw z of the shell rim, "wide": shell width / skull width (1.55), "clear": gap over the crown (m), "dy": front/back shift, "crown": 0.07}`. Loose pieces wholly below `shell_z` (a chin strap hanging free) are dropped. Use with `"kind_over": {"loose": 9.0}` so the fit never pulls the shell in |
| `over_boots` | pants: `false` = don't push the hems out over vanilla boots (tucked); pair with `"under": ["<your boots>"]` to pull the hems inside your own boots |
| `kind_over` | overrides of the fit's per-kind settings, e.g. `{"loose": 9.0}` (never pull in) |
| `vest` | outfit / shirt: `true` = a vest or plate carrier (worn over a shirt item merged into it): every vertex takes the torso skin's weights without any arm bone (upper arm, forearm, hand and their helpers, the deltoid ones too) or the neck, so side panels and armholes stay on the body when an arm lifts. Without it, the parts near the arms follow them like sleeves |
| `legs` | outfit / shirt: the model has trouser legs (a one-piece uniform, a jumpsuit). Below the hips each side is skinned like pants, to its own leg's bones only, blending into the torso skinning over 10 cm above the hips (`LEGS_BLEND`); higher up the torso keeps the skin's own-side hip weights. Without it an outfit takes no leg bones and the trousers stay rigid while the legs walk |
| `first_person` | merged pieces: `false` = left out in first person (a harness with an air tank). With a mod that shows your own body in first person, connected parts that reach above 1.2 m or sit behind the back go; what's on the belt stays. A `swing` piece goes or stays as a whole |
| `glass_as_painted` | see-through parts: `true` = the texture's own colors and the `*_opacity` map as they are (smoked glass) instead of the clear tint |
| `rigid_bone` | every vertex follows this one bone, e.g. `"Head"` for a gas mask: a hard piece must not bend with the jaw or the neck |
| `follow_face` | head: for a piece worn on the face that also stands well off it (a gas mask with its canister). It moves with each of the 16 faces as a whole, instead of the hat rule, which leaves whatever is more than 4.5 cm from the head where it was; then nothing sinks under any face's skin. `"smooth"` for a piece of several layers (hood, mask, helmet): what has to move out of the skin takes its surroundings along. `{"soft": {"male": [[x, y, z], ...], "female": [...]}, "fade": [top, bottom]}` for a hard helmet: nothing bends but the connected pieces at those points (a chin strap), from not at all above the height `top` to fully below `bottom` |
| `modifier` | makes `game_item` a **helmet mod** instead of something worn, see "Helmet mods" |
| `under_mask` | head, armor sets: `[x, y, z]`, a point on the piece of this helmet that goes away while a helmet mod with a model is worn in it (Unity meters on the male fit; the nose tip is about `[0, 1.675, 0.13]`). The whole connected piece at that point is dropped: the ghillie hood's balaclava and goggles under a gas mask. Several pieces: a list of points, or `{"male": [...], "female": [...]}` with points for each fit |
| `only_with_mask` | head, armor sets, with `under_mask` (Visible Clothing 1.13.0+): the other way around, pieces that show **only** while a mask is on. For a visor that goes up: model it twice, closed and raised, with a point on the closed one in `under_mask` and one on the raised one here. Same format |
| `dye_slots` | 1 to 4: how many dyes this piece takes with LittleRedSonja's Never Enough Colors (needs the pack's `dyes`), see "Dyes and camo" |

**Helmet mods** (Visible Clothing 1.7.0+). An item with a `modifier` block becomes an `item_modifier`: installed in a
helmet, its model is drawn on the character with the helmet, in third person and in the inventory preview, for other
players too. Example: `packs/GasMasks`.
```jsonc
{"id": "GasMaskMilitary", "kind": "head", "game_item": "modArmorGasMaskMilitary", "facial_hair_mask": "None",
 "rigid_bone": "Head", "follow_face": true,
 "modifier": {"name": "...", "description": "...",
              "installable_tags": "gasMaskHelmet",   // which items take it: an item tag
              "modifier_tags": "gasMask",            // only one mod with this tag per item
              "radiation_resist": [75, 79, 83, 87, 91, 95],   // optional, percent at quality 1 to 6
              "properties": {"EconomicValue": 1500, "TraderStageTemplate": "modsTier2"}}}
```
A helmet takes it when it has the tag: `"tags": ["gasMaskHelmet"]` in the piece's `armor_set` entry. It is drawn only
with a helmet that has the tag, so not under a cosmetic without it, and not when the helmet is set to Hidden.
`radiation_resist` uses the game's own radiation resistance stat, which vanilla never applies to radiation buffs; the
DLL does (`src/RadiationResist.cs`), for any item that has it: damage only, no timers. The mod then has quality levels
like vanilla's quality mods: found in loot and at traders at any level those allow, crafted at 1 by default (6 with
Crafting Progression off). Loot, traders, recipes and the item card go in the pack's `Config/`; texts for them go in
pack.json `"localization": {"key": "English text"}`.
**Saves:** the game can't read past a stored or installed item mod whose item no longer exists (it misreads the rest of
that inventory or container). Tell players to get rid of every such mod before they remove the pack or go back to a
version without it.

`"metro_mask": "<text>"` in the `modifier` block (Visible Clothing 1.12.0+) makes the mod work as a mask of Brotteil's GP-9 Gas Mask when that mod
is installed: on and off in the radial menu, filters, a visor that cracks. The text is added to the description. See `metro_xml()` in
`tools/make_mod.py`.

**Armor sets.** With an `armor_set` block the items become vanilla-style **armor** (armor slots, stats, mod slots,
quality, a full-set bonus, crafting, loot and traders) instead of clothing; models and fitting are unchanged. The class
base stats and recipes are copied from the vanilla piece of the same slot in *your* game (`GAME_DIR`): light =
Lumberjack, medium = Commando, heavy = Raider. Piece bonuses and set bonuses are listed in `tools/armor_set.py`.
Among them are vanilla Assassin armor's four, word for word: `sneak_damage` (helmet), `sneak` (outfit),
`agility_speed` (gloves) and `silent_crouch_run` (boots). The set bonus `steady_aim` lowers firearm spread while
aiming down the sights (SpreadMultiplierAiming, like the vanilla scope and laser mods). The set bonus `still_camo` needs Visible Clothing 1.6.1+
(`deploy.py` checks): the set buff carries the tag `vcStillCamo`, and the DLL then hides a wearer who crouches and
holds still for 2 seconds while nothing targets them (no living entity but players and drones has them as its attack
or revenge target).
Vanilla AI ignores them and their stealth light level reads 0, so AI that judges sight by light (SCore's NPCs) doesn't
see them either. It ends when they move, turn or look around (5 degrees), stand up, make a noise the AI would hear,
hurt something (a melee swing has no AI noise, so a hit counts as one), or something targets them anyway.
While it lasts the buff `buffVCStillHidden` ("Hidden") shows.
The pieces show in the cosmetics window like vanilla armor (scrap one to unlock it): Visible Clothing 1.3.0+ gives
armor with `VisibleClothingCosmetic=true` (set by `armor_set.py`) an id in the game's cosmetic table.
The id is a hash of the item name, so **never rename a released piece**. On V3.2/3.3 a save whose player wears a
cosmetic the game no longer knows (pack removed or piece renamed) fails to load that player's equipment
(KeyNotFoundException in Equipment.Read); V3.4+ clears the slot with a warning. Clear pack cosmetics first.

```jsonc
"armor_set": {"group": "groupMilitary", "class": "medium", "set_name": "Military", "set_text": "...",
              "set_bonus": "recoil", "tier": 3,
              "pieces": {"MilitaryHelmet": {"bonus": "stun"}, "MilitaryOutfit": {"bonus": "carry"}, ...}}
```
A piece can override the set's class (`"pieces": {"ArmyCombatOutfitHeavy": {"bonus": "carry", "class": "heavy"}}`:
one set in several weights) and count toward other sets too (`"groups": ["groupArmyCombat"]`: the item's
ArmorGroup becomes `groupGhillie,groupArmyCombat`, and the game counts the worn piece once in each group; the
cosmetics window files it under the first, so the window's Apply Set from the other set leaves it out). The full set is one piece per slot, so a set with two helmets or three
outfits needs any one of them. A set that borrows another pack's pieces lists them by slot,
`"shared_pieces": {"hands": "armorGhillieGloves", "feet": "armorGhillieBoots"}`, and `tools/combine_packs.py`
stops unless those pieces are built in another pack of the combined mod, in that slot, with this set's group.
`tier` (1-3) uses vanilla's tier gates: loot `ProbT<tier>` (T3: none below loot stage 146, as likely as a vanilla
armor piece from 184) and the trader stage template `baseTier<tier>` (T3: trader stage 100+). Packs without a tier
keep the old flat `loot_prob` / `trader_prob` (default 0.3). Optional: `"craftable": false` (no recipes or crafting
skill entry), `"traders": false` (not sold), and `"loot": "military"` (only in vanilla's military footlockers,
shelves and goods piles, army trucks, soldier zombie backpacks and air drops, at the tier template times `veryLow`:
5% each time one of those loot groups is rolled, which is once per vanilla container; the default `"armor"` puts the
pieces in `groupAllArmor` with vanilla armor).
Each piece keeps `game_item` (the new armor item's name) and `new_item` (`name`, `description`). Icons go in
`<pack>/UIAtlases/ItemIconAtlas/<game_item>.png` (copied into the mod).

Replacing an **existing** item's look (e.g. `clothingHeadT1`) also works: leave out `new_item`. The add-on removes
the item's previous model data and adds yours, so it must load after Visible Clothing (the `VisibleClothing_` name
prefix does that).

---

### Pins, seams and biome gear

- A vertex group named `bone:<Bone>` in the fitting file (e.g. `bone:Hips` on a belt) moves that share of the skin weight
  onto the bone: 1 = rigid with it, 0 = the automatic weights.
- `stiff:<any name>` (e.g. `stiff:buckle`): all points of the group share their mean weights, so a buckle or a gauge doesn't
  bend with the cloth under it. Applied before the `bone:` pins.
- `Swing` on a piece with pack.json `"swing"`: the share of the swing each point takes, for something held at its ends (a hose:
  0 at both ends, 1 in the middle, pinned with `bone:` groups). Without the group the whole piece swings.
- `Panel Left` / `Panel Right` on the loose part of a long coat (Visible Clothing 1.11.0+): the front that lies on the thigh when the leg
  comes up. 0 at the belt and toward the sides, 1 in front of the thigh. Each side gets a hinge at the belt that turns up just as far as the
  leg needs (`GearSwingRig.Lift` in `src/BiomeGear.cs`). Don't pin a coat to the thighs instead: every crouch squeezes it between belt and leg and the pockets
  crumple. The item needs `"panel_gap"`: how far the coat hangs in front of the trousers (m, about 0.012; smaller lifts it earlier and higher), and
  takes `"panel_wide"`: how much further out to the side the front sits once it lies on the leg (m, 0.025 without it; more when the trousers have
  bulky pockets on the side of the thigh). `packs/BiomeGear/scripts/panels.py`
  makes the groups.
- `on:<Item>` (e.g. `on:CoatSkirt`): points that lie on that item's cloth, such as pockets and buttons on a coat's loose part. They
  move as the cloth under them. Keep the cloth right under them still (`Freedom` 0). A strap end that hangs from the belt in front of the coat takes
  `"swing": {"parent": "Panel Left"}`: its top stays on the belt and it points to where it lies on the lifted coat (1.11.1+). Start it behind the belt, with
  `Swing` 0 and `bone:Hips` 1 down to the belt's lower edge.
- The game's capsules push a cloth even where it is pinned, but not what lies on it. With panels, leave the thighs out of `"cloth_colliders"` and
  make the hidden top of the trousers slimmer (`panels.py`, `slim`).
- Top level `"seams": [["Coat", "Gloves", "Boots", "Hood"]]`: items cut from one surface. At the points they share they
  get the same skin weights and normals, so the cuts stay closed when the body bends. With `single_sided` they are checked
  together; `"seams_sheets": 1` lets that many pieces be open (a patch lying on the coat).
- Top level `"gears"` gives a biome gear item an outfit the player can show or hide with a right-click on its slot (Visible
  Clothing 1.8.0+): `{"game_item": "biomeWeatherItem4", "body": "Coat", "head": "Hood", "hands": "Gloves", "feet":
  "Boots", "cloth_colliders": "Hips,LeftUpLeg,RightUpLeg"}`. The pieces get no items of their own. Give the body
  `"excludes": "head,body,hands,feet"` and `"hair_mask": "None"`; leave `head` out of it if the face shows through a visor (then
  give the head piece `"follow_face": true`). While it shows, armor and clothing aren't drawn.
- `"hides_attached": "tempPrefab_gridBackpack"` in a gear (Visible Clothing 1.9.0+): it has something big on its back, so
  models hung on the player whose names start like this (here RE Inventory's worn backpack) aren't drawn while it shows.
  In plain XML: an `SDCS` class (`TransformName` `bodyVC`) plus a `VisibleClothingGear` class on the item.
- `tools/gear_motion.py` previews a gear pack in motion (run, turn, crouch, jump) without the game. `tools/cloth_probe.py` plays a motion on the built
  prefab in Unity, with `BG_MOTION=<file>` the game's own animations, recorded in the running game.

### Material maps (per-part roughness, metal, see-through parts)

Tripo bakes one roughness map that barely tells a knee pad from the trousers, so a whole outfit reads as one cloth.
A pack item can have a **material map**, `<pack>/materials/<id>_material.png`: a color-coded image in the item's UV
space that says which real material each texel is. The build (`tools/prep_textures.py`) gives each material its own
roughness and metallic (Tripo's roughness only varies it a little inside a material), puts fabric `grain` only on
the soft materials, and brightens metal a little:

| Material | Color | Roughness | Metallic | Grain | For |
|---|---|---|---|---|---|
| fabric | 128,128,128 | 0.88 | 0 | full | woven uniform cloth |
| nylon | 60,110,210 | 0.74 | 0 | half | Cordura vests and pouches, webbing straps, belts |
| velcro | 160,60,200 | 0.96 | 0 | strong | hook-and-loop panels |
| leather | 150,90,40 | 0.60 | 0 | light | palms, boot uppers |
| rubber | 45,45,45 | 0.82 | 0 | faint | soles, cushions, elastic |
| plastic | 235,200,40 | 0.48 | 0 | none | pads, shells, holsters, buckles, polymer magazines |
| metal | 220,60,50 | 0.40 | 0.9 | none | buckles, rivets, zippers, eyelets, steel magazines |
| tape | 90,210,200 | 0.42 | 0.35 | faint | duct tape |
| lens | 250,140,220 | 0.10 | 0 | none | opaque glossy lenses (goggles) |
| glass | 255,255,255 | 0.04 | 0 | none | **see-through** (a visor): its own submesh |
| suede | 190,120,170 | 0.84 | 0 | half | napped leather: glove palms |
| clothtape | 200,180,120 | 0.70 | 0 | light | cloth / gaffer tape (no foil, unlike `tape`) |

`glass` triangles are split into their own submesh (`tools/pack_unity.py`) with a Standard **Transparent** material
(`VCGlass_*`, Unity's `BuildClothing`) and an RGBA texture `<id>_glass.png` (a faint cool tint; the model's scuffs stay
a bit more opaque). With a `*_opacity*` map in the item's textures folder, its value is the alpha instead (kept between
0.10 and 0.65). The DLL leaves that material alone (it only converts `VC_*` materials to the game's opaque shader).

A fitting that comes with a section atlas (every texel one flat surface-family color) only needs those colors mapped
to materials: see `packs/RIOTArmor/materials/make_RIOT.py`. Otherwise make the map with a small script,
`<pack>/materials/make_<id>.py` (see `packs/SWATArmor/materials/`), using
`tools/material_map.py`: `features()` gives each texel's 3D point on the fitted mesh, mesh component, UV island,
albedo, Tripo roughness and normal-map detail; `islands()`, `comps()`, `box()`, `sphere()`, `facing()` select texels;
`save()` writes the PNG; `atlas_sheet()` draws numbered UV islands on the texture; `preview()` renders the item next to
its material colors. Or paint the PNG by hand with the exact colors above (no antialiasing). Check a map with
`python tools/material_map.py preview <pack folder> <id>`.

### Dyes and camo (Never Enough Colors)

With [LittleRedSonja's Never Enough Colors](https://www.nexusmods.com/7daystodie/mods/10240) installed, a pack's gear can take up
to four dyes per piece, picked in that mod's panel in the Modify window. Visible Clothing (1.10.0) paints them into a copy of the
piece's texture (`src/GearDyes.cs`, `unity/Assets/VCDye/VCDye.shader`). Without that mod nothing changes.

In `pack.json`, next to `items`:

```json
"dyes": {
  "MyVest":  { "zones": { "fabric": 1, "nylon": 2, "plastic": 3 } },
  "MyPants": { "zones": "dyes/MyPants_zones.png", "camo": [1], "even": 0.65 },
  "MyScarf": { "zones": 1 }
}
```

and `"dye_slots": 3` on the item (how many squares the panel shows).

- **`zones`**: which dye goes where. By the materials of the texture's material map (next section), as a painted picture in the
  texture's layout (pure red, green, blue, white = dye 1 to 4, black = never dyed: patches, metal, tape; edit it in any image
  editor and rebuild), or one number for the whole texture.
- **`camo`**: dyes whose cloth has a printed pattern. Its colors are found and evened out, so the old print doesn't show through
  the new color. `even` (0 to 1, default 1): how much; less keeps more of the dirt and shading of a faint print.
- Letters, flags and bare metal much brighter than their cloth keep their color (`keep_bright`, default 3.2 times as bright; 0 = off).

The build runs `tools/dye_maps.py`, which writes `<Texture>_zones.png` and `<Texture>_tone.png` (how bright the cloth is by itself)
to `build/out`; they add about 5% to the bundle. Visible Clothing's own 12 clothing items work the same way, from
`clothing_dyes/dyes.json` (`python tools/build_camos.py painter` after a change).

**Your own colors and camo**: put a `SonjaArmorDyes.xml` in your mod's root folder; Never Enough Colors reads it from every mod.

```xml
<SonjaArmorDyes bundle="Resources/MyCamos.unity3d">
	<Color name="Brick Red" value="0.45, 0.15, 0.10, 1.0" />
	<Color name="Camo Woodland" value="0.41, 0.37, 0.25, 1.0" camo="camo_woodland" tile="0.62" />
</SonjaArmorDyes>
```

`value` is the color, for a camo its average. `camo` (a seamless square texture in `bundle`, wrap mode Repeat) and `tile` (its size
in meters on the body) are read by Visible Clothing: on its gear the pattern itself is drawn, laid over the piece from the front,
side and top, so it runs on across seams. Armor from other mods shows the plain `value`. `tools/build_camos.py <folder>` builds such
a bundle from a folder of PNGs.

Use the colors of real cloth for a camo: the painter darkens every dye to 0.45 (`BRIGHT` in `VCDye.shader`), so that a color looks the same
as on vanilla armor, and levels off highlights. The game's noon sun turns anything brighter than a medium gray white: look at new
patterns in the noon sun and in the shade.

**UI mods** that show a piece on a rig of their own, without a character: `VisibleClothing.GearDyes.ShowItem(rig, itemValue, false)` puts
the item's dyes on it (call it after building the piece and after each new color; `ShowItem(null, null, false)` once the rig is gone).

### Two Tripo pieces, one item

The build reads **one mesh and one texture per item**: the fitted object's first image is its albedo, and the PBR
maps come from the item's textures folder. An item made of two Tripo models (a face mask and a hood worn over it)
must become one object with one set of maps. Join and bake in Blender (Cycles), in the fitting file:

1. **Fit both pieces** as usual, each on its own (the hood over the mask, a few millimeters apart).
2. **Join:** select the second piece, then the first (it becomes active), **Ctrl+J**, and rename the result to the
   item's id from `pack.json`. Both materials stay on it for now.
3. **One shared UV square:** Object Data Properties > UV Maps > **+** adds a copy, rename it `Atlas`. Click `Atlas`
   in the list so it is the one being edited, but leave the camera icon on the old map (the bake reads the old textures
   through it). UV Editing workspace, Edit Mode, **A**, **UV > Average Islands Scale** (both pieces get the same
   texel density, so an over-detailed mask gives room to the larger hood), then **UV > Pack Islands** with Shape
   Method **Concave**, Rotate on, margin **0.0005** (1 px at 2048: the bake margin only fills pixels no face covers).
   A netted hood has a thousand or more small islands; a wider margin wastes most of the square (the Ghillie hood:
   42% of the square used at 0.0005, 24% at 0.004). Both pieces now share the 0-1 square without overlapping.
   **Female fit with the same topology** (the same two pieces, fitted and joined the same way): copy the male's
   `Atlas` coordinates onto it loop by loop instead of packing it again, so one texture serves both.
4. **Bake target:** Image Editor > **New**, `<Item>_basecolor`, 2048 x 2048 (head, hands and feet gear ships at 2048).
   In **each** of the two materials add an Image Texture node with that image, leave it unconnected, and click it so
   it is the active node.
5. **Bake albedo:** Render Properties > Cycles > Bake: type **Diffuse**, Contributions: only **Color**, margin 16 px.
   **Bake**, then Image > Save As `<Item>_basecolor.png`.
6. **Bake the normal map:** another new image `<Item>_normal` (Color Space **Non-Color**), put it in both bake nodes,
   bake type **Normal** (Tangent), save as `<Item>_normal.png`. Optional: `<Item>_roughness.png` the same way with
   type **Roughness**. Metallic can be left out (it counts as zero), and a material map overrides roughness anyway.
7. **Switch the object over:** delete the old UV map so `Atlas` is the only one, remove the extra material slot, and
   point the remaining material's Image Texture at `<Item>_basecolor.png`.
8. **Hand the maps to the pack:** put the PNGs in `packs/<Pack>/textures/<Item>/` and give the item
   `"textures": "textures/<Item>"` in `pack.json` (like `RIOTHelmet`). Build as usual.

A shoulder cape on a head item stays on the shoulders: kind `head` takes each vertex's weights from the nearest skin
of the head AND the body (`tools/geo_garment.py` KIND), so the part resting on the shoulders follows Spine3 and the
shoulders while the hood turns with the head (the Ghillie hood: no head weight below the neck, checked with
`tools/pose_test.py` head_turn). A cape that hangs well clear of the body may still want a Unity Cloth edge (like the
RIOT helmet's drape).

### Jute strand cards (ghillie bulk)

A Tripo model can't be shaggy: generated concept images won't widen a garment, and solid jute clumps look like foam.
A ghillie item gets its bulk from **strand cards** instead: about a thousand narrow strips, each textured with a tuft
of jute from an alpha-cut atlas, combed over the fitted garment like hair. Make them in Blender, in the fitting file:

1. **Text Editor > Open > `tools/jute_cards.py` > Run Script** (once per Blender session). A **VC Jute** tab appears
   in the 3D view's sidebar (press `N`).
2. Select the fitted garment. Optional: paint a vertex group named **`Jute`** on it in Weight Paint mode (1 = full
   jute, 0 = none: a hood's face opening, a glove's palm, the crotch).
3. Set the options and press **Make jute cards**. It writes **`<id>_Jute`** next to the garment, in the same
   collection, and replaces it on every press. Hand-edit it freely in Edit Mode: hover a card and press `L` to pick it,
   `X` to delete it, `G` with proportional editing to bend it. Keep each card's root on the garment. Changed the
   garment's fit afterwards? Press the button again: the cards don't follow later edits.
4. Save, then build as usual. To build without the jute, turn off the `_Jute` object's camera icon (Disable in
   Renders) or delete it.
5. **A garment you fitted to the female body by hand** (its own object in "Clothing Female", e.g.
   `GhillieOutfit.001`) needs its own cards: the build only moves the male cards over when it derives the female fit
   itself. Select the female garment and press the button again; it writes `<id>_Jute.001` next to it and leaves the
   male's cards alone. The build pairs each `_Jute` object with the garment in its own collection.

| Option | Default | What it does |
|---|---|---|
| Cards per m² | 450 | density (the Military outfit as a test: 1761 cards, 17k vertices, 6.8k quads) |
| Length min / max | 0.14 / 0.32 m | card length; limbs comb toward the hand / foot, the trunk and head straight down |
| Width min / max | 0.035 / 0.06 m | card width |
| Tip lift min / max | 0.015 / 0.075 m | how far the free end stands off the garment: the bulk |
| Twist | 55° | random tilt of the card out of the surface, so the silhouette is shaggy from every side |
| Past hems | 0.06 m | how far a card may hang beyond a cuff or hem before it stops |
| Burlap strips | 0.06 | share of torn burlap strips among the loose jute |
| Seed | 1 | another seed, another layout |
| Density group | `Jute` | vertex group that scales the density (missing = everywhere) |
| Atlas | `fitting/textures/jute_ghillie_us.png` | the strand texture (`python tools/jute_texture.py <out.png>`, `--seed`, `--palette`) |

Cards root only on the garment's outer wall (the side facing away from the body), and a strand walked along the
garment snaps back to that wall, so no row ends up inside a garment that is a closed shell with thickness. Before
this (cards made before 2026-12-19) about 30% of a Tripo suit's rows could sit 2 cm under its surface.

What the build does with it (`tools/from_fitting_blend.py`, `pack_unity.py`, Unity's `BuildClothing`): the cards
become the item's `jute` part. Every card vertex takes the skin weights of the garment point under it (the
`vc_anchor` attribute the generator stores), so the jute bends with the suit; the female fit moves each card with its
anchor too. The part is a separate child mesh, `<part>_jute`, with the garment's normals (a fuzzy layer, not flat
strips). In the bundle its material `VCJute_*` is Standard **Cutout** (alpha test at 0.5; the importer keeps the
strands' coverage in the small mips so they don't vanish at a distance) with an RMOE map from `pack_unity.py`
(`jute_rmoe`: rough, no metal, roots in the shade). In game, Visible Clothing 1.6.0+ swaps it for the game's own
character shader in alpha-cut mode with culling off, like vanilla's Assassin cape. Left on Standard, jute out of the
direct light went pitch black (Ghillie 0.2.0). That shader lights a card's back with the same normals as its front,
so each card is built once (before 1.6.0 they were doubled). In first person, cards tied on near the neck are stripped
like the collar. Hats get the per-head blend shapes on their jute too. Cards don't count as covering skin
(`hide_skin`).

**Jute physics.** `pack_unity.py` (`jute_springs`) groups the cards of each outfit and hat into **swing bones**:
- by the body bone their free ends move with (a `_sup_` bone counts as its parent), then by place, about 28 cards
  per bone, and no group's roots wider than 12 cm from their middle (`SPRING_MAX_RADIUS`: a group turns as one, so
  a wide one would stretch its edge cards or swing them into the limb). Ghillie: 122-132 on the suit, 30-32 on the
  hood;
- each bone, `VCJ_<item>_<n>`, sits under that body bone at the cards' roots, +Y down the cards, +Z out of the
  garment, with a child `_tip` at their mean length;
- along each card the vertices move from the garment's bones onto the swing bone, 0 at the root to 0.9 at the free
  end. At rest nothing changes.

The prefab's `GearBoneMap` lists the swing bones, so the game copies them into the character's skeleton when the
piece is put on (`SDCSUtils.MatchRigs`). The DLL (`JuteSpringRig`) swings them after the animation each frame:
- a spring per bone: lag, swing and settle, a slight droop when the wearer bends, a slow sway. It runs in steps of
  at most 1/240 s, so it looks the same at any frame rate (at a 6 m/s sprint the ends trail about 9 cm);
- at most 40 degrees from rest, never into the garment;
- not in first person or the inventory preview, and resting for characters off screen or beyond 40 m.

Without the DLL (or before 1.6.0) the swing bones just stay at rest.

### Slimming a dense garment (keeps the UVs)

Tripo meshes are dense and drawn twice (the inward copy above), so a full-body outfit plus jute can cost several
times a vanilla outfit's vertices. `tools/uv_decimate.py` thins a mesh without touching its textures:

- **Positions and UVs:** every surviving vertex keeps its exact position and UVs.
- **Swim:** a removed vertex's UV point must lie in (or within `--seam-px` texels of) a new triangle, at a point
  within `--tol` meters of where it was on the garment. So the texture doesn't swim.
- **Seams:** seams only shorten along themselves, and island corners and material borders never move. Where a seam
  straightens, every original seam vertex of that stretch must stay within `--seam-px` texels of the new edge
  (`--texels` = the texture size). Otherwise an island would grow into the gutter and sample other islands' colors,
  or shrink.
  - Use 0.5 on a tight atlas whose gutter holds other islands' colors, e.g. a baked atlas with a 1-pixel margin.
  - Allow more (Ghillie: 2) where the texture's padding repeats the island's edge.
  - To measure it, compare gutter texels with the nearest island texel by distance (the Ghillie README).
- **Inward:** `--inward` (default 0.5 mm) stops the surface sinking toward the body, which would let skin poke
  through.
- **Repairs first:** before decimating it merges vertices within 0.01 mm (as the build does), drops degenerate
  triangles, removes folded triangle pairs (fins) and small pockets stuck on a shared edge, and turns inside-out
  pieces the right way out.
- **Closed result:** afterwards it stops unless the mesh is closed, with no edge shared by three or more triangles.
- **Per-vertex tolerance:** an optional `TOLV` array gives a tighter `--tol` per vertex.

The Ghillie pack (`packs/GhillieArmor/scripts/slim_export.py`, `slim_import.py`, README "Slimming") shows the round
trip:

1. Export each garment from the fitting file to `.npz` (positions, triangles, corner UVs, material and smooth flags).
2. Run `python tools/uv_decimate.py in.npz out.npz --tol 0.003 --texels 4096 --seam-px 2`. Tolerances used there:
   - 3 mm on suit and hood;
   - 1.5 mm on the face mask and boots;
   - 0.75 mm on the gloves.
3. Import the result into a copy of the fitting file. Vertex groups come back by name.
4. Set `"single_sided": true` on the items.

Check the result before shipping:

- Render before/after with the textures on: look for skin poking through (the `--inward` limit).
- Sample points across every new triangle's UVs: they should fall outside the original islands no more often, and
  no deeper, than the original mesh's own samples do.
- Measure the jute anchors against the new surface. The cards are kept and pick their weights from the nearest new
  vertex.

A closed, outward-wound garment drawn single-sided never shows the background: from outside, every ray that hits it
crosses as many front faces as back faces, so there is always a front face to draw. Where the inner wall pokes out
through the outer wall, culling it reveals the outer wall behind, so the texture stays right. So a culled-vs-unculled
render diff counts those swaps, not holes. To look for real holes, render the garment alone, culled, on a green
background (`tools/pose_test.py` with `VC_NOBODY=1 VC_GREEN=1 VC_CULL=1`): green inside its unculled silhouette is a
hole. The build's closed-surface check already rules that out.

`tools/shell_repair.py` pushes such an inner wall back behind the outer wall. It only matters for a two-sided
garment, whose inward copy shows the inner wall there; don't run it on a single-sided one.

Blender's own Decimate opens holes, crosses UV islands and crushes small parts, so don't use it on a textured
garment.

### Previewing armor in Unity

After a build, **Visible Clothing > Preview Armor** in the Unity project (`unity/`) puts the built items on the
game's body and plays them, so you can check the fit, the hidden skin and the jute before you deploy.

1. Open `unity/` in the same Unity editor the build uses (2022.3). The preview needs a build of the base mod or a
   pack first (for the skeleton in `Assets/VC/Data`) and the extracted body and heads in `_work/`
   (`body_male.json`, `body_female.json`, `heads/`).
2. **Visible Clothing > Preview Armor**: pick Male or Female and a head, and tick the items (each pack's items are
   listed under its name; **Wear all** ticks a whole set). **Open preview and play** makes a scene of its own,
   `Assets/VC/Preview/ArmorPreview.unity` (Unity asks about the scene you had open first), and starts Play mode.
3. In Play mode: hold the right mouse button to orbit, the middle button to pan, scroll to zoom, `F` to frame. The
   panel on the left picks the motion (still, turn, walk, run, crouch, crouch walk, jump), its speed and how far the
   arms hang. It also turns on or off the jute swing (the mod's own spring code), the jute itself, and a
   screen-space AO like Torch's GTAO (strength, radius, AO only). It sets the sun, and takes each item on or off.
4. **Render stills to previews/** writes front, back, left, run and crouch images, without and with the AO, to
   `previews/` (not in Git) without entering Play mode. From a shell, with the project closed in the editor (and
   without `-nographics`):
   ```
   Unity.exe -batchmode -quit -projectPath unity -executeMethod VCPreview.ArmorPreviewWindow.RenderBatch
     -vcSex male -vcWear "Assets/VC/Packs/VisibleClothing_GhillieArmor|GhillieOutfit;Assets/VC/Packs/..."
     [-vcOut <absolute folder>] [-vcTag name] [-vcHead male_white01] [-vcCloseups] [-vcFlipJute]
   ```
   Without `-vcOut` the images go to the repo's `previews/`. A relative `-vcOut` counts from `unity/`, not the repo.
   The body meshes it makes are kept and made again when `_work/` or the skeleton changes.

What it shows, and what it doesn't:
- The items are the built prefabs. The hidden skin comes from the built `items.xml` (`VisibleClothingSkin` and
  `Excludes`). The jute swing is a copy of the DLL's own code (`Assets/VCPreview/Runtime/JuteSprings.cs`, cut from
  `src/VisibleClothing.cs`): the window warns when the DLL's code has changed, and **Refresh swing code** copies it
  again. Keep `JuteSprings` and `JuteSpringRig` free of game types (`Log`, `GameManager`, entities...): the preview
  can't compile them, and a compile error stops every Unity build of the project, the pack builds too. The button
  refuses such code.
- The materials are Unity's Standard shader, not the game's character shader, and the body has no textures, so
  colors are close but not exact. The motions are simple poses set on the bones, not the game's animations.
- **Test: flip jute normals** (under the AO) turns every jute normal toward the body, the fault that made Ghillie
  0.3.1's jute go black under Torch's GTAO. With the AO on, the jute should only go dark with the test on.

Everything it makes (meshes, materials, the scene) goes under `unity/Assets/VC/Preview`: game data, out of Git.

## C. Your own Unity pipeline: the conventions

If you build bundles yourself, Visible Clothing still works with them when you follow these rules. (They are what
`unity/Assets/Editor/BuildClothing.cs` produces.)

- **Item / XML**: a clothing-slot item with an `SDCS` property class: `Prefab` (`#@modfolder:Resources/<bundle>?<prefab with {sex}>`),
  `TransformName`, `Excludes`, optional `HairMaskType` / `FacialHairMaskType`.
- **Prefab**: root GameObject (the prefab name) with
  - one child per part named like `TransformName` (`head`, `bodyVC`, `handsVC`, `feetVC`) holding the
    `SkinnedMeshRenderer`(s); child objects under it are stitched too (e.g. a mesh with a `Cloth` component);
  - `Origin`: a copy of the vanilla player skeleton in its bind pose (bone names must match the game's rig);
  - optional `GearBoneMap` component (silences "No GearBoneMap" warnings): a script class named `GearBoneMap`
    (global namespace) with `List<PartBones> parts`, `PartBones { string partName; List<Transform> bones; }`.
- **Materials**: name them `VC_<anything>` and put the textures in these Standard-shader slots; at runtime they are
  copied onto the game's `Game/Character` material (a mesh with a `Cloth` component gets `Game/CharacterCloth`):
  - `_MainTex` = albedo (sRGB),
  - `_BumpMap` = normal map (texture type Normal map),
  - `_DetailMask` = RMOE, linear: **R** roughness, **G** metallic, **B** ambient occlusion, **A** emission.
  Model double-sided cloth with real back faces (the shader culls back faces), except `Cloth` meshes (drawn both sides).
- **First person**: in the chest-slot mesh, set vertex color **r = 1** on vertices that must disappear in first
  person (collar, shoulders); triangles with any such vertex are removed in first person. Visible Clothing 1.11.1+ also leaves out everything
  that isn't a sleeve there (corners with less than 40% of their weight on the arms), like the game's Raider outfit, and the bare torso under it:
  the outfit moves with the arms, so a mod that lowers the gun would turn a plate carrier up into the view. It keeps the sleeves whole up to the
  shoulder, also where they are marked near the neck: cut at those marks, one looked into the open sleeve (bow, axe). A marked spot that isn't joined
  to the sleeve goes, and so do pieces marked `r` = 254 and jute marked near the neck.
- **Hats**: one blend shape per head, named race + 2-digit variant in lower case (`asian01` ... `white04`), each
  moving the hat from your fitted shape (fitted on the White 04 head) by that head's offset from White 04. A shape
  named `white04` must exist (all zeros): it marks the mesh as a fitted hat.
- **Bones**: gloves should only use bones the first-person arms animate: `Arm`, `ForeArm`, `ForeArmRoll1-4`, `Hand`,
  finger joints `1-5`, `Thumb1-3` (no `_sup_*` helpers or palm bones). Hats: no eye / eyelid bones.

## Troubleshooting

- **Clothing shows on top of armor**: the item is not in a clothing slot (`Extends` a clothing item), or Visible
  Clothing is not installed / its DLL failed to load (EAC must be off).
- **Pink / white clothing**: materials not named `VC_*`, or the RMOE texture missing (`_DetailMask`).
- **"Mod reference for a mod that is not loaded"**: route A needs the VisibleClothing mod folder name unchanged.
- **Build says the game is running**: close it (its mod files are locked), then `bash tools/vcpack.sh install <pack>`.
- **Typed `bash` in PowerShell and nothing happened**: that is WSL; use Git Bash.
