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

## 2026-12-19: Ghillie 0.3.2 (Elisk's Armor Pack 1.0.1): jute normals face out

(The start of this entry was lost: commit 4bc753d cut this log down to its last lines, and later entries were
appended to that stub. The history above was restored from 6531aa3 on 2026-12-21. What 0.3.2 changed is in the
4bc753d commit message.)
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

## 2026-12-21: gas masks as helmet mods (VC 1.7.0, Gas Masks 0.1.0, Elisk's Armor Pack 1.4.0)

User: "Put them in game. I'm not sure if this already exists in vanilla, but they will provide radiation
resistance(military being best, Scavenger worst.)."
- Vanilla has the stat (`ElementalDamageResist`, tag `radiation`) but it never works: `Equipment.CalcDamage` runs only for
  `EnumDamageSource.External` (`DamageSource.AffectedByArmor`), and every radiation source is a buff (Internal by default,
  BuffsFromXml). Vanilla's hidden `modRadiationReady` is perc_add on a base of 0: nothing. Fallout and storm take health with AddHealth (no
  damage type at all).
- `src/RadiationResist.cs`: prefix on `EntityPlayerLocal.DamageEntity` (internal radiation damage) and on
  `MinEventActionAddHealth.Execute` (buffs named buffWasteland_* / *radiat*, or damage type radiation). Whole points with
  a carried fraction: the built DLL's `Split` averages exactly 0.25 / 0.5 / 0.75 of 1-point hits over 4000 hits.
- `src/HelmetMods.cs`: the game never draws installed mods. An item_modifier with an SDCS class is drawn from the
  setupEquipment postfix with the game's own setupEquipmentSlot + Stitch, only with a helmet that has one of the mod's
  installable tags, not in first person. `VisibleClothingMasked` drops a piece of the helmet under it (ghillie balaclava).
- Tools: pack.json `modifier`, `rigid_bone`, `follow_face`, `under_mask`, `localization`; armor_set piece `tags`.
  `face_shapes` (pack_unity.py): each point moves with the skin it covers, averaged wider the farther off the face it is;
  at most 0.05 mm under its fitted clearance on all 32 heads (heads differ from White 04 by up to 30 mm).
- `packs/GasMasks`: Military 75% (military loot, ProbT3 x 5%), Police 50% (police cars ProbT2 x 5%, traders modsTier2),
  Scavenger 25% (random armor mods, traders modsTier1, workbench recipe). Defaults of mine, to tune.
- `Config/buffs.xml`: fallout timer 3 -> 12 / 6 / 4 min; storm stage 1 30 s -> about 2 min / 1 min / 40 s; behind xpath() guards
  (AtmosphericWeather removes the storm stages).
- Checked: DLL references resolve on 3.2, 3.4, 3.5; replay on vanilla 3.5 (75 ops) and on the full 124-mod list (74, storm
  patch skipped): all matched; loot groups defined before use; ghillie mask = bundle vertex order (0 partly hidden
  triangles); renders of 3 masks x 6 helmets, plus other faces and the female fit; head_turn pose. The other sets'
  bundles are byte-identical to 1.3.1.
- Not testable offline: patches on SDCSUtils (Unity calls). Nothing tested in game yet.
- Opus review: DEPLOYABLE WITH NOTES; checked against the game code and fixed: (1) the equip events also fire for the item
  in the player's hand (`Hand.Equip` / `Unequip`), so a loose mask on the toolbelt set or cleared `.vcRadiationResist`:
  both triggers now require `IsEquipped`; (2) deploy.py now refuses a pack whose pack.json or Config/ was edited after its
  build; (3) the xpath() conditions end in `/@name` (the game logs the whole matched element); (4) README: why
  modRadiationReady does nothing. (5) Save safety: item mods whose item is gone make the game misread the rest of that
  inventory (`ItemValue` read / write treat ItemClassModifier differently), so masks must go before a rollback or
  removal: in the READMEs.
- 2026-12-21 16:43 DEPLOYED VC 1.7.0 + pack 1.4.0 to 3.5 (user: "Deploy"): 6 + 41 files md5-verified, installs identical to the
  builds (DLL 262e15fb, gas mask bundle 3cfc3041). Backups: 3.5\_backup_VisibleClothing\20261221_164342 (1.6.1) and
  3.5\_backup_VisibleClothing_ElisksArmorPack\20261221_164343 (1.3.1). Untested in game (t21).
- 2026-12-21 (evening) User: "The masks work great." Asked for quality levels 1-6 (+4 points each, current values = quality 1)
  and no fallout timer slowdown (the storm patch went too: my extension of it, told to the user). GasMasks 0.2.0 / Elisk's Armor Pack 1.5.0 built, NOT deployed: radiation_resist is
  now a list of six percentages (make_mod.py: tiered passive + display value, ShowQuality, QualityMin 1 so masks from
  1.4.0 load as quality 1); Config/buffs.xml and the cvar .vcRadiationResist removed. DLL rebuilt, byte-identical to 1.7.0
  as deployed (only a comment changed). XML replay on 3.5: 73 ops, nothing unmatched, vanilla and the full mod list.
  Opus 5.6 review: DEPLOYABLE WITH NOTES, no functional defect (values and Split run in the game's own Mono; saves read
  cleanly both ways). Wording fixed. To tell the user: without the storm patch, a storm blocks max health and stamina in full.
- 2026-12-21 (evening) Biome gear models (a user request): the user picked "All four A"; turnarounds from clay body views
  (Custom Armor Sets\Tripo References\BiomeGear).
- 2026-12-21 18:59 DEPLOYED Elisk's Armor Pack 1.5.0 to 3.5 (user: "Deploy"): 41 files md5-verified, install identical to the
  reviewed build. Base Visible Clothing 1.7.0 unchanged. Backup of 1.4.0: 3.5\_backup_VisibleClothing_ElisksArmorPack\20261221_185959.
  Untested in game (t22). The user was told that a storm blocks max health and stamina in full again; no answer on that yet.
- 2026-12-21 (night) Biome gear: the user now wants me to make the models, with physics on everything that should move,
  Radiation Gear first. Model in Custom Armor Sets\BiomeGear Radiation (RadiationGear.blend, README with how to edit and
  the script order). Suit from Tripo H3.5 (75 credits), cut up in Blender; canisters and meter modeled there. Male body
  only, not rigged, not in any mod. Next, after the user's look: female fit, rigging, one shared cloth child for skirt +
  cape, swing bones for the canisters and the meter, the eye toggle.
- 2026-12-21 (late night) User: "Put it in game." Radiation Gear built as its own add-on `packs/BiomeGear`
  (VisibleClothing_BiomeGear 0.1.0) + Visible Clothing 1.8.0 (src/BiomeGear.cs). NOT deployed.
  - Toggle: right-click the gear slot; metadata `vcGearShown` on the worn item (saved + sent to others by the game, no equip
    events, so hazard timers stay). Prefix reads every other gear and, with one shown, armor + clothing slots as empty;
    vanilla draws the body (SDCS on the item), the DLL draws head / hands / feet from the `VisibleClothingGear` class.
  - Eye: UISprite added to vanilla's XUiC_EquipmentStack from code, so no UI mod needs a patch.
  - Physics: skirt + cape = one Unity Cloth (max 11 cm, chest capsule left out); filters and meter = GearSwingRig on `VCS<angle>_` bones.
  - Tools: `bone:` pins, `seams`, cloth `sheet`, `swing`, per-item `single_sided`, `fixed_shape`, `gears`, gear_motion.py.
  - Gloves: fingers moved up to 23 mm onto the game's finger bones; female fit from the body difference.
  - Checked: DLL 554 references resolve on 3.2-3.5 and compiles to the same bytes against each; seams closed (295 shared
    points per sex); run / turn / crouch / jump and fist / wrist / arms up / head turn renders, both sexes; xpath hits 1 item.
  - Opus 5.6 review, checked and fixed: (1) 3.5's Nomad cloth no longer uses Game/CharacterCloth, so cloth sheets were drawn
    from one side only (also the RIOT nape drape and the T1 drawstrings in 1.6.0-1.7.0 on 3.5): Convert now turns culling off
    for every Cloth; (2) without the 1.8.0 DLL the pack would hide the whole character under a coat: gears behind
    `mod_version('VisibleClothing') >= version(1,8,0)`; (3) swing drag was on the world velocity, so the filters were pinned
    at 40 degrees at a run: now relative to the belt + a little air drag; (4) controller: "take half" button toggles;
    (5) seams_sheets excuses only small pieces.
    Re-review: fit to install in the 3.5 test game; its two last points fixed after it (not re-reviewed): the controller's
    Inspect button also counts as a right click (ignored now), and the swing spring is measured from the belt's previous spot
    (the meter leaned at its limit at a run).
- 2026-12-21 A user reported that the "noise connectors" can't go on boots or gloves (which ones wasn't said). Vanilla: both
  Muffled Connectors mods have blocked_tags noMods,lightArmor,assassin. In Elisk's Armor Pack that blocks the shared Army
  Combat Gloves and Boots (light) while the Medium / Heavy outfit and the helmets take them. Not a bug; nothing changed.
- 2026-12-21 22:09 DEPLOYED Visible Clothing 1.8.0 + VisibleClothing_BiomeGear 0.1.0 to 3.5 (user: "Deploy"): 8 + 4 files md5-verified,
  installs identical to the builds (DLL aca1f711, bundle 52eed814). Backup of 1.7.0: 3.5\_backup_VisibleClothing\20261221_220906.
  To undo: remove VisibleClothing_BiomeGear and put the backup back. Untested in game (t23). Not committed.
- 2026-12-21 (night) User tested 1.8.0 / 0.1.0: "Other than that it's great!", worn backpack doesn't sink in. Three points, all fixed in
  Visible Clothing 1.8.1 + BiomeGear 0.1.1 (NOT deployed yet):
  - "the cape shifts forward when crouched" in first person: FPV Legs draws the third-person body and straightens its spine in
    OnPreCull; Unity's cloth keeps the crouch animation's bent spine, so the cape floats before the camera (reproduced offline).
    GearFirstPerson hides capes and the shoulders of the local player's third-person gear while in first person.
  - "a physics enabled cape, and a static cape underneath": the suit's own cape was still in the coat. split.py now replaces it.
  - "gloves look a little low quality": Tripo painted reflections into the color and marked leather as metal. Own 4096 texture
    (glove_tex.py), 7.6k -> 13.1k triangles.
  - Model side: the user didn't know the suit was a Tripo base (they expected Blender, like the gas masks). Say so up front.
  - Opus 5.6 review: OK to install 1.8.1 + 0.1.1 in 3.5, only low findings; its two one-line fixes are in (a cape switched on again by
    the game while in first person; a long cape counts as one by its top edge). Not deployed yet.
- 2026-12-22 (night) Smoke Gear. The user chose "Blender from scratch" for the remaining gears (no Tripo), then "Put it in game".
  - Model: `Custom Armor Sets\BiomeGear Smoke\` (README there). Pack BiomeGear 0.2.0, Visible Clothing 1.9.0 (1.8.1's fixes included; 1.8.1
    and 0.1.1 were never installed on their own). DEPLOYED to 3.5 2026-12-22 01:20 (user: "Deploy"), md5-verified, installs identical to
    the builds: DLL 6b76ec64, bundle cb626cf6. Backups: 3.5\_backup_VisibleClothing\20261222_011959 (1.8.0),
    3.5\_backup_VisibleClothing_BiomeGear\20261222_012000 (0.1.0). Untested in game, not committed.
  - The face shows through the visor: the gear's Excludes leaves out `head`; the head piece has `follow_face` for the 16 faces.
  - biomeWeatherItem2-4 extend biomeWeatherItem1: `param1="SDCS,VisibleClothingGear"` on their Extends keeps them from inheriting it
    (DynamicProperties.CopyFrom skips excluded classes).
  - GearHidesAttached: RE Inventory's worn pack ("tempPrefab_gridBackpack...", an object under the player, not equipment) isn't
    drawn while a gear with `hides_attached` shows (Renderer.forceRenderingOff). Equipment slot 12 (Backpack, 3.3+) reads as empty then.
  - Tools: vertex groups `stiff:` and `Swing`, items `first_person: false` and `glass_as_painted`, gear_motion draws the face, checks for
    skin (BG_LEAKS) and other faces (BG_FACE). It found a strip of neck between collar and coat at a run: the hood got a bib.
  - Opus 5.6 review: no crash, leak or save risk. Fixed after it: torn mask rubber at the temple on 14 of 16 male faces and all female
    ones (`"follow_face": "smooth"`: a push out of the skin takes its surroundings along; the old rule stays for the gas masks); harness
    leftovers with FPV Legs (vertex color r = 254 marks pieces that go entirely, GearFirstPerson.Whole); an empty submesh when a whole
    piece is glass; the pack readme's Visible Clothing version.
- 2026-12-22 (night to morning) User: "Done most of the tests. The radiation cape clips into the upperback, most noticeable while moving." + texture their Snow Gear
  model, start the Desert Gear, "look into adding LittleRedSonja_NeverEnough support for the armor pack (and possibly clothing as well?)", camos as colors.
  Built: Visible Clothing 1.10.0, Elisk's Armor Pack 1.6.0, BiomeGear 0.2.1 (deployed, see the end of this entry), nothing committed.
  - Cape: Unity's cloth goes past its limits (45 mm allowed, up to 84 mm measured; the backstop is soft too), gear_motion.py's own solver doesn't. Everything under
    the cape sits up to 22 mm deeper now (fit_gear.py `sink`), cloth `solver` 240 and `inertia` [0.2, 0.5] (new options). Seen from behind in a sprint in the game:
    97.6 -> 1.8 cm2 of plate through the cape, female 1 cm2. New tool: tools/cloth_probe.py (the built prefab in Unity).
  - Dyes: src/GearDyes.cs. Never Enough Colors keeps color names on the item; its colors are painted into a copy of the albedo by zones (tools/dye_maps.py) and set
    on the drawn part's own material. Never Enough's DLL was not decompiled: only its XML, type and method names. Off without that mod.
    15 camos (packs/Camos), laid over the piece by rest position in the front, side and top directions.
  - First attempt replaced the material: wrong, vanilla copies materials per part and destroys them with it. And every outfit's part is called "bodyVC", so the camo
    of every outfit after the first was drawn with the wrong mesh (= not at all). Both found in the running game.
  - Clothing: shirt and pants separately, patches, logos and buttons stay; "Modify" entry added because clothing has no mod slots. The 305 MB clothing bundle is
    unchanged, its dye maps are in Resources/vc_dye.unity3d (4 MB).
  - Checked in a scratch copy of 3.4 with its own Mods and saves (_work/ingame_test): all sets, both sexes, first person (also with FPV Legs), character window, Never
    Enough's own panel incl. clear and cosmetics, save and reload, lost render textures, 24 outfit changes, without Never Enough. Not checked: multiplayer, 3.5 itself.
  - Snow Gear textured, Desert Gear modeled (Custom Armor Sets\BiomeGear Snow, \BiomeGear Desert): neither is in the game yet.
  - Opus 5.6 review: no blocker for 3.5. Fixed after it: (1) `XUiC_ItemStack.StackLocationTypes` got a new first value in V3.3, so a DLL built against 3.5 compared the
    wrong numbers on 3.2 (Modify on loot instead of on the backpack; no reference check sees this): read by name now, like `ItemStack.itemValue` (field in 3.2, property
    from 3.3 on); (2) no Modify entry at traders; (3) an item worn as its own cosmetic ignored its dyes, because Never Enough writes the cosmetic names then: DrawnArmor now
    says where the model comes from; (4) one failed hook no longer stops the others; (5) spare painted textures are limited to 48 MB; (6) deploy.py also compares the
    painter bundle with clothing_dyes. Re-review: all of it holds, fit to install in 3.5. After it only ShowItem(null, null, false) was added, its own suggestion.
  - Also tested in the scratch copy together with the user's AshfallUI 1.3.0, RE Inventory 2.6.0, Vanity Vault, LittleRedSonja's armor pack 03, TacticalSmartWatch, CustomFPVFov, Gears,
    Quartz and Torch: no errors; dyes work in AshfallUI's Modify window (character view), on worn pieces and on clothing. LittleRedSonja's own armor shows a camo as its average color.
  - Brightness (found in the first-person view in the sun, after the reviews): a dye was about twice as bright as the same color on vanilla and LittleRedSonja's armor
    (khaki 0.43 against 0.21, green 0.21 against 0.12, measured on the character's back at noon), so light camos washed out and white had no folds. The painter now
    multiplies dyes by 0.45 and levels highlights off below 0.6: within 9 to 17 percent of vanilla armor now. Camo Night and Camo Blood Moon got brighter colors
    to make up for it. Lesson: judge colors in the noon sun, next to vanilla armor, not only in evening light.
  - AshfallUI's rotating single piece (the other view in that window) stays undyed: its own rig has no character, and it only redraws when the item changes. New public
    GearDyes.ShowItem(rig, item, cosmetic) for that, proved with a forced redraw. The two changes in AshfallUI are its session's job (handover in Port33\research\handover).
  - 2026-12-22 09:47 DEPLOYED Visible Clothing 1.10.0 + Elisk's Armor Pack 1.6.0 + BiomeGear 0.2.1 to 3.5 (user: "Deploy"): 9 + 43 + 4 files md5-verified, installs identical to the
    builds (DLL ea50ab8c, painter 08ee3c7f, camos 8e8be3b1, biome gear bundle 3041bff7). Backups in 3.5: _backup_VisibleClothing\20261222_094707 (1.9.0),
    _backup_VisibleClothing_ElisksArmorPack\20261222_094708 (1.5.0), _backup_VisibleClothing_BiomeGear\20261222_094709 (0.2.0). The brightness change came after the
    re-review and was checked in the game only. To be tested by the user (t26). Not committed.
- 2026-12-22 (afternoon) User: "Put both in" (Desert and Snow Gear). Built: Visible Clothing 1.11.0 + BiomeGear 0.3.0 (deployed, see the end of this entry), nothing committed.
  - Snow Gear (the user's one-piece model) is cut up by script (packs/BiomeGear/scripts/snow): minimum cuts along the model's creases, the trousers' hidden top is built,
    fingers go on the game's hand bones, gloves get a texture of their own. Its coat opens along the edge of the button strip now, with a 28 mm strip under it.
  - Every coat with loose fronts crumpled in a crouch, the installed Smoke Gear too: skinned to the thigh, a front is squeezed between belt and raised leg. New: a hinge
    bone per side at the belt (`VCP...`, panel_bones, GearSwingRig.Lift) that turns up just as far as the thigh needs; pockets, buttons and clasps ride on the cloth under
    them (`on:<Item>`), strap ends hang from the hinge. Measured on the game's own animations, recorded in the running game (tools/cloth_probe.py, BG_MOTION).
  - Unity pushes a cloth's pinned points off the capsules too, so the coat left its pockets behind: the thigh capsules are out for these coats, and the hidden top of
    the trousers is up to 42 mm slimmer (panels.py `slim`), or raised thighs would come through.
  - The hinge goes to the side with the leg only from 11 degrees on (22: all the way), or a closed coat parts on someone who just stands. The first version of that rule
    looked only at how far the leg is ahead: a leg out to the side came through the hem. The angle in all directions counts now, and nothing jumps when a leg swings
    from back to front (checked 1 degree at a time, 70 degrees back to 110 ahead, 45 to either side).
  - Checked in a scratch copy of 3.4: the hinges in the game are identical to tools/gear_motion.py's (0.00 mm, 0.00 degrees, 760-780 frames per coat), also after a re-equip while
    crouched; all four gears standing, crouched, sprinting; character window; nine hairstyles under the Desert hat; no errors in the log. First person (with FPV Legs) and
    the female body crouched and sprinting were looked at before the last change of the hinge's rule, afterwards only simulated. Not checked: multiplayer, 3.5 itself.
  - Opus 5.6 review: fit for 3.5, no crash, leak or save risk. Fixed after it: (1) in the character window the Desert coat's front sank into the thigh, because the hinges were
    left out of that preview: they run there now, and beyond 40 m too (the swinging pieces still don't); (2) deploy.py lets a pack with hinges in only with VC 1.11.0. Its re-check found that Stitch gets
    isFPV = true for that preview too when the window is opened from first person: the condition is `isUI || !isFPV`. Seen fixed from both views. A worn RE Inventory
    backpack sits on both new coats. The full build (vcpack.sh) and snow/run.sh give the tested files again: DLL ea3733e5, bundle cdc9cad9.
  - 2026-12-22 13:38 DEPLOYED Visible Clothing 1.11.0 + BiomeGear 0.3.0 to 3.5 (user: "Deploy"): 9 + 4 files md5-verified, installs identical to the builds. Backups in 3.5:
    _backup_VisibleClothing\20261222_133816 (1.10.0), _backup_VisibleClothing_BiomeGear\20261222_133817 (0.2.1). To be tested by the user (t27). Not committed.
- 2026-12-22 (afternoon) User, testing in 3.5 (four screenshots): "Burnt Forest Gear- Third person has 2 floating straps in front by the waist, in first person there's 2 floating
  pieces." and "When a gun is lowered with the Heft mod installed, the camera positions odd with the army combat outfits and the plate carriers take up a portion of the screen."
  Built: Visible Clothing 1.11.1 + BiomeGear 0.3.1.
  - Straps: the belt's two loose ends began 9 mm below the belt and 3 cm in front of it (since 0.2.0), and since 0.3.0 they moved off with the coat's hinge as a whole: up to
    85 mm in a crouch, 57 mm at a run. Rebuilt (packs/BiomeGear/scripts/straps.py): out from behind the belt, over the pocket. The DLL keeps the top end on its ring and turns
    the strap to where it lies on the lifted front (GearSwingRig.Place). My pictures before 0.3.0 were taken from too far away to see it.
  - The two pieces in first person (FPV Legs): the plastic tips of the two HARNESS straps (SmokeGearTail1/2), since 0.2.0. The strap reaches above 1.2 m and is left out, its tip is
    a separate part below that and stayed. pack_unity.whole_pieces takes a swinging piece as one now. New check for this kind of fault: packs/BiomeGear/scripts/fp_check.py
    (found exactly these two on both bodies, nothing on the other gears).
  - The belt ends sank into the coat in the first test in the game: "out" of their swing was sideways from the body's middle, so their weight slid them 15 degrees along the
    coat and into it. Now it is square to the strap's own face (from_fitting_blend.swing_bone, pieces on a Panel only).
  - First person: only the sleeves of an outfit show now, and of the bare body under it only the arms (FirstPersonSleeves), as the game does for its Raider and Lumberjack
    outfits. An outfit moves with the arms there, and Heft's "low ready" turns them down with the gun: the chest comes up. Reproduced in 3.5 with the user's own Heft settings
    (weapon view 65 degrees) and an SMG; the bare chest does the same without any outfit. Whole sleeves instead of the old cut round the neck: with that wide view one looked into
    the open sleeve with a bow or an axe, in 1.11.0 too. A spot marked near the neck stays if the cut outfit still joins it to an unmarked part of the sleeve; V3.5's shader
    leaves out marked pixels by itself, so the copy gets no marks. The rule (40% arm weight, 50% for marked spots) was picked from 31 recorded weapon poses drawn offline over
    all outfits, both bodies (scratch: fpbundle.py), against 1.11.0: visible cut edges 7,245 -> 305 pixels (own outfits), 9,380 -> 1,113 and
    4,474 -> 502 (two private add-ons); torso in view 1.25% of the screen on average at worst -> 0.
  - The review (Opus 5.6, three rounds) found: jute left behind without the suit, a bare chest under outfits without a skin mask, a strap one frame late when out of sight, the
    shader's own cut in 3.5, shoulder pieces of a private add-on coming back. All fixed.
  - Tested in a private copy of 3.5 (KFLib, EFTX core guns, TacticalSmartWatch, Heft with the user's settings, FPV Legs, Torch, RE Inventory, AshfallUI, a private armor add-on): SMG lowered with
    eleven outfits and six EFTX guns lowered with the Heavy carrier: no torso, no carrier; axe with eight outfits, bow with seven (Army Combat with the bow only drawn offline): sleeves closed; Smoke Gear standing, crouched, sprinting:
    straps on the coat, their tops 0.00 mm off the belt; first person looking down: no floating pieces; clothes changed in first person seven times: no errors, the full body is back
    after undressing. Left as it is: with outfits that don't trim the skin a sliver of bare shoulder shows at the bottom edge for a moment of an axe swing.
    Not tested: multiplayer, the female body in the running game (drawn offline only).
  - Test trap: `BodyAnimator` keeps the mesh of the item in hand when the first-person arms are built; overwriting that toolbelt slot from a script gives null references every
    frame. Not a mod fault, none in the user's logs.
  - DEPLOYED to 3.5 on 2026-12-22 17:20 (user: "Deploy"): Visible Clothing 1.11.1 (9 files, DLL df09b9fe) + Biome Gear 0.3.1 (4 files, bundle 5f5529dc), installs identical to the
    builds. Backups in 3.5: `_backup_VisibleClothing/20261222_172000` (1.11.0), `_backup_VisibleClothing_BiomeGear/20261222_172001` (0.3.0). To test: task t28. Not committed.

## 2026-12-22 (evening) Camos from real cloth: Camos 1.1.0, Armor Pack 1.6.1

- User: "for the camo paints that resemble real life camos, can you find images online and replace them? Or use Runway to generate them." (with a picture of the Army's digital camo)
- Woodland, Desert, Digital Desert, Digital Woodland from public domain U.S. military swatches (Wikimedia Commons); Tiger Stripe, Desert Pebble,
  Urban, Snow generated with Runway. Multi-Terrain stays our own (MultiCam belongs to a company). `packs/Camos/from_swatch.py`, sources in `packs/Camos/README.md`.
- Names unchanged (saved on dyed items). Opus 5.6 review: OK. Seen on the Military set in the private 3.5 copy, all nine.
- DEPLOYED to 3.5 on 2026-12-22 19:53 (user: "Yes deploy."): Armor Pack 1.6.1, 43 files, identical to the build. Backup of 1.6.0: `_backup_VisibleClothing_ElisksArmorPack/20261222_195348`. To test: t29. Not committed.

## 2026-12-23: Nexus release files: Visible Clothing 1.11.1, Elisk's Armor Pack 1.6.1, Biome Gear 0.3.1

- Zips in `My Mods\Nexus Upload Safe`: `VisibleClothing_v1.11.1.zip`, `ElisksArmorPack_v1.6.1.zip`, `BiomeGear_for_VisibleClothing_v0.3.1.zip` (optional file on the Visible Clothing page, the user's plan). Every file equals
  the installed 3.5 copy, except the Armor Pack's README.txt: it now warns to destroy the gas masks before removing the pack (`readme` in packs/combined.json, tools/combine_packs.py). Texts: `release/`, `packs/release/`; made by `_work/nexus_texts.py`, zips by `_work/nexus_zip.py`.
- DLL compiled against 3.2, 3.4 and 3.5: same bytes.
- combine_packs.py calls the camos stale now (file times only): run `python tools/build_camos.py packs/Camos` before the next combine. Upload = the user's.

## 2026-12-26: Visible Clothing 1.11.2: null reference together with Tactical Smart Watch

- Found while looking into a player's report (a null reference in `SDCSUtils.CreateVizTP` when clicking dye colors). That report could NOT be reproduced and is a different error;
  the user asked the player for details.
- Cause: `SkinCover.Trim` named the body's trimmed copy "MeshMorph-VC-<mesh>" so that `DestroyViz` frees it (supersedes the note further up). The watch (1.0.1 and 1.0.2, option
  `AutoCinchSleevesAndGloves`) copies the drawn mesh and keeps the name, so the game destroyed the watch's copy as well. When the player enters the world the body is rebuilt and the
  watch puts its last fit back on: the first-person body had no mesh for about 40 frames, and a rebuild in that time threw in `MeshMorph.IsInstance`. In third person it never recovered.
- Fix: the copy is called "VC-<mesh>"; the copies are kept in a list and freed when the part is gone (`SkinCover.FreeCopies`, at every rebuild).
- Tested in the private 3.5 copy: a character saved in the RIOT set, first actions right after spawning. 1.11.1: 3 errors with watch 1.0.1 and with 1.0.2. 1.11.2: none with either, none without the
  watch; dyes, view changes, undressing; no copies left over. Opus 5.6 review: no blocking problems, its one suggestion is in.
- Test trap: a test character saved without a head variant has no head and no eyes, and removing mods from a test world scrambles the saved equipment ("EndOfStreamException", stuck at spawning).
- DEPLOYED to 3.5 on 2026-12-26 18:12 (user: "Deploy"): 9 files, DLL 20be9892, identical to the build. Backup of 1.11.1: `_backup_VisibleClothing/20261226_181241`. Not tested by the user yet. Committed with 1.12.0 (2c4d47b).

## 2026-12-29: gas masks work with Brotteil's GP-9 Gas Mask (Visible Clothing 1.12.0, Armor Pack 1.7.0, Gas Masks 0.3.0)

- User: "A user asked if the gas masks in my armor pack can work similar to the Metro Gas mask when it is installed. I've already received permission from that mods author if you
  find more than XML work is needed." It did: that mod's DLL looks for its own item by name. Everything in it goes through `MetroMask.WornMask`, so a postfix there is the core.
- `src/MetroMaskLink.cs` (new), `HelmetMods` (delegates instead of reflection; a mask that is off isn't drawn), `tools/make_mod.py` `metro_xml`, `packs/GasMasks`.
- Traps: `ItemValue.Quality` is a field in 3.2 and a property from 3.3 on (compiled in, it threw on every hit). An installed mod's effects also count for the helmet: DegradationMax
  needs a tag only the mask has. The radial menu marks only the player's stats as changed, which carry no worn items: `bPlayerEquipmentChanged` has to be set for other players.
- Tested in the private 3.5 copy (all three masks): on/off, filter change from the menu and the toolbelt, draining in the Burnt Forest, choking, cracks, shattering, repair offered, both masks at
  once, saved while on, first-person animations next to the GP-9's, one equipment packet per switch (read back: right). Without the GP-9 mod: as before. NOT tested: two real players.
- Same DLL bytes compiled against 3.2, 3.4 and 3.5 (b3d3ad8b). Opus 5.6 review in two rounds, findings fixed and retested.
- UPDATED THE PARKED COPIES on 2026-12-29 13:40 (user: "Update parked copies"): `3.5\Parked Mods\Clothing testing\VisibleClothing` 1.12.0 and `VisibleClothing_ElisksArmorPack` 1.7.0,
  identical to the builds. The replaced files: `3.5\_backup_VisibleClothing\20261229_134053_parked`. Not in `Mods`, not tested by the user (t32). Committed 2026-12-29 (2c4d47b, packs 5a3bde8).

## 2026-12-29: Riot Control Helmet, a visor that goes up for a gas mask (Visible Clothing 1.13.0, Armor Pack 1.8.0, Riot 0.4.0)

- User: "I want to add another helmet to the armor pack. The image shows the helmet I'd like to see. The visor will be up while a gas mask is worn and down while no gas mask is worn. It will be a heavy
  armor helmet." Take A of two concepts. Modeled in Blender by script (`Custom Armor Sets/RiotVisorHelmet`, shape read off a 4K turnaround sheet).
- `HelmetMods`: property class `VisibleClothingUnmasked` (dropped while no mask is on), next to `VisibleClothingMasked`. The visor is in the mesh twice. `MetroMaskLink`: `Face`, `Gp9On`; `MaskSwitch` rebuilds the body for a
  GP-9 too if the drawn helmet has a visor, and the switch is sent to other players.
- Tools: `only_with_mask`, lists of points and points per sex (small pieces lie so close that the male points picked other pieces on the female mesh; the build stops on that), `follow_face` `{"soft", "fade"}`
  for hard helmets (the hat rule bent the shell by 18 mm on native03 while the visor stayed), `deploy.py` asks for 1.13.0.
- Traps: closing holes adds faces whose UVs run across the sheet (give them one UV point); a margin drawn by edge distance leaks past sharp triangle tips.
- Tested in the private 3.5 copy: all three masks and the GP-9 on and off, as a cosmetic, both sexes, 12 faces, dyes, save and reload, first person and back, the preview, without the GP-9 mod, the Ghillie hood and
  the old Riot Helmet. NOT tested: two real players. Same DLL bytes for 3.4 and 3.5 (353c90ff).
- Opus 5.6 review: nothing blocking, one real bug: models built without a character (the game's `setupEquipment` for a list of models: profile preview, other mods' item views and portraits) showed both visors.
  Fixed in `HelmetMods.SlotLoaded` (such a helmet counts as worn without a mask) and retested (11496 of 13356 triangles, no raised visor). Its two notes on the build tools are in as well.
- UPDATED THE PARKED COPIES on 2026-12-29 14:37 (user: "Update parked copies"): `3.5\Parked Mods\Clothing testing`, both identical to the builds. The 12 replaced files: `3.5\_backup_VisibleClothing\20261229_143739_parked`.
  Not in `Mods`, not tested by the user (t33).

## 2026-12-30: Nexus release files: Visible Clothing 1.13.0, Elisk's Armor Pack 1.8.0

- User: "Can you prepare the nexus release for Visible Clothing and the armor pack?" Zips in `My Mods\Nexus Upload Safe`: `VisibleClothing_v1.13.0.zip` (9 files), `ElisksArmorPack_v1.8.0.zip` (44 files); every file equals
  the parked 3.5 copy. Texts: `release/`, `packs/release/` (changes since 1.11.1 / 1.6.1); made by `_work/nexus_texts_1.13.0.py`, zips by `_work/nexus_zip_1.13.0.py`. Biome Gear 0.3.1 unchanged. Upload = the user's.
