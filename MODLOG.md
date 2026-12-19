# Visible Clothing — MODLOG

Goal: render the 3.2 clothing items (clothingHead/Outfit/Hands/Feet T1–T3) on the player when the matching
armor slot is empty, or the armor piece is set to Hidden in the cosmetic menu. Done = works in game (TP, FP,
character-screen preview), both sexes.

## Environment (measured 2026-10-10)
- Game: `F:\SteamLibrary\steamapps\common\7 Days To Die`, V 3.2 (b10) — Constants: Major 3, **Minor 20**, Build 10; Steam buildid 24994517
- Unity 2022.3.62f2 (UnityPlayer.dll 2022.3.62.7762112); editor 2022.3.62f2 installed at `C:\Program Files\Unity\Hub\Editor\2022.3.62f2`
- Decompile (current): `<Game>\_research\decomp_3.2\vanilla`
- Blender: `F:\Game Related Programs\Creation Stuff\Blender Foundation\blender.exe`; UnityPy 1.25.2
- Mods folder is the game's own `Mods\`; HotReload + DevLink installed. EAC must be off for DLL mods.

## Source models (`7D2D Clothing models/`)
Tripo AI static meshes, 1 m normalized box, Z-up, no armature/weights, one 4K basecolor each.
- Feet T1 ankle socks (pair), T2 white tube socks (pair), T3 tactical tall socks (pair)
- Hands T1 fingerless wrap, T2 red knit glove, T3 tactical glove — **left hand only** → mirror for right
- Head T1 grey beanie, T2 red beanie, T3 balaclava
- Outfit T1 tank top, T2 patched henley (long sleeve), T3 tactical long-sleeve shirt
- HandsT1 uses texture folder `dog+plush+3d+model.fbm`, OutfitT1 `tank+top...`, FeetT1 `old+shoes...` (Tripo names)

## How the game does it (ground truth)
- `EquipmentSlots`: Head0 Chest1 Hands2 Feet3, BiomeBadge4-7, **ClothingHead8 ClothingChest9 ClothingHands10 ClothingFeet11**
- Vanilla clothing items (`items.xml` ~18394 `clothingMaster`) have **no `SDCS` class** → never rendered.
- `SDCSUtils.setupEquipment(GameObject, TransformCatalog, string[], EntityAlive, bool isUI, bool ignoreDlc, bool useTempCosmetics)`
  loops all 12 slots: renders slot j if `slotItem.ItemClass.SDCSData != null` (or cosmetic), and **skips when
  `CosmeticSlots[j] == ItemClass.MissingItem`** (= "Hidden" in cosmetic menu). Empty/hidden → base body shows.
- HairMask only set for `ItemClassArmor{EquipSlot: Head}` → clothing hats need it set by our patch.
- FP rig ignores parts containing head/helmet/feet/boots; FP part named `body*` gets `_ClipFPV` polygon removal.
- Gear prefab layout: root (Animator, RigBuilder, GearBoneMap) → children `body`/`hands`/`feet`/`head` SMRs +
  `Origin` skeleton. Stitch() maps SMR bones by **name** to the player rig. GearBoneMap optional (fallback warns).
- Mod prefab path syntax: `#@modfolder:Resources/X.unity3d?gear*Name` — `*` → Male/Female.
- Rebuild trigger: `Equipment.Apply` / `XUiM_PlayerEquipment.HandleRefreshEquipment` → `EModelSDCS.UpdateEquipment`.
- Vanilla player assets: `<Game>\Data\Addressables\Standalone\player_assets_entities\player\{male,female}\common.bundle`
  (playerMale.fbx / playerFemale.fbx) — read locally for fitting only, never shipped.

## Route
XML + Harmony DLL + one AssetBundle.
1. XML: add `<property class="SDCS">` to the 12 clothing items → our bundle prefabs.
2. Harmony on `SDCSUtils.setupEquipment` (entity overload): prefix hides clothing slot 8+k when armor slot k is
   visibly rendered (restore in finalizer); postfix applies the hat's HairMaskType.
3. Assets: fit each static mesh onto vanilla male+female bodies in Blender, transfer skin weights from body,
   mirror glove for right hand, build prefabs + bundle in Unity 2022.3.62f2 (built from raw data by editor script).

## Asset pipeline (real Tripo geometry — user's choice 2026-10-10)
Run per item: `blender -b --factory-startup -P tools/geo_garment.py -- <Item>` → `_work/out/<Item>_{male,female}.json`
+ `<Item>.png` (original texture, 2048). Then `python tools/pack_unity.py` → Unity
`-executeMethod BuildClothing.Build` → copy `unity/BundleOut/visibleclothing.unity3d` to `Mod/VisibleClothing/Resources/`.
Previews: `bash tools/pv.sh <name> <Items...>` → `_work/<name>.png`. Hand coverage check: `_work/cov.py`.
- `tools/extract_body.py`: vanilla body/head mesh + skeleton + weights → `_work/*.json` (local only).
- Unity↔Blender: blender (x,y,z) = unity (x,z,y); triangle winding must be flipped both ways (measured: without the
  flip, normals point inward).
- Align per kind (`tools/fit.py` CFG = landmarks): shirts = torso box fit + each sleeve rebuilt from the raw mesh
  (shoulder→cuff onto arm bone, length + girth matched), sleeve/torso split by armhole line + below-armpit mesh
  connectivity (T3: side-seam line, sleeves fused to torso). Hats: opening = largest convex-hull face, stood upright,
  12° tilt, box fit to skull. Socks: islands, toe→+Y, heel/length fit. Gloves: raw frame fingers +Y, thumb +X,
  back +Z (!! top-down camera has image-up = -Y), knuckle-center/thickness from hand mesh, per-finger re-pose.
- Conform: push out of whole body (gap), pull in toward own region (loose), smoothed; reverse "unclip" pass for
  skin poking through (only where a ray along the skin normal meets the garment; hats ignore skin below 1.75 m).
- Weights: nearest point on the garment's own body region, barycentric, smoothed, top-4.
- Female: body/feet/head topology == male → male fit + (female − male) body offset at each anchor, re-conformed.
  Hands topology differs → refit from scratch.
- pack_unity duplicates faces inward (Tripo shells are open, double-sided look).

## Log
- 2026-10-10 recon done, route chosen.
- 2026-10-10 first approach (texture baked onto inflated body copy) built; user asked for real models instead.
- 2026-10-11 all 12 items fitted with real geometry, both sexes; bundle 24 prefabs / 79 MB. Not yet tested in game.
- 2026-10-11 in-game test (user): clothing shows. Hat visible in FP -> part renamed `head` (vanilla only skips
  FP head gear when PartName == "head"; `GetPathForSlotData` checks the *static* empty ignoredParts, not the FP
  list). Gloves/sleeves too bulky in FP -> gloves loose 8 mm, sleeves 15 mm, no glove thickening. Reinstalled.
- 2026-10-11 hand-fitting workflow: `tools/make_fitting_blend.py` -> fitting/VisibleClothing_Fitting.blend
  (faces -Y), `tools/rebuild_from_fitting.sh [items] [--raw] [--install]`. Round trip verified.
- 2026-10-11 user feedback round 2: shirts hem -> waist (Hips+0.03), no chest allowance, loose 2 cm / arms 1.2 cm;
  gloves loose 4 mm, no thickening (T3 tactical: 1 cm, padded); head items refit per sex, except T3 balaclava
  (male fit carried to female) with `clear_face`: lower mask front moved forward as one piece to clear nose/lips,
  face excluded from unclip. Rebuilt + reinstalled, fitting .blend regenerated (old copy in _work/).
- 2026-10-11 pants (user Tripo models from my GPT-image prompts): kind 'pants' (waist Hips+0.05, hem at ankle, hip-width fit, per-leg center-line slide below crotch); merged into ClothingOutfitT# prefabs at pack time (2 submeshes). Bundle 100 MB. Installed; fitting .blend regenerated with pants.
- 2026-10-11 round 3: hats/gloves/socks textures 1K (bundle 100 -> 67 MB). Armpit web on T2/T3 fixed: `_tight`
  zone (sleeve/torso blend + within pit_radius of the body armpit) conformed to 6 mm. T1 pants drawstrings:
  separate islands kept unconformed (`_free`), exported as part "strings" -> child SMR `bodyVC_strings` with a Unity
  Cloth (coefficients by height: pinned under the knot, up to 7 cm swing). Stitch() remaps child SMR bones and wires
  Cloth capsule colliders itself; FP view disables cloth. Bundle verified: 2 Cloth, 15 textures. Installed.
- 2026-10-11 round 4 (in-game feedback): beanie T1 black patches = inner fold layer pushed through outer -> spread() makes stacked layers share the largest push (conform + unclip). Shirt cuffs end cuff_back=3.5 cm before the wrist. Pants collide with feet too, hem +1 cm. All 15 refit, rebuilt, installed. Vanilla gear materials: _Albedo2 + _Normal2 + _RMOT (custom shader); ours: albedo only (Tripo, baked lighting).
- 2026-10-11 drawstrings flickered black in game: the inward face copy (double-siding) gets welded by Cloth and recomputed normals cancel -> cloth parts are no longer doubled (strings are closed tubes).
- 2026-10-11 PBR re-export from Tripo (user cut real holes). Exports arrived as tripo_convert_<id>.fbx/.fbm; mapped by the
  item-named files inside each .fbm and renamed (log: models/references/RENAMED_FROM_TRIPO.txt). Geometry unchanged for 11
  items; changed: FeetT1 (holes + a 1650-vert inner piece -> socks now split by side, not 2 biggest islands), OutfitT3,
  PantsT1, HandsT3 (new upright pose -> tools/frames/ClothingHandsT3.json PCA rotation into the flat glove frame +
  new landmarks). tools/prep_textures.py: albedo / _n normal / _ms (R metal, A smoothness=1-rough, rough floored 0.55;
  metallic maps with mean > 0.25 are bogus for cloth -> zeroed: HeadT1, OutfitT1-3). Standard shader now
  _NORMALMAP + _METALLICGLOSSMAP, aniso 8. Bundle 102 MB (45 textures). Installed.
- 2026-10-11 round 5 (in-game screenshots): (1) shoulder gaps on T2/T3 = torso fabric anchored to torso-only skin ->
  weight anchors now whole-body nearest except arm-region verts (sleeves/gloves). (2) glove fist ballooning/loops ->
  per-finger membership from repose: finger verts weighted from *their own* finger's skin (nearest_bones), palm/cuff
  only non-finger bones, blend zone unfiltered, smooth=1. (3) nose through balaclava on other faces -> head envelope
  over all 16 heads/sex (tools/head_envelope.py, up to 22 mm) used for all hat fitting. (4) FP shirt obstructing view ->
  vertex color r=1 within 17 cm of / above the neck + Harmony postfix on SDCSUtils.Stitch calling the game's
  RemoveFPViewObstructingGearPolygons (vanilla only does it for _ClipFPV materials). (5) "No GearBoneMap" -> stub
  unity/Assets/Scripts/GearBoneMap.cs (resolves to Assembly-CSharp class), filled per prefab. Verified with
  tools/pose_test.py (LBS posing: aim/arms_up/fist/head_turn; VC_HEAD=<variant json>).
- 2026-10-11 critique (max-effort subagent; evidence previews/critique_evidence.png). Harmony/Stitch/GearBoneMap verified correct.
  Open issues, by priority: (1) unity project is Gamma + D3D-only -> Standard shader too shiny/bright, magenta on Vulkan/GL;
  switch to Linear + add Vulkan/GLCore, or use game shader Game/CharacterPlayerOutfit. (2) head mesh pokes through shirt
  collars (outfits conform vs body only) -> add head_env to collision. (3) from_fitting_blend.py still uses old weighting.
  (4) T1 glove has no finger landmarks -> 47% verts on Hand only; finger_bone() counts Hand*0/_00_palm as finger.
  (5) no layering: shirt hem vs pants, balaclava vs shirt, pants vs vanilla boots. (6) whole-body anchors: hems follow
  thighs, torso follows arms, pants cross-leg weights. (7) patches should degrade (Prepare/try-catch) on game update.
  (8) live slot array mutation visible to net writer thread. (9) FP stripped mesh copies leak (~6 MB each).
- 2026-10-11 round 6 (critique items 1-6). Installed: DLL f7b8f7d9, bundle 1c8cefd5.
  1 shader: DLL StitchPatch prefix copies vanilla nomad Game/Character (cloth: Game/CharacterCloth) material for every
    "VC_*" material, plugging in _Albedo (_MainTex), _Normal (_BumpMap), _RMOE (_DetailMask). RMOE = R rough, G metal,
    B AO 1, A emission 0 (tools/prep_textures.py; roughness floor 0.5). Vanilla Stitch then does FP clipping itself
    (_ClipFPV); our postfix only runs if a material lacks _ClipFPV. Unity project Linear + DX11/DX12/Vulkan/GLCore
    (ProjectSettings.asset.bak_gamma = old). Patches got Prepare() + try/catch.
  2 collars: shirts collide with head_env (all 16 heads). tools/layer_check.py (ray test) -> 0 head verts through.
  3 shared stage: geo_garment.finish()/garment_weights() used by geo_garment main AND from_fitting_blend (layer order
    Feet,Hands,Pants,Outfit,Head; VC_FIT_OUT=dir for dry runs).
  4 gloves: finger membership from skin when no repose (T1); Hand*0/_00_palm/Thumb1 = palm (base) bones. 0% verts
    bound only to Hand (was 47% on T1).
  5 layering: fit.py over=[...] (collide: T1/T2 shirts over their pants), under=[...] (pull_under ray test: T3 shirt
    tucked under T3 pants, balaclava under all shirts). Pants unclip against every vanilla boot (_work/vanilla_boots_*,
    tools/dump_boots.py; shorter of feet/feet_A) + our shoes; DLL BootVariantPatch asks GearVariantMatrixSO for feet_A
    when our outfit is drawn and feet_A is the shorter shaft (female biker: feet_A is the TALL one). tools/boot_check.py.
  6 weights: shirts drop leg bones; torso anchors torso-only except shoulder cap + 8 cm armpit (whole body); pants drop
    other-leg bones below hips (residual only on center seam); spatial weight smoothing 1.5 cm across panel seams.
  T2 shirt = 86 panels: re-posed sleeves opened a hole at the front armhole. close_seams() + seam_lining() (body strip
    2.5 mm under inter-panel seams, own JSON part "lining", skipped by make_fitting_blend). join_seams() exists but
    breaks sleeve membership (1517 hole rays) - don't use. pose_test: stride/crouch poses, VC_GREEN / VC_NOBODY.
- 2026-10-11 T2 beanie shiny in game (Tripo roughness map ~0.5 + metal speckles). prep_textures OVERRIDE: knit hats
  rough >= 0.85, no metal; global roughness floor 0.7. Bundle 1ca29545 installed. fitting/README updated (layering).
- 2026-10-11 from_fitting_blend: welds UV-seam splits of raw imports (female transfer maps back via widx); with two objects for one item the visible one wins.
- 2026-10-11 hand-fit gloves: unclip reach 8 mm (3 cm stretched the T1 thumb hole into a fin). PowerShell 'bash' = WSL (no /f paths): rebuild silently did nothing -> run from Git Bash, or tools/rebuild_from_fitting.cmd. Python text-mode edits on Windows turn .sh into CRLF: write with newline='\n'.
- 2026-10-11 hand-fit gloves now keep the modeled shape: only verts inside the skin step out (0.6 mm, no smoothing, no unclip). T1 user glove: median move 0 mm, 99% 5 mm (was 1.8 / 14 mm). Installed.
- 2026-10-11 FP gloves deformed (T2 thumb base dragged): FP rig/animations only drive main bones (vanilla FP_ARM uses no _sup_/palm bones); wrist helpers hang off ForeArmRoll4. geo_garment.fp_safe_weights(): gloves -> FP-safe bones only (helpers/palm -> nearest FP-safe ancestor, wrist helpers 50/50 Hand+ForeArmRoll4); other garments: wrist helpers only. Rebuilt T1 (fit), T2 (fit --raw), T3 + outfits (auto). Installed.
- 2026-10-11 T2/T3 gloves: SDCS Excludes=hands (XML 'Excludes' -> SlotData.BaseToTurnOff; vanilla gloves do the same; T2 closed shell, T3 two 5 mm holes). Gloves: fist_clearance() after weights (LBS fist; skin rays start 4 mm under skin, only fabric within 2 cm at rest; push away from hand, 5 passes). Installed.
- 2026-10-11 T1 drawstrings still flickered: they are flat closed tubes; Cloth moves both sides independently. pack_unity.single_sheet(): keep only forward-facing faces (236/450); Game/CharacterCloth is Cull Off (checked shader state) so the sheet shows both sides. Installed.
- 2026-10-11 T3 balaclava tightened: loose 8 mm, gap 3 mm, wide/deep 1.0, face_clear 4 mm, rigid mask move capped at 8 mm (was 24 mm: biggest nose of 16 faces), face unclip re-enabled with 15 mm reach (unclip_reach in CFG). Pokes 147/22.5k male verts (16 heads). Skull gap ~12-15 mm over the default head is mostly the 16-head envelope (~7 mm) + ears.
- 2026-10-11 per-head hat fit: pack_unity.head_shapes() adds one blend shape per head variant (16/sex; delta = head - envelope at 6 nearest head verts, faded 2-4.5 cm from the head) to every hat; DLL StitchPatch.FitToHead sets weight 100 on (tmpArchetype.Race+Variant:00).ToLower(), e.g. white01. Male T3: skull gap 13-21 mm -> ~11 mm on every head. Installed.
- 2026-10-11 hats now fitted + morphed relative to a REAL head, vc_blender.REF_HEAD = white04 (load_body(sex, head='ref') for kind head; shirts keep the envelope). Fitting file shows White 04 (old envelope head kept hidden as '<sex>_head (all 16 faces combined)'); backup fitting/VisibleClothing_Fitting.before_white04.blend. White 04 blend shape = 0, so a White 04 character shows the hat exactly as in Blender. Rebuilt T1-T3 hats from fitting; built, install pending (game running).
- 2026-10-11 T3 hand-fit tightened on rebuild: fit.py handfit_loose=6 mm (from_fitting conforms 4 passes), but the face front (in front of the ears, blended over 4 cm) keeps the hand-fitted mask; neck_gap 3 mm; close_seams now also for hats (mask/neck seam opened at the throat).
- 2026-10-11 T3 mask edge covered the left eye in game: weighted to LeftEyelidBot (animated blinks). fp_safe_weights(): hats fold facial bones (eyes/eyelids) into Head; keep Head/Neck/Jaw.
- 2026-10-11 the in-game T3 mismatch was MY non-raw rebuild (handfit tightening + hat seam closing snapped the mask's top edge to the hood opening). Removed handfit_loose from T3 and close_seams for hats; user builds hats with --raw; rebuilt T1-T3 --raw (eyelid weight fix kept: raw path uses garment_weights too). Installed.
- 2026-10-11 RELEASE 1.0.0: zip My Mods/Nexus Upload Safe/VisibleClothing_v1.0.0.zip (um publish check PASS vs Data + 7DaysToDie_Data); Nexus BBCode release/VisibleClothing_v1.0.0_Nexus.bbcode; public repo https://github.com/Relentless757/VisibleClothing (source/tools/docs only; .gitignore excludes _work, fitting blends+textures, unity/Assets/VC, models, binaries).
- 2026-10-11 1.1.0 FRAMEWORK: clothing packs = add-on mods (XML + bundle, no DLL) built by the same pipeline.
  tools/vc_pack.py (VC_PACK=<pack folder>, pack.json drives items/kinds/paths; no VC_PACK = base mod, output verified
  identical), tools/vcpack.sh new|fitting|build|install, tools/make_mod.py (ModInfo, items.xml new/replace, Localization),
  BuildClothing.cs -vcRoot/-vcBundle, tools/extract_game_data.sh (one-time _work/ setup from the user's own game,
  reproduces 40 files identically). DLL FitToHead: any mesh with a 'white04' blend shape is a fitted hat (was base
  bundle only). docs/MAKING_CLOTHING.md (routes A XML / B pack tools / C conventions), examples/XmlOnlyExample,
  examples/ExamplePack (built end to end; models/build/dist gitignored). NOT tested in game: XML example, example pack.
  Zip My Mods/Nexus Upload Safe/VisibleClothing_v1.1.0.zip (publish check PASS vs Data + 7DaysToDie_Data), BBCode
  release/VisibleClothing_v1.1.0_Nexus.bbcode. DLL + ModInfo installed (1.0.0 copies in _work/backup_installed_1.0.0).
- 2026-10-11 T2/T3 shirt sleeves clipped through the gloves (sleeve end reaches 2-4 cm past the wrist, partly inside
  the glove). geo_garment.push_over() (mirror of pull_under: ray along each outward shirt vert normal, outermost glove
  surface within 1.5 cm, push to 2.5 mm outside, capped 15 mm/pass, 5 passes, spread+smoothed) against all 3 gloves
  (+ pack gloves), run last in finish() (CFG over_gloves=False to skip). Female fit starts from the male shape BEFORE
  the push (c["_before_over"]) so nothing else changes: verified only verts within 6 cm of the wrist moved. Outfits are
  built by geo_garment.py (auto fit), NOT from_fitting_blend (that gives different T2/T3 outfits). Using unclip() with
  glove points (like boots) ran away (cuff moved 8-13 cm). tools/glove_check.py: male T2 sleeve verts under gloves
  178/39/212 -> 8/5/8. Bundle installed; 1.1.0 zip rebuilt.
- 2026-10-11 user re-did T2 shirt from a fresh FBX import + Elastic Grab on the sleeves: Elastic Grab moves the whole
  mesh (Kelvinlet), stretched edges up to 3x over the waist -> texture smear. Fixed by ARAP relaxation toward the
  import's edge lengths with soft data term (lam 0.1) + body collision 3 mm + seam ties (scratchpad arap2.py), handed
  over as fitting/T2_relaxed.blend; user touched up, built T2 --raw. User then refit T2 gloves (wider cuff: 240 T2
  sleeve verts inside) and T3 head. from_fitting_blend --raw now still runs push_over for shirts (only sleeve verts in a
  glove move; female derived from the pre-push shape). Rebuilt T2 (--raw) + T3 (geo_garment) outfits; glove_check:
  T2 0/0/0. 1.1.0 zip rebuilt (publish check PASS). Install pending (game running).
- 2026-10-23 IGP_Classic (IZY) weapons carry their own FP arms; buff IZYGlovesEffect (IGP_Classic/Config/IZY26513/
  7D1.0_Izayo_Visible_FPV_Gloves_mod/buffs.xml, requirement IsFPV + item tag IZY) hides the player's "hands",
  "hands_A", "body" with MinEventActionSetTransformActive (no parent_transform -> GameUtils.FindDeepChild(RootTransform)).
  Our "handsVC"/"bodyVC" stayed visible over the weapon's arms. DLL SetTransformActivePatch (postfix on Execute):
  hands/hands_A -> handsVC, body -> bodyVC, same active state, sibling of the switched vanilla part (Stitch instantiates
  every part under the same parent). Generic for any mod hiding arms this way. Built; install pending (game running).
  Fix 2: MeleeOverhaulProto (PackArms.cs Patch_KeepPlayerArms) refuses the pack's hides with a prefix returning false;
  Harmony still runs postfixes -> our gloves vanished while vanilla arms stayed. Postfix now checks __runOriginal
  (Harmony 2.13). Also: full gloves (Excludes=hands) DESTROY the vanilla "hands" (SDCSUtils: BaseToTurnOff ->
  Object.Destroy), so the sibling-of-vanilla lookup failed now and then (user needed a view toggle). Our part is now
  found by its own name with the same GameUtils.FindDeepChild(RootTransform) the action uses -> same rig.
- 2026-10-23 RELEASE 1.1.1: IGP/IZY first-person arms compatibility (SetTransformActivePatch), user-verified in game with
  IGP weapons (T1-T3 gloves) and MeleeOverhaulProto vanilla-arms on. Zip My Mods/Nexus Upload Safe/VisibleClothing_v1.1.1.zip
  (publish check PASS), BBCode release/VisibleClothing_v1.1.1_Nexus.bbcode.
- 2026-10-28 PORT to V3.3 (3.30 b18) and V3.4 (3.40 b6), test installs in F:\7 Days to Die Version Control\{3.3\7 Days To Die,3.4}.
  Same Unity 2022.3.62f2. Player assets: 3.3 identical to 3.2 (only female raider gear rebuilt); 3.4 rebuilt most
  bundles but bodies, 184 bones, all 32 heads and all vanilla boots are vertex-identical (extracted + compared) ->
  fits, bundle and XML carry over unchanged (12 clothing items identical in Data/Config/items.xml). Nomad shader
  template: same catalog address, same _Albedo/_Normal/_RMOE slots.
  Code: 3.3 Equipment moved m_slots (ItemValue[]) to ItemStackGrid, GetItems() removed, 13 slots (Backpack = 12;
  clothing still 8-11). setupEquipment reads slots via Equipment.GetSlotItem in all versions -> SetupEquipmentPatch
  now sets a slot mask and GetSlotItemPatch returns ItemValue.None for suppressed slots (no mutation). 3.4
  SDCSUtils.getPartNameWithVariant asks GearFitMatrixSO (not GearVariantMatrixSO) -> BootVariantPatch patches
  whichever of the two exists (same GetVariantOrEmpty signature). One DLL, byte-identical when built against 3.2,
  3.3 and 3.4. Installed into both test installs; not tested in game yet.
- 2026-10-28 texel density: sources are 4096 (HandsT3 2048) but builds were capped at 2048 (outfits) / 1024 (head,
  hands, feet), RMOE 1024. Measured px/m: ours outfits 1480-2340, hats 1600-2070, gloves 2700-3650, socks 1230-1910;
  vanilla (DXT5, body 4096 / head-hands-feet 2048, all maps) body 1750-2650, head ~4000, hands ~6000-8600, feet
  ~2800-4800. Tripo UV use 60-68% (vanilla 75-95%). Now prep_textures keeps source size (cap 4096), pack_unity hints
  outfits 4096 / small 2048 / RMOE half. Verified prep reproduces the old 45 PNGs byte-identically first. Bundle
  105 MB -> 300 MB (BC7). Old bundle in _work/backup_1.1.1/.
- 2026-10-29 T3 gloves looked like plastic: Tripo albedo is flat color, normal map nearly empty (std 3.9 vs albedo 24).
  tools/surface_grain.py: fabric grain from 3D value noise evaluated at each texel's point on the fitted mesh (same size
  everywhere, continuous across UV seams; gloves: one hand, both share UVs), whiteout-blended into the normal map, 6%
  into albedo, roughness floor 0.86. prep_textures option grain={mm,strength} (OVERRIDE / pack.json); HandsT3 1.2 mm x1.
  Gotcha: PIL resize of an RGBA map with alpha 0 zeroes RGB (premultiplied) - the RMOE must not be resized as RGBA.
- 2026-11-10 T3 gloves remeshed in the fitting file (live Blender): backup ClothingHandsT3old; join_triangles (cmp_uvs,
  only 556 quads: tiny Tripo islands), Subsurf level 1 with uv_smooth NONE (UV smoothing is what broke the user's own
  attempt), then size restore: per original vertex the offset back from its subdivided vertex point, spread over mesh
  EDGES (Euclidean IDW pulled between fingers: 64 verts into the hand). 3,410 -> 18,236 tris per glove; original verts
  back within 0.05 mm, surface within 0.2 mm median; texture check vs original 2.35% vs 1.77% baseline; skin pokes = the
  closed wrist cap (also in the original). Built --raw + grain, weights 36 FP-safe bones, sleeves glove_check unchanged.
- 2026-11-10 RELEASE 1.2.0: V3.2-3.4 (one DLL), vanilla-size textures, T3 glove remesh + grain. Zip
  My Mods/Nexus Upload Safe/VisibleClothing_v1.2.0.zip (289 MB; publish check PASS vs 3.2 and 3.4 Data +
  7DaysToDie_Data), BBCode release/VisibleClothing_v1.2.0_Nexus.bbcode. Branch port-3.3-3.4 merged into main.
- 2026-12-16 1.3.0 (unreleased): **cosmetic ids for pack armor.** The cosmetics window lists IsCosmetic armor, but
  unlock (scrapping) and wear go through Equipment.CosmeticMappingStringID, filled from game code before items load
  (SetupCosmeticMapping at the start of WorldStaticData.LoadItems; 3.5 adds CosmeticSetRegistrar's generated sets), so
  pack armor showed locked forever and packs used IsCosmetic=false. CosmeticIdPatch (postfix ItemClassArmor.Init):
  armor with IsCosmetic + VisibleClothingCosmetic=true gets id 0x40000000 | (FNV-1a(name) & 0x3FFFFFFF) - independent
  of load order and other mods, so saves + MP packets agree. armor_set.py emits both properties. DLL byte-identical
  built against 3.2, 3.4, 3.5.
  **AI upscale for Tripo maps:** prep_textures option `upscale` (e.g. 4096) runs tools/ai_upscale.py (spandrel,
  4x-UltraSharp .safetensors from Kim2091/UltraSharp on Hugging Face, sha256 36a340b5..., 67 MB) under ComfyUI's venv
  (F:\Game Related Programs\Creation Stuff\ComfyUI\ComfyUI\.venv, torch 2.10 cu130, RTX 4090: 14 s per 2048 map),
  cached in <out>/../upscaled. Measured px/m: Military/SWAT outfits 912/1029 at 2048 vs vanilla Commando body+gear 2411
  at 4096 (albedo fine detail 2.0 vs 5.7). surface_grain gained rough_floor (None keeps the map's roughness).
  **Fitting was not repeatable:** female fits differed per run (SWAT female outfit up to 21 mm, glove weights) because
  majority votes used max(set(x), key=x.count) - ties follow Python's per-process string-hash order - and join_seams
  walked a set of BMVerts (address order). Now max(list) / sorted by index; two runs give byte-identical JSON.
  tools/deploy.py: one deploy script for base + packs (exe-path game check, staleness, VC version gate, space, backup,
  md5).
  Opus review 2026-12-16: DEPLOYABLE for 3.5. Caveats: on 3.2/3.3 an unknown cosmetic id in a save throws in
  Equipment.Read (3.4+ clear the slot) - never rename released pieces, clear pack cosmetics before removing a pack;
  pieces show locked until one of each is scrapped (vanilla rule). deploy.py now copies to <install>\_deploy_<name>_<ts>,
  md5-checks, then swaps by os.rename (shutil.move's copy fallback could half-delete a locked folder) and puts the old
  copy back on failure; also checks 7DaysToDieServer.exe. Upscale cache key includes ai_upscale.py.
- 2026-12-16 1.4.0 (unreleased): **skin under pack outfits.** Vanilla outfits hide the whole base body
  (Excludes="body"); pack garments keep it (wrists, ankles, open collars show), so bent joints pushed skin through
  the cloth. tools/skin_cover.py (Blender, after the fit) marks the base-body vertices a garment fully encloses: every
  ray of a 60-degree cone around the vertex normal, started 1.5 cm under the skin, hits the garment within 30 cm; one
  extra ring kept around visible skin. 3.5 body mesh = 3314 verts, the same order as _work/body_<sex>.json (checked).
  SWAT/Military outfits hid ~2500/3314 body verts in 1.4.0 / packs 0.3.0 (see 2026-12-17 below: now ~3200).
  make_mod.py writes item property class VisibleClothingSkin ("male_body" = "3314:<base64 bits>"). DLL SkinCover
  (SetupEquipmentPatch.Postfix): masks of every drawn item (cosmetic choice included) OR-ed per sex + part; base parts
  some drawn item turns off (BaseToTurnOff, destroyed at frame end) skipped; each rig child "body" / "hands" / "feet"
  gets a mesh copy without triangles whose 3 verts are hidden, named "MeshMorph-VC-<mesh>" so DestroyViz frees it on
  the next rebuild (the shared asset is never touched; see the KFLib "Stitch-" lesson). Vertex count mismatch or an
  unreadable mesh: warn once, skin stays. DLL byte-identical against 3.2, 3.4, 3.5.
  **Material maps:** tools/material_map.py (PALETTE of 10 materials, features/selectors/atlas/preview),
  <pack>/materials/make_<Item>.py + <Item>_material.png; prep_textures applies per-material roughness / metallic /
  albedo gain, surface_grain takes a per-texel strength (no grain on plastic / metal). "glass" texels: pack_unity
  splits those triangles into a single-sided submesh with <Item>_glass.png (RGBA), BuildClothing makes a Standard
  Transparent "VCGlass_*" material (not converted by the DLL).
  **Opus review fixes (DEPLOYABLE, 3 should-fix):** (1) vcpack.sh ran Blender | grep under set -e: a pack with no
  hide_skin item stopped the build silently, and a Python error passed (Blender exits 0): now `bl` logs to
  build/<step>.log with --python-exit-code 1. (2) make_mod always removes an earlier pack's VisibleClothingSkin when
  it replaces an existing item's model. (3) a mask only applies when setupEquipmentSlot really found that item's
  model (SetupEquipmentSlotPatch -> SkinCover.Drawn): a missing bundle no longer cuts the torso away. Also: Apply only
  for an EModelSDCS entity; the skin ring welds seam twins by position; glass texels in the opaque texture get
  plastic's roughness (no mirror specks at the visor rim); the visor casts no shadow. Follow-up review (DEPLOYABLE): vcpack.sh deletes unity_build.log before Unity (a stale "[VC] built" passed a failed run) and stamps the bundle after a good run (Unity skips rewriting an unchanged bundle, which tripped deploy.py's staleness check); make_mod's replace path uses one remove (SDCS or VisibleClothingSkin: 3.5 logs every remove that matches nothing); SetupEquipmentSlotPatch has a Prepare() check. DLL 8a2c9deb.
- 2026-12-17 packs 0.3.1: **armpit skin.** User test in 3.5: skin still showed at the back of the armpits with the arm
  raised. The skin step left 14-19 enclosed visible patches per outfit (armpits ~80 welded verts each, inner arms,
  back bands): the bottom of the armpit crease sits in the gap between the garment's sleeve and torso (cloth 1-5 cm
  away, none along the normal), and elsewhere a few rays slip between shells. skin_cover.py now fills a visible patch
  that touches no open edge of the body mesh (neck / wrist / ankle seams) and where at most 5% of its vertices see out
  (half their rays escaping); the wrists past the cuffs stay. Outfits now hide ~3200/3314. Opus review DEPLOYABLE;
  limit: openings narrower than ~4-8 cm look enclosed too -> pack.json "skin_fill": false per item. The garments are
  double-sided, so a filled gap shows the cloth's inside, not a hole. VC DLL unchanged (1.4.0).
- 2026-12-18 **RIOT pack 0.1.0 + cloth drapes.** The user delivered a finished fit (`fitting/fitting.blend` =
  `RIOT-Fit-v2`, made outside this repo): Clothing Male / Clothing Female collections, the helmet mesh shared by both
  sexes, packed BaseColor / Normal / ORM / Sections (+ helmet Opacity) maps, and two helmet vertex groups for a nape
  drape: `RIOT_OuterDrape` (1226 verts) and `RIOT_DrapeFreedom` (0 at the attachment .. 1 at the loose edge).
  Facts: the drape is one island, a CLOSED thin slab (median 2.65 mm, max 7.8 mm) whose 113 boundary edges all meet
  the helmet at freedom 0. **Cloth:** pack item `"cloth"` -> `from_fitting_blend.cloth_faces()` keeps only the slab's
  outer side (ray back along the normal hits the slab within 8 mm = slab face; outer = faces away from the item
  middle; specks under 5% of the largest piece dropped): 1219 triangles / 777 verts, 1118 inner + rim triangles
  dropped. Face flag + freedom ride the weld as mesh attributes (`vc_cloth`, `vc_free`); `export_parts` -> part
  "drape" with per-vertex `cloth`, normals from its own faces (the mesh normals averaged the inner side in: 184 verts
  >45 deg off, some reversed, which would turn the backstop around). pack_unity: `CLOTH_PARTS` ("strings", "drape"),
  child named after the part, `maxDistance` carried. BuildClothing.AddCloth: drape = canvas settings (stretch 1,
  bend 0.6, damping 0.35, friction 0.4, world velocity/accel 0.5/0.8), per particle maxDistance = freedom x 0.06,
  collisionSphereDistance 0.002 (backstop: swings out, can't sag in). **Particle order:** Unity's cloth.vertices are
  in another space (none matched by position), so the build now proves "particle i = distinct position i, first
  seen" by shape: |at_i - at_j| / |u_i - u_j| over 777 pairs = 1 +- 1e-6 (throws otherwise). 148 pinned. Game side:
  Game/CharacterCloth (VC picks it for a renderer with a Cloth) is Cull Off and has no `_Cull` property (read from
  shaders_assets_all.bundle), so the DLL's `_Cull` = 2 never touches it: no DLL change. Unity Cloth ignores blend
  shapes; the per-head hat shapes move the helmet at most 3.8 mm at the drape seam (male; female 0), so no fade.
  **Also:** `mirror_one_glove` mirrored a glove PAIR whose median x is exactly 0 (sign 0): fixed. Palette + `suede`,
  `clothtape` (appended: NAMES order is the id order). prep_textures: `*_opacity*` map -> glass alpha (0.10-0.65).
  armor_set: SET_BONUS `melee_stamina` (StaminaLoss perc_add -5..-30% with meleeWeapon/knuckleSkill, as vanilla's
  melee perks). tools/make_icons.py (the SWAT icon script, now in the repo; per-kind default angles). Build with
  GAME_DIR set: vcpack.sh defaults to the 3.2 Steam install's config for the armor template.
  Skin: suit hides 2617/3314 (male; SWAT 3207): the shins (inside the tall boots) and the collarbone / shoulder-top
  band (rays leave through the open stand collar) stay visible.
  **Opus review (DEPLOYABLE with should-fix) and fixes, same day:** (1) the outer/inner side test failed on the hem:
  it turns out into a near-horizontal lip whose underside also faces away from the middle, so 200 triangles were
  simulated on both sides and 124 pairs dropped on both (holes). Removing unpaired (rim) faces does NOT separate the
  sides (one component, 99.7% self-partnered), and the plain spectral split leaves weakly tied patches with arbitrary
  signs (near-equal smallest eigenvalues). cloth_faces() now labels a signed graph (smooth neighbors same side, weight
  edge length x cos^2; partners opposite, weight sqrt(area)) along a maximum spanning tree, refines by neighbor vote,
  orients by the overall outward test, drops faces with no pull (rim), resolves leftover doubled pairs, and stops the
  build past 1% doubled or a 16+ vertex hole; optional `cloth.outer` vertex group overrides. Second Opus review: DEPLOYABLE (C# patches, gate, throw, tags correct)
  with should-fix: a partner ray that hits a crease NEIGHBOR (shares a vertex) pairs two outer faces (4 one-triangle
  holes); the speck filter joined by vertex, so slivers hinged on one vertex survived (ball joints in Unity Cloth).
  Fixed: rays look past faces touching the origin face; specks joined by edges; each tree piece oriented on its own;
  plus a notch fill (left-out face with 2+ kept edge neighbors facing its way is taken in, the face behind dropped
  unless held by 2+ kept neighbors; without that guard a hem folded onto itself oscillated between two holes).
  Result on RIOT: 1143 triangles / 630 particles (164 pinned), one edge-connected piece, 0 holes, 17 hem-tip specks
  (2 cm2) dropped, 4 fold pairs kept (0.35%), no slab face within 6 mm in front of any kept face (4 rays each),
  58 seam verts all freedom 0. A closed ring (full collar) still stops the build (two boundary loops). (2) VANILLA HIDES CLOTH: EModelBase.ClothSimInit
  (after every model build) deactivates every Cloth's GameObject; World turns it on for players only (not attached to
  a vehicle; other players within 25 m, 55 m aiming); NPCs never. The drape is the whole nape guard, so VC 1.5.0
  patches ClothSimInit / ClothSimOn: for cloths whose SMR has a VC_ material, outside baseRigFP / baseRigUI (the FP
  rig sits under the entity's Camera, so its cloths are in clothSim too; vanilla keeps them disabled), keep the
  GameObject active and set Cloth.enabled = isClothSimOn (only when vanilla really switched: prefix state / _force).
  Members identical in 3.2 / 3.4 / 3.5 decompiles; DLL 2d228953 built against 3.2 and 3.5 identical. deploy.py: packs
  with a "cloth" item need VC 1.5.0. (3) BuildClothing throws for a "drape" child without usable freedom. (4) Set
  bonus tags="primary,secondary" (vanilla Lumberjack shape; untagged also cut jump / swim stamina). (5) British
  spellings in tools comments and docs fixed (modeled, center, color).
- 2026-12-18 **RIOT 0.1.0 + VC 1.5.0 tested OK in 3.5** (user: "Tests passed", t7 all 14). **RIOT 0.1.1, snugger
  helmet:** the user scaled `RIOTHelmet` 0.872 in `fitting/VisibleClothing_Fitting.blend` (object scale, mesh recentered,
  ~108 verts hand-edited up to 6 mm). The shared mesh's recentering left the female `RIOTHelmet.001` (identity) at the
  world origin, so the pack writes the male world coordinates into the shared mesh at identity for both. Checked:
  topology and UVs identical, drape groups unchanged, coordinates match the user's file. Drape now 1144 triangles /
  631 particles (164 pinned), 0 holes, 5 fold pairs, 17 specks; renders male + female OK. Built, not deployed (t8).
  Opus review (2026-12-18): DEPLOYABLE WITH NOTES. Dist vs installed: only ModInfo, README.txt (version) and the
  bundle differ; same CAB, cloth 631 particles / 164 pinned; pack fitting.blend matches the user's helmet to 0.00006
  mm, other objects identical. Notes: the liner now sits up to 18.6 mm (m) / 11.2 mm (f) inside the head, hidden by
  the shell (the user's fit, kept); per-head shapes move the helmet up to 17.9 mm at the drape seam (was 3.8); chin
  cup / harness 1.6-3.1 mm from the jaw (beards); the put_helmet append left 9 orphan materials + 4 packed images
  in the pack fitting.blend (build unaffected). DEPLOYED to 3.5 2026-12-18 12:09 (user: "Review and deploy"),
  md5-verified; backup 3.5\_backup_VisibleClothing_RIOTArmor\20261218_120907. Untested (t8).
- 2026-12-18 **Jute strand cards (ghillie bulk), not shipped in any pack yet.** Concept images won't widen a garment
  (round 4 measured -14%..+9%), so a ghillie's bulk comes from Blender: `tools/jute_cards.py` (run in the fitting
  file's Text Editor: "VC Jute" sidebar tab; or `-b ... -P tools/jute_cards.py -- <Garment>`) scatters strip cards over
  the fitted garment, area-weighted (x optional vertex group `Jute`), skipping roots with garment within 5 cm in front
  (armpits, between legs). Each card walks the surface in 4 steps: limbs comb toward the hand/foot (bone segments of
  the reference skeleton, hard-coded in Blender space: Unity (x,y,z) -> (-x,-z,y)), trunk/head straight down; lift
  grows to the tip; random twist out of the surface; past a hem it hangs on for at most 6 cm. Each vertex stores
  `vc_anchor` (the garment point under it). Atlas: `tools/jute_texture.py` -> `fitting/textures/jute_ghillie_us.png`
  (2048, 16 tufts, every 4th a darker burlap strip; colors bled into the clear texels). Build: from_fitting_blend reads
  `<Item>_Jute` (not if Disable in Renders) -> part "jute" (weights, clean-up move and female offset from the anchor's
  nearest garment vertex; normals = the garment's there, sign checked); a one-hand glove's jute is mirrored with it.
  pack_unity: own child acc (two-sided, copy keeps the normals), first-person clip and head shapes by anchor;
  skin_cover and make_fitting_blend skip it. BuildClothing: `MeshData jute` -> child `<part>_jute`, Standard Cutout
  `VCJute_*` (cutoff 0.5, gloss 0.08, shadows on), texture import alpha + mipMapsPreserveCoverage. The DLL needs no
  change: it converts only `VC_*` materials, and StitchPatch's fallback strips the jute's neck vertices in first
  person (vanilla only strips _ClipFPV submeshes; SDCSUtils 3.5 checked). Test on the Military outfit (scratch copy,
  defaults 450/m2): 1761 cards, 17052 verts / 13530 tris (Unity 34104 verts after doubling; garment 40032); scratch
  pack built through Unity OK (prefab child bodyVC_jute, material keywords, texture meta checked), pose_test rest /
  aim / stride: cards follow arms and legs, no stretching. Scratch Unity outputs removed. Renders in
  `Custom Armor Sets\Tripo References\Ghillie\jute_demo\`. Not tested in game.
- 2026-12-18: docs/MAKING_CLOTHING.md gained "Two Tripo pieces, one item": join two fitted Tripo models into one
  object and bake one set of maps (Cycles: Diffuse color + Tangent normal, optional roughness) onto a packed `Atlas`
  UV, then hand them to the pack's `textures/<Item>/` folder. For the ghillie helmet (mask + hood with shoulder cape),
  which the user will join themselves instead of a two-texture build change. The build reads one mesh and one texture
  per item (`grab()` takes the first TEX_IMAGE; prep_textures finds the maps by name, metallic and roughness optional).
- 2026-12-18 **Ghillie Armor pack 0.1.0 (`packs/GhillieArmor`), BUILT, not deployed.** The user fitted the jute-free
  MultiCam Tripo pieces in `fitting/VisibleClothing_Fitting.blend` and joined mask + hood (male only), then asked for
  the remaining steps. `packs/GhillieArmor/scripts/make_pack_fit.py` builds the pack's fitting.blend from it (user file
  read only): male GhillieHelmet/Outfit/Gloves/Boots + female .001 copies, world transforms baked; the female mask +
  hood joined the same way (topology and UVs identical to the male, asserted). The female outfit fit was a 1.7M-tri
  mesh: its shape moved onto the male topology (40,629 verts) by UV (KD-tree over the dense mesh's UV triangles, match
  within 0.004 nearest in 3D and no more than 10 cm from the male vertex, seams averaged, 218 refilled from neighbors,
  3 outlier passes at 12 mm vs the neighbor median): within 0.4 mm of the dense fit (median; 9.6 mm max). Helmet:
  `scripts/bake_helmet.py`, Atlas UV = Average Islands Scale + Pack Islands CONCAVE margin 0.0005 (1292 islands; 42% of
  the square vs 24% at margin 0.004), Cycles bake Diffuse color / tangent Normal / Roughness at 2048. Trap: a uv layer
  reference taken before an edit-mode round trip reads the PRE-PACK copy afterwards (the female got the old UVs);
  fetch `me.uv_layers["Atlas"]` again (fixed). Jute: `scripts/make_jute.py` builds a `Jute` group per garment (hood:
  none on the mask's 4602 verts, the hood's front above the chin, inward faces; suit: none on inward faces and right
  under the cape, 3-7 cm) and runs jute_cards on male AND female garments (the build only derives female jute when it
  derives the female fit). Hood 900/m2, 0.10-0.22 m: 328 / 367 cards; suit defaults: 945 / 964. Tool changes:
  jute_cards names a `.001` garment's cards `<id>_Jute.001` (it replaced the male's before); make_icons draws the
  item's `_Jute` (shown state captured before the loop) and sets each material's active node to the base color
  image (Workbench showed the outfit's normal map); armor_set SET_BONUS `stealth` (NoiseMultiplier perc_add
  -5..-30%). Build 3.5: 8 prefabs + 4 jute children (VCJute_ Cutout), bundle 129 MB; XML replay 12/12 on vanilla 3.5;
  pose_test rest / head_turn / arms_up / arms_forward / stride / crouch both sexes: cape stays on the shoulders when
  the head turns; green specks in stride are body verts the outfit's skin mask hides (0 visible in the thigh band).
  My defaults, not user-chosen: LIGHT (Lumberjack), set bonus stealth, pieces stun/carry/reload/run_stamina, names
  Ghillie Hood / Suit / Shooting Gloves / Combat Boots, no jute on gloves and boots.
- 2026-12-18 **Ghillie Armor pack 0.2.0: slimmed + single-sided.**
  - **Request:** "Slim it down and repair any holes while preserving the UV's."
  - **Starting point:** 0.1.0 cost about 285k game vertices per wearer (RIOT 87k): every face doubled by pack_unity,
    since Tripo garments may be open shells.
  - **Audit:** every Ghillie garment is closed with consistent winding, except one male boot that was inside out.
    Drawn single-sided, its inside showed: the bare foot.
  - **Rejected:** Blender's Decimate opened holes (23 boundary and 11 non-manifold edges on the suit), crossed UV
    islands, and stalled on the helmet netting (genus 1733).
  - **New `tools/uv_decimate.py`** (numpy half-edge-collapse QEM over UV wedges):
    - Collapses: interior vertices collapse into a neighbor; seam vertices with 2 wedges only along the seam. Corners
      and material borders are locked.
    - Per-collapse checks: link condition, doubled triangles, normal flips, quality, UV flips.
    - Swim: every removed position+UV point must land in (or within `--seam-px` of) a new triangle, within `--tol`
      in 3D.
    - Seams: every original seam vertex of a straightened stretch must stay within `--seam-px` texels of the new
      edge (`--texels` = texture size).
    - `--inward` 0.5 mm. The first pass sank the suit up to 3 mm and skin specks showed on the chest.
    - Optional per-vertex `TOLV`: 1.5 mm on the mask.
    - Pre-repairs:
      - a 0.01 mm weld, as the build does: the female suit had 15 near-coincident vertices that the build's weld
        turned into a fold;
      - degenerate triangles;
      - fins (57 male / 118 female);
      - pockets;
      - inside-out pieces.
    - It stops unless the result is closed.
  - **Result:** suit 40,629 -> 24,878 / 24,812 vertices, hood 18,730 -> 14,844 / 14,891, boots 9,030 -> 5,887 / 5,749,
    gloves 4,886 -> 2,996 / 2,958.
    - Tolerances: 3 / 3 / 1.5 / 0.75 mm.
    - `--seam-px`: 2 / 0.5 / 2 / 2. The hood atlas's 1 px margin bleeds neighboring islands; the Tripo textures pad
      cleanly. Measured: gutter-vs-island color change by depth.
  - **Built:** about 123k game vertices per wearer (suit 47k, hood 36k, jute 24.4k, boots 10.6k, gloves 4.8k).
    Bundle 100.4 MB (was 129 MB).
  - **Round trip:** `packs/GhillieArmor/scripts/slim_export.py` / `slim_import.py`.
    - Vertex groups are recreated by name (Blender 5 keeps the names on the mesh).
    - A `VC_Mask` group replaces the "first 4602 vertices" rule.
  - **pack.json `single_sided`:** pack_unity skips the inward copy and stops unless every edge is shared by exactly
    two opposite-way triangles and every piece has positive volume. That check caught the weld fold.
  - **Opus 5.5 review** (DEPLOYABLE WITH NOTES) found two things; both are fixed:
    - **Seam bleed (bug).** The swim check accepted UV points outside the new triangles: it picked the best face,
      clamped, and checked 3D only. So straightened seams pushed hood triangles up to 10 texels into the gutter, 3.4%
      of samples. Fixed by the containment and seam-outline checks above. Now the hood's samples fall outside no
      deeper than the original's own (2 texels).
    - **Wrong shell_repair premise.** I had read culled-vs-unculled render differences on the female suit as
      see-through specks and written `tools/shell_repair.py` to push the inner wall back. But a closed, outward-wound
      mesh drawn single-sided can't show the background: every ray that hits it crosses as many front faces as back
      faces. Where the inner wall crosses the outer one, culling just reveals the outer wall, which is right. The
      repair was dropped from this pack (it had moved 1,170 female-suit vertices, a few on the ankle cuffs), and the
      tool is documented as two-sided only.
  - **Smaller fixes:** material borders locked; degenerate input triangles dropped; docs note that `single_sided`
    can't combine with a glass map and that merged pants follow the outfit.
  - **`tools/pose_test.py`:** new `VC_CULL=1`. With VC_NOBODY + VC_GREEN, green inside the unculled silhouette is a
    real hole.
  - **Jute cards kept:** roots a median of 0 mm from the new surface (p99 about 2 mm); weights come from the nearest
    new vertex.
- 2026-12-18 **Ghillie 0.2.0 tested in 3.5: some jute pitch black, too thin (t9.3 fail).** The user also asked for jute
  physics, vanilla Assassin's piece bonuses, and a new full-set bonus: crouch still for 2 s = undetectable by any
  entity, reset by noise. **VC 1.6.0 + Ghillie 0.3.0, BUILT, not deployed (t10).**
  - **Black jute:** the cards used Unity Standard (Cutout), which the game's deferred pipeline doesn't light like its
    own materials. `GameShader.Convert` now swaps `VCJute_*` to a copy of Game/Character: `_ALPHACUT_ON`, `_AlphaCut` 1,
    `_AlphaCutoff` from `_Cutoff`, `_Cull` 0, `_RMOE` from `_DetailMask`, `_Normal` default. The Game/Character
    defaults come from shaders_assets_all.bundle: `_RMOE` white would mean metal 1 and emission 1, so the build writes
    `<Item>_jute_rmoe.png` (rough 0.9, metal 0, emission 0, occlusion 0.55 root to 1 tip, 256 px, linear). The shader
    never reads the face side, so cards are single now: `double=False`, half the jute vertices. The FP neck clip goes
    through vanilla's `_ClipFPV`; VC's own fallback skips materials that have it.
  - **Denser:** `make_jute.py` hood 1600 (was 900), suit 900 (was 450); `--cards-only` keeps the slimmed meshes'
    `Jute` groups. Cards: hood 577 / 645, suit 1,895 / 1,925 (male / female). The demo close-up had 1,761.
  - **Physics:** vanilla `SDCSUtils.MatchRigs` -> `AddRequiredChildren` copies any GearBoneMap bone that is missing
    under its same-named parent, before Stitch, and `SanitizeRig` removes it again. So swing bones need no rig code.
    - `pack_unity.jute_springs`: cards (connected tri components) grouped by the main bone that owns their tips,
      k-means on the roots, about 28 cards per bone. Each bone `VCJ_<item>_<nn>` has +Y down the cards, +Z out of the
      garment, and a `_tip` child. Weight on it is 0.9 t^1.3 (t: root 0 -> tip 1), the original top-3 weights scaled
      by the rest. Result: suit 68 / 71 bones, hood 23 / 23.
    - BuildClothing makes the bones from the JSON `springs`.
    - The DLL's `JuteSpringRig`, on the rig's Origin, runs a verlet spring per bone in LateUpdate: stiffness 0.12,
      keep 0.86 per 60 Hz frame, droop 0.3, sway, at most 40 degrees, never into the garment, reset on a teleport
      over 0.5 m. Not in FP or UI; rests when not visible or past 40 m.
    - Checked offline (`spring_test.py` from pose_test): with the bones at rest the posed jute matches anchor
      skinning; swung 35 degrees the tips fan out up to 25 cm and the roots stay.
  - **Assassin bonuses:** `armor_set.py` keys `sneak_damage`, `sneak`, `agility_speed`, `silent_crouch_run`, exact
    copies of vanilla's armorAssassin* effect groups. The boots display as `dSneakSprint` because armorLight already
    lists `dNoiseMultiplier` as "Noise Increase".
  - **Still camo:** `still_camo` set bonus = a buff with a `<tags value="vcStillCamo"/>` child (buff tags are a child
    element, not an attribute) and no effects. The DLL's `StillCamo` runs on the server:
    - Postfix on `PlayerStealth.TickServer`: crouched, not attached, speed input under 0.05, horizontal drift under
      0.1 m/s for 2 s = hidden. Hidden adds the buff `buffVCStillHidden` (base mod Config) and holds `lightLevel` at 0.
    - Postfix on `Entity.IsIgnoredByAI`: true while hidden.
    - Prefix on `AIDirector.NotifyNoise`: an audible noise (`AIDirectorData.FindNoise`, volume x scale > 0) unhides
      first, so the noise still counts.
    - `EntityBuffs.AddBuff` gained a parameter in 3.5, so it is called by reflection and one DLL still serves
      3.2-3.5.
  - **deploy.py:** `JUTE_VC = (1, 6, 0)` is required when the pack has jute or uses `vcStillCamo`.
  - **Bundle:** 100.4 MB, 185 swing bones + 185 tips, jute materials with `_DetailMask` set.
  - **Opus 5.5 review: DEPLOYABLE WITH NOTES.** I fixed four of its findings:
    - **Light level 0 never stuck (bug).** `PlayerStealth` is a struct, and the postfix took a copy. Now
      `ref PlayerStealth __instance` and `Tick(ref ...)`. Without the fix SCore NPCs, which judge sight only by
      `Stealth.lightLevel` and never call IsIgnoredByAI, still saw a hidden player.
    - **Attacking never ended Hidden.** Melee swings have no `<Noise>` in sounds.xml. New Prefix on
      `EntityAlive.ProcessDamageResponseLocal`, which both the host's hits and the server's copy of a client's hit go
      through: a hit by a hidden player reveals them first, so the victim gets its revenge target.
    - **Springs depended on frame rate.** The trail was 0.18 m at 30 fps and 0.03 m at 240. Now a velocity spring
      (Pull 432/s^2, Drag 8.4/s) in equal substeps of at most 1/240 s, with the origin interpolated. A Python copy of
      the loop gives 8.5-8.9 cm of trail at 6 m/s from 20 to 240 fps. With 1/60 s substeps it was 1.7 cm vs 8.5 cm,
      because the length limit drags the end along with a long origin step.
    - **Wide groups.** A group's roots now spread at most 12 cm from their mean (`SPRING_MAX_RADIUS`, split by
      2-means). Suit 132 / 122 bones, hood 30 / 32.
    - **Left as is:** blood-moon hordes skip a hidden player (spec: "any entity"). Reloading, eating and opening the
      bag break it (they make AI noise). A positional sound with no entity never does.
    - **Re-review (Opus 5.5): DEPLOYABLE WITH NOTES.** All four fixes are verified:
      - HarmonyX 2.13 passes the real struct for a ref `__instance`.
      - lightLevel is recomputed from scratch each tick.
      - Every SMR's bones match its bindposes, and the root spread is at most 0.12 m.
      One more frame-rate issue: substeps used the end-of-frame bone turn, so a sleeve kicked to 45 degrees at
      20-30 fps (31 at 1000). Fixed by slerping last frame's bone rotation to this frame's per substep, and the angle
      limit now tests a dot first. The sim (`rot_sim_new.py`) gives a sprint arm swing of mean 13.9-15.8 degrees and
      max 26-31 from 20 to 1000 fps.
    - **Noted, left as is:**
      - A player's own turrets, traps, junk sledge, drone and explosives report the owner as the attacker, so their
        hits end Hidden too.
      - A remote client's light meter shows the real light (the packet goes out before the postfix).
      - Within about 0.5 m, the near sight threshold of -2 still sees a light level of 0.
    - DLL de2deb83, byte-identical built against 3.2 (Steam install), 3.4 and 3.5. Bundle cddd3d90.
- 2026-12-18 23:50 **VC 1.6.0 + Ghillie 0.3.0 DEPLOYED to 3.5** (user: "Deploy"). deploy.py md5-verified 6 + 15
  files; installed folders identical to the build (DLL de2deb83, bundle cddd3d90). Backups:
  `3.5\_backup_VisibleClothing\20261218_235041` (1.5.0), `3.5\_backup_VisibleClothing_GhillieArmor\20261218_235042`
  (0.2.0). Untested in game (t10).

## 2026-12-19: Ghillie 0.3.1 + VC 1.6.1: harder to hide; black jute = Torch's GTAO

User, after playing 0.3.0: "It seems the black jute is caused by the Mod Torch with it's Ambient Occlusion(GTAO)
setting on." and "The armor is currently OP, if it's not too costly on performance, becoming hidden shouldn't work on
entities that are targeting the player, so the player would have to lose sight first then crouch to go hidden.
Turning the camera would also reset the buff."

- `StillCamo.Tick`: the 2-second count runs only while no living entity has the player as its attack target or
  revenge target (`Hunted`, a pass over `world.Entities.list` every 0.25 s, only while crouched and still). Being
  targeted while hidden reveals the player.
- Facing or camera pitch more than 5 degrees from where the still spell began starts it over (`refRot`).
- Text: set buff "Once nothing is after you, crouch and hold still for 2 seconds: ... until you move, look around,
  stand up or make a noise."; item cards "Full Set Bonus: Shake off pursuers, then crouch and hold still to vanish.";
  Hidden buff mentions looking around and hurting something.
- `deploy.py`: `CAMO_VC` (1, 6, 1) for packs with the camouflage; `JUTE_VC` stays 1.6.0 for jute alone.
- Black jute: not changed. The game's hair shader `Game/SDCS/Hair` is forward-only (no DEFERRED pass), a lead for
  keeping the jute out of Torch's GTAO; needs an in-game test (lighting and shadows change).
- DLL 013aa68e (identical built against 3.2, 3.4 and 3.5). Pack: only Localization.csv, ModInfo.xml and README.txt
  changed; bundle still cddd3d90.
- Opus 5.5 review: DEPLOYABLE WITH NOTES. Fixed: a hunter look on the tick the player would vanish (the 0.25 s
  throttle could miss a zombie that just spotted them); players and drones don't count as hunters (medic drone targets
  its owner; friendly fire leaves a revenge target); turning uses the host's camera (`vp_FPCamera.transform`), since
  in third person the body follows the camera only past ~18 degrees; set-buff text adds "hurt something, or
  something spots you". Left as is: blood moon = no hiding; a wounded zombie hunts 20-40 s; remote third-person
  camera turns aren't seen by the server; stun/concussion shake counts as looking around; investigating zombies
  (lost sight, walking to the last-seen spot) don't count.
- DLL after the fixes: 8a5dcca7 (identical against 3.2, 3.4 and 3.5).
- 2026-12-19 00:48 **VC 1.6.1 + Ghillie 0.3.1 DEPLOYED to 3.5** (user: "Deploy"). deploy.py md5-verified 6 + 15
  files; installed folders identical to the build (DLL 8a5dcca7, bundle cddd3d90). Backups:
  `3.5\_backup_VisibleClothing\20261219_004851` (1.6.0), `3.5\_backup_VisibleClothing_GhillieArmor\20261219_004852`
  (0.3.0). Untested in game (t11).

## 2026-12-19: the four armor sets as one mod; repos

User: "Commit and push Visible Clothing and the armor packs to Git". This repo is public and keeps `packs/` out, so I
asked where the packs go; user: "New plan. Push Visible Clothing, merge the individual armor packs into one, then
push the combined pack as a private repo."

- Visible Clothing 1.6.1 committed and pushed: `2c5ab10` on branch `vc-1.6.1`, merged into `main` as `3b248b3`.
- `tools/combine_packs.py` (new): builds `packs/dist/VisibleClothing_ElisksArmorPack/` ("Elisk's Armor Pack
  (Visible Clothing)" 1.0.0) from `packs/combined.json` and the four built packs (Ghillie, Military, RIOT, SWAT, in
  their old load order). XML: one `<configs>` per file with each pack's patches in order; Localization.csv merged
  (a key in two packs stops it); bundles and icons copied unchanged; ModInfo.xml written last.
- Check: lxml replay of the four separate packs' patches vs the combined mod's on the 3.5 configs: all 7 XML files
  identical (c14n), 0 xpath misses; 48 localization rows identical; 20 Resources/UIAtlases files byte-identical. So in
  game the combined mod is the same content as the four installed packs.
- `tools/deploy.py`: target `packs` (a folder with combined.json) checks each member like a single pack, refuses if a
  member was rebuilt after the combine, and on `--go` moves the separately installed members to
  `_backup_<member>\<timestamp>` (put back if a later rename fails). Every target: refused if another installed mod
  already carries one of its bundles. Tested on a fake install: dry run, install, reinstall, a single pack refused
  while the combined mod is in, a failed final rename (all four put back), Visible Clothing 1.6.0 refused.
- The pack sources are their own private repo, `packs/` itself: https://github.com/Relentless757/ElisksArmorPack
  (`871da75`). `fitting.blend` files are in Git LFS (RIOT's is 132 MB); builds, `.blend1` and
  `fitting.before_*.blend` stay local. Not deployed: 3.5 still has the four separate packs.
- Opus 5.5 review: DEPLOYABLE WITH NOTES. Fixed: deploy.py puts every moved folder back even when one rename fails
  and says what is left where (backup folders are made inside the try); refuses when combined.json changed after the
  combine, or when the combined mod's bundles and icons don't match its members' (md5), since deploying moves the
  separate members aside; refuses two targets of one command that carry the same bundle. combine_packs.py reads
  Localization.csv as CSV (quoted line breaks, blank lines, quoted keys) and takes the Visible Clothing version for
  its README from deploy.py's own checks (combined.json's `requires_vc` dropped). Load order: harmless (every pack
  xpath targets vanilla nodes; only SoD2Wardrobe moves relative to SWAT, sharing just loot/trader lists). All tests
  rerun, plus the new failure cases.
- `References/` (the SWAT concept images) is git-ignored here now, so it can't be published by accident.
- 2026-12-19 01:16 **Elisk's Armor Pack 1.0.0 DEPLOYED to 3.5** (user: "Deploy it"). deploy.py md5-verified 30
  files; installed folder identical to the build; VC 1.6.1 there. The four separate pack mods moved to
  `3.5\_backup_VisibleClothing_<Set>\20261219_011634` (Ghillie, Military, RIOT, SWAT). Untested in game.
