- Opus re-review: DEPLOYABLE WITH NOTES, no bugs; docs match the bundle. Left as notes: the 2.5 cm smoothing is a
  straight-line radius (can mix outer walls across a gap between the legs or under the arms; 0-0.1% of jute at
  the anchors faces in); on the hood 11-13% of jute is > 60 degrees off its single-vertex normal (the intended
  smoothing of the lumpy wall): check the hood in game.
- 2026-12-19 02:20 **Elisk's Armor Pack 1.0.1 (Ghillie 0.3.2) DEPLOYED to 3.5** (user: "Deploy it"). deploy.py
  md5-verified 30 files; installed folder identical to the build (Ghillie bundle e689551e). Backup of 1.0.0:
  `3.5\_backup_VisibleClothing_ElisksArmorPack\20261219_022057`. Untested in game (t13).

## 2026-12-19: Ghillie 0.3.3 (Elisk's Armor Pack 1.0.2): jute rows on top of the suit; armor preview in Unity

User: "Regenerate the jute. If theres a way to preview armor in Unity that would be beneficial".

Jute (`tools/jute_cards.py`, `packs/GhillieArmor`):
- `Garment` marks the outer wall (triangles whose smooth normal, times the mesh's flip, faces `outward(center)`) and
  builds `bvh_out` from it; `at()` snaps to that wall only, and card roots are drawn only from outer triangles.
  `blocked()` still tests the whole garment. Cause: on a two-sided Tripo shell `at()` snapped to the inner wall about
  2 cm in, burying ~30% of the suit's rows.
- `fitting.blend` jute made again (`scripts/make_jute.py --cards-only`; backup `fitting.before_rejute.blend`, md5
  0d3e3e91). Hood density 1600 -> 1700 to keep the approved count. Cards: hood 576 / 646, suit 1872 / 1902.
- Buried (> 3 mm under the outer wall): suit 32.7/35.1% -> 6.9/6.7%, hood 19.6/19.5% -> 7.8/8.5%; row middles
  suit 27.0% -> 0.3%, hood 14.8% -> 3.0% (the rest: root rows' tucked edges).
- Built Ghillie 0.3.3 + combined 1.0.2: jute normals away 97.9-99.4%, edges > 90 degrees apart 0-0.2%;
  combine_packs 30 files, 48 localization rows; replay check ALL OK. Not deployed yet.

Armor preview (`unity/Assets/VCPreview`, new; docs/MAKING_CLOTHING.md "Previewing armor in Unity"):
- Menu Visible Clothing > Preview Armor: body + head from `_work/` JSON, skeleton from `Assets/VC/Data`, built
  prefabs from `Assets/VC[/Packs/*]/Gen`, skin masks + Excludes from the built `items.xml`. Scene and meshes go to
  `Assets/VC/Preview` (gitignored). Play mode: orbit camera, simple bone poses (still, turn, walk, run, crouch,
  crouch walk, jump), the DLL's jute springs (generated copy `Runtime/JuteSprings.cs`, sync check + refresh button),
  screen-space AO (`PreviewAO`, deferred, GBuffer normals), sun, items on/off.
- Stills: `RenderStills` bakes each skinned mesh in the pose (nothing skins outside Play mode) and renders front,
  back, left, run, crouch (+ close-up), with and without AO; batch entry `VCPreview.ArmorPreviewWindow.RenderBatch`.
- Checked: Ghillie male and SWAT female render with posed meshes and hidden skin; the AO stays light on 0.3.3 jute
  (close-up median 251/255), and "Test: flip jute normals" makes it go dark (median 155), like 0.3.1 under GTAO.
  The project compiles with `-nographics` (0 errors); BuildClothing bundles only its own prefab list.
- Opus 5.5 review: Ghillie 0.3.3 / combined 1.0.2 FIT TO DEPLOY (versions agree everywhere, bundle d421f4c9 the
  same in both dists, deploy.py dry run passes: 30 files). Preview findings fixed: Kill() destroys at once (a
  Build() right after Clear() picked up dying swing bones and rig); masks skipped when their vertex count isn't the
  body's (as the DLL); jute materials freed when an item comes off; RenderStills builds inside its try; window
  buttons off in Play mode + ExitGUI after dialogs; cached body meshes made again when `_work`/skeleton are newer;
  "Refresh swing code" refuses swing code that uses game types (a compile error would stop the pack builds); both
  asmdefs autoReferenced false. Docs: `-vcOut` (relative counts from unity/), Ghillie hood density 1700,
  packs/README version table. Left: jute_cards' flip test samples vertices (a wrong flip would fail loudly, card
  count collapses; right for Ghillie). Pre-existing: src/VisibleClothing.cs mtime (00:54) is newer than the DLL
  (00:42) with no content change in git, so a base deploy would abort until the DLL is rebuilt.
  Re-checked: female Ghillie stills render; swing copy current; `-nographics` compile 0 errors.
- 2026-12-19 03:07 **Elisk's Armor Pack 1.0.2 (Ghillie 0.3.3) DEPLOYED to 3.5** (user: "Deploy it"). deploy.py
  md5-verified 30 files; installed folder identical to the build (Ghillie bundle d421f4c9). Backup of 1.0.1:
  `3.5\_backup_VisibleClothing_ElisksArmorPack\20261219_030704`. Untested in game (t14).
- 2026-12-19 14:15 **Elisk's Armor Pack 1.0.3: the user's refits (RIOT 0.1.2, Ghillie 0.3.4), built, not
  deployed.** The user refit the female RIOT outfit and helmet and the female (plus a little of the male) Ghillie suit
  and hood in the packs' own fitting.blend files. Found: the RIOT file has "Male" and "Female" view layers and opens on
  "Male", where "Clothing Female" is unticked (0.1.1 was the same). Objects outside that view layer read with an
  identity world matrix, and the user had given the female helmet an origin and scale in Object mode, so the build
  would have read the helmet at the world origin (at the feet in game). Fixed in
  `tools/from_fitting_blend.py`: `include_all_collections()` ticks every collection back in, in memory only, and
  prints which were unticked. `packs/GhillieArmor/scripts/make_jute.py` now restores unticked collections before it
  saves. Ghillie jute remade (`--cards-only`, seed 1, densities unchanged; female hood 646 -> 564 cards because the
  hood is 13% smaller). Checks: built helmet heights right for both sexes; jute normals face out 98-99%; the
  combined XML replays identically to the four packs; Unity preview stills (female RIOT, female + male Ghillie) clean.
- 2026-12-19 14:40 Opus review of 1.0.3: FIT TO DEPLOY. It checked: helmet heights in the build JSON and in both
  bundles (UnityPy); bundle md5s the same in the pack dists and the combined mod (RIOT 50d45a88, Ghillie 9c075141);
  versions agree everywhere; the deploy dry run passes (30 files). Fixed after the review:
  - `from_fitting_blend.py` also puts in collections and objects disabled in viewports, and stops if an object still
    isn't evaluated (`evaluated()`);
  - `make_jute.py` records and restores unticked collections at every depth;
  - `make_icons.py` ticks collections in by itself (the Ghillie file now opens with "Clothing Male" unticked, so it
    would have skipped all four Ghillie icons);
  - `jute_cards.Garment` refuses a garment that isn't evaluated;
  - the RIOT trap description (two view layers, identity matrix) and the Ghillie hood-in-head numbers corrected.
  Regression check: from_fitting_blend with the new code (VC_FIT_OUT to scratch) on RIOT, Ghillie, Military and
  SWAT gives all 32 garment JSONs identical to build/out, so the built dists stand as reviewed.
- 2026-12-19 14:52 **Elisk's Armor Pack 1.0.3 (RIOT 0.1.2, Ghillie 0.3.4) DEPLOYED to 3.5** (user: "Deploy").
  deploy.py md5-verified 30 files; installed folder identical to the build. Backup of 1.0.2:
  `3.5\_backup_VisibleClothing_ElisksArmorPack\20261219_145254`. Untested in game.
- 2026-12-19 16:36 **Elisk's Armor Pack 1.1.0 (Ghillie 0.4.0, Military 0.4.0, Riot 0.2.0, SWAT 0.4.0): T3 drops,
  Ghillie military-only; built, not deployed.** The user tested 1.0.3 OK (t16), then asked: loot, trader and quest
  odds on vanilla's templates, all four sets T3; the Ghillie military loot only and not craftable. The user picked
  all six military sources and chose to leave quests out.
  - `tools/armor_set.py`: new `armor_set` keys `tier` (loot `ProbT<tier>`, items' `TraderStageTemplate`
    `baseTier<tier>`, trader entries without prob like vanilla armor; packs without a tier keep the flat
    `loot_prob` / `trader_prob`), `craftable` (false: no recipes.xml, no progression.xml, no `<group>Craft` label),
    `loot` ("armor" = groupAllArmor, or "military") and `traders` (false: no traders.xml). Docs in
    `docs/MAKING_CLOTHING.md`.
  - "military": `<group>ArmorLoot` (the pieces, armorQualityTemplate, abundance Armor) inside `<group>ArmorLootRoll`
    (count all, veryLow force_prob), inserted before the first loot group (single-pass parser), and the roll appended
    at ProbT<tier> force_prob to groupMilitaryFootlocker (militaryFootlocker, militaryShelves, militaryGoods
    containers), groupArmyTruck, groupZpackSoldier and groupAirDrop, all count="all". 5% per roll of those groups
    from loot stage 184 (once per vanilla container).
  - Quests: vanilla 3.5 trader quests never reward armor (`groupQuestArmor` only reaches test_* quests); the user
    chose to leave quests out rather than add a reward choice to tier 5-6 quests.
  - Checks: the regenerated XML differs from 1.0.3 only in the intended lines; combined vs separate replay onto
    vanilla 3.5 "ALL OK"; every patch matches exactly once; every new loot group is defined before it's named; every
    template exists; Ghillie has 0 recipes, 0 skill effects, 0 display entries, 0 trader entries. No other 3.5 mod
    removes or rewrites these loot groups, the armor trader groups or `baseTier3`. Bundles unchanged from 1.0.3.
- 2026-12-19 16:55 Opus review of 1.1.0: FIT TO DEPLOY, no blockers. It traced the six sources (blocks.xml LootList,
  entityclasses), replayed 1.1.0 over the merged 3.5 ConfigsDump (every op matches once, no forward references), and
  confirmed: item-level TraderStageTemplate overrides the armorTier1 inherited through Extends; armorQualityTemplate
  applies inside the military containers; quests never reach these groups. Fixed after it:
  - the Ghillie no longer gets `TraderStageTemplate` (with "traders": false it did nothing: no trader stocks it, and
    a piece a player sells is always shown); its items.xml is back to 1.0.3's;
  - `armor_set.py` raises SystemExit (not assert) for a bad tier or a military loot without a tier, and "craftable" /
    "traders" must be JSON true/false;
  - comments and docs: "5% per roll of those groups", not "at most 5% per container"; trader templates only hide
    stocked pieces in the window (as for vanilla T3 guns);
  - a stray CRLF in packs/README.md.
  For the user: other installed 3.5 mods roll these groups too: EFTX Lootable Zs corpses (soldier, feral, radiated,
  infernal, charged and demolition zombies roll groupMilitaryFootlocker; soldiers roll groupZpackSoldier, possibly
  several times), EFTX army pallets, SurvivorCommunity military supply drops. Armor perks' LootProb doesn't raise the
  Ghillie's odds (group entries without tags). Rebuilt; replay ALL OK; deploy dry run passes (30 files, replaces 1.0.3).
- 2026-12-19 17:28 DEPLOYED Elisk's Armor Pack 1.1.0 to 3.5 (user: "Deploy"): 30 files, md5-verified; the install is
  identical to packs/dist/VisibleClothing_ElisksArmorPack. Backup of 1.0.3: 3.5\_backup_VisibleClothing_ElisksArmorPack\
  20261219_172847. Two earlier tries (17:21) aborted with WinError 5 when moving the installed folder aside and rolled
  back; no process held a file in it (Restart Manager, a handle scan of the user's apps), subfolders renamed fine, and
  7 minutes later the folder renamed normally, so the lock was transient (likely the indexer or a security scan of the
  folder). Their staging copies (_deploy_..._172130, _172153, both identical to the build) were removed. Untested in
  game: task t17.

## 2026-12-19: Army Combat set 0.1.0, Ghillie 0.5.0 (Elisk's Armor Pack 1.2.0)

User: no duplicate pieces; any of the three Army outfits fills the chest slot; the Ghillie gloves and boots become
"Army Combat Gloves/Boots" and count toward both sets. Picked: steady aim set bonus, military loot only, female fits
derived from the male. Made so far: helmet B (high cut), the medium and heavy carriers (each joined to a copy of
`ArmyCombatOutfit` in `fitting/VisibleClothing_Fitting.blend`). Light carrier and helmet A to come.

Tools:
- `armor_set.py`: piece `"class"` (one set in several weights) and `"groups"` (ArmorGroup `groupGhillie,groupArmyCombat`:
  the game adds every group of every worn piece, `Equipment.ResetArmorGroups`); `"shared_pieces"` + `set_size()` (the
  full set = one piece per slot); set bonus `steady_aim` (SpreadMultiplierAiming -5..-30% while holding a gun); traders
  and ui_display per piece class; `cvar_name()` (a space in the set name broke the display cvar). The other four packs'
  XML regenerates byte-identical.
- `vc_pack.py`: `merge_into` may be a list (`merge_targets()`): the Army shirt+pants are one item merged into both
  carrier outfits (texture stored once, each carrier keeps its own 4096 map); pack key `"worn_with"` (sleeve ends over
  another pack's gloves). `pack_unity.py`, `skin_cover.py` (hidden skin includes merged parts), `geo_garment.py`,
  `make_icons.py` (merged parts drawn with their outfit; atlas step skips merged items) follow.
- `combine_packs.py`: `check_shared()` stops unless a shared piece is built in another pack, in that slot, with the
  borrowing set's group.

Pack `packs/ArmyCombatArmor`: `scripts/make_pack_fit.py` (background Blender; reads the user's fitting blend without
saving it; cuts each carrier off its outfit copy after checking the copy is exact; female carriers follow the user's
female outfit move, Gaussian K=32 sigma 2.5 cm, 20 smoothing passes, male gap restored where they sank: medium 367 / 5306
vertices, heavy 516 / 6702; moves median 2.3 cm, max 4.6 cm), `scripts/split_textures.py` (glTF G = roughness,
B = metallic; none metallic). Built --raw on 3.5: skin hidden 3051/3314 (male), 3007/3314 (female) with the merged shirt;
bundle 146 MB; Unity previews (helmet + each outfit + the shared gloves/boots, male and female; still, run, crouch)
look clean. Combined 1.2.0: 5 packs, 34 files, 56 localization rows; check_shared passes; XML parses. Not deployed.
- Opus 5.5 review: DEPLOYABLE WITH NOTES. Verified in the 3.5 source: a two-group ArmorGroup counts in both groups
  (ItemClassArmor splits on commas; Equipment.ResetArmorGroups adds each); both full-set buffs reach exactly 4;
  steady_aim's HoldingItemHasTags gun check runs on the player inside the buff (all vanilla, EFTX, Metro and NPCCore
  guns carry "gun"); lxml replay 59 ops, 0 unmatched; no name or cosmetic-id collisions in the 3.5 Mods. Fixed after it:
  `piece_groups` drops repeated groups; `check_shared` also stops when a piece counts toward a set that doesn't list it
  (that set's bonus could never come on); the combined README no longer says Army Combat "was" a separate mod; one
  `over_gloves` row in the docs (not two); rebuilt with Blender 5.3 (the first build read the 5.3-saved fitting file
  with 5.2). Accepted, told the user: the cosmetics window's Apply Set goes by a piece's first group, so from an Army
  piece it leaves out the shared gloves and boots (their first group is Ghillie's); steady_aim stacks with scopes,
  lasers and Dead Eye (near-zero spread at the top, no malfunction); the female carriers' derivation (straight-line
  neighbors, unsmoothed push-out) looked clean in the Unity previews, the user refines; Army builds read the Ghillie
  pack's built gloves, so rebuild Army after refitting them.
- 2026-12-19 22:09 DEPLOYED Elisk's Armor Pack 1.2.0 to 3.5 (user: "Deploy"): 34 files, md5-verified; the install is
  identical to packs/dist/VisibleClothing_ElisksArmorPack (Army bundle 0ba37683). Backup of 1.1.0:
  3.5\_backup_VisibleClothing_ElisksArmorPack\20261219_220916. Untested in game: task t18 (t17's loot checks carry over).

## 2026-12-19: Army Combat 0.1.1 (Elisk's Armor Pack 1.2.1): carriers stay on the torso

User (1.2.0 in game, screenshots): "some of the body armor sticks to the arms on the medium combat armor"; no other
issues with the new sets or the set bonuses. Cause: the carriers were weighted like a shirt (`geo_garment.weight_setup`:
verts near the arm on the arm skin, shoulder cap and armpit blended toward arm bones): Medium 1931/8857 vertices with
>10% upper-arm/forearm weight, up to 100% on the side panels; Heavy 1963/11155 (its sides and armholes too).
- New item option `"vest": true` (geo_garment + docs): torso skin anchors only, bone filter `region_of_bone == "torso"`
  (no arm incl. `_sup_shoulder`, no neck/head, no legs), Spine2 fallback. Both carriers: 0 non-torso bones, 0 fallbacks;
  weights now Spine..Spine3, the collarbones (LeftShoulder/RightShoulder) and the trapezius helpers.
- pose_test arms_up and aim (with the head turned), male and female, carrier + shirt + helmet: both carriers stay on
  the torso; the Heavy collar holds. Rebuilt (Blender 5.3), combined 1.2.1: only ModInfo, README.txt and the Army
  bundle differ from the installed 1.2.0; XML identical, replay ALL OK.
- Opus 5.5 review: DEPLOYABLE WITH NOTES; the vest branch is correct and nothing downstream needs arm bones (bone list =
  bones used; rootBone Hips). Notes: (1) a vest with "legs" took the legs branch in the hip band: fixed, "vest" now
  wins (no change to these builds); (2) arms hanging 25-40 degrees below the A-pose: sleeves sink into the side panels
  (Heavy 75 vertices > 2 cm, Medium 122), new since the panels no longer follow the arm. New pose `arms_down` in
  `tools/pose_test.py` (-35 degrees): from outside the arm just rests against the carrier, nothing of the carrier shows
  through the sleeve; left as is; (3) looking down 35-50 degrees, 18-28 throat vertices of the default head come
  through the Heavy collar (same with the old weights: not a regression); in the test list.
- 23:37 DEPLOYED 1.2.1 to 3.5 (user: "Deploy"): 34 files md5-verified, install identical to the build (Army bundle
  0a98b9a9). Backup of 1.2.0: `3.5\_backup_VisibleClothing_ElisksArmorPack\20261219_233711`. Untested in game (t18.8, t18.9).

## 2026-12-20: Army Combat 0.2.0 (Elisk's Armor Pack 1.3.0): standard-cut helmet + light carrier

User: "I've fit the ArmyCombatOutfitLight as well as ArmyCombatHelmetA to the male body."
- `ArmyCombatOutfitLight` in the user's blend = carrier (own 4096 maps: BaseColor, NormalGL, ORM with occlusion in R;
  30258 verts, 106 parts) + three Tripo magazine pouches (Material_0.009, 3537 verts) + a copy of `ArmyCombatOutfit`
  that the user reshaped (1173 of 11225 vertices, up to 24.8 mm, shoulders and collar). Helmet A: 5420 verts, Tripo.
- make_pack_fit.py: COMBINED table; the outfit copy is matched to the base by vertex order + polygons; a reshaped copy
  becomes `ArmyCombatOutfitLightShirt` (merge_into Light), a second material `ArmyCombatOutfitLightPouches` (merge_into
  Light); female carriers follow the shirt they lie over (female reshaped shirt = male reshaped + female-male base).
- New: pack option `texture_from` (shirt drawn with ArmyCombatOutfit's texture, stored once); `<Item>_occlusion` maps
  -> RMOE B (was always 255; no existing item has one). split_textures writes the ORM's R as occlusion.
- Items: Advanced Combat Helmet `armorArmyCombatHelmetStandard` (heavy, stun), Army Combat Outfit (Light)
  `armorArmyCombatOutfitLight` (light, run_stamina, vest, hide_skin). My defaults: names, classes, bonuses, text.
- Build (Blender 5.3, --raw): carrier + pouches torso bones only; old pieces' build/out byte-identical. pose_test (rest,
  arms_up, aim, arms_down, head_turn) male + female and Unity previews OK. Combined 1.3.0: 36 files, replay ALL OK.
- Opus 5.5 review: DEPLOYABLE WITH NOTES. Fixed: pouches capped at 2048 (new pack option texture_size; bundle 245 -> 225 MB),
  material_map.py uses texture_item. Left: Light is 119k verts (32-bit indices; game trim keeps the format), occlusion
  mean 0.66 vs vanilla 0.75-0.84 (Unity preview looks fine; check in game), helmet A maps were Tripo JPEGs.
  Old Army pieces byte-identical in the rebuilt bundle (UnityPy asset compare).

- 2026-12-20 00:25 DEPLOYED 1.3.0 to 3.5 (user: "Deploy"): 36 files md5-verified, install identical to the build (Army bundle 1bded434).
  Backup of 1.2.1: 3.5\_backup_VisibleClothing_ElisksArmorPack\20261220_002502. Untested in game (t19).

## 2026-12-20: Army Combat 0.2.1 (Elisk's Armor Pack 1.3.1): helmet names

User: "The Advanced Combat Helmet should be called \"Army Combat Helmet\" and the High-Cut Combat Helmet should be
\"Advanced Army Combat Helmet\"." pack.json names only (ids unchanged, saves keep them); make_mod + combine, no Unity
rebuild. Diff vs the 1.3.0 install: Localization.csv (2 names), ModInfo.xml + README.txt versions. Replay ALL OK.
- 2026-12-20 21:26 DEPLOYED 1.3.1 to 3.5 (user: "Deploy"; Opus review DEPLOYABLE): 36 files md5-verified, install identical to
  the build. Backup of 1.3.0: 3.5\_backup_VisibleClothing_ElisksArmorPack\20261220_212613.
