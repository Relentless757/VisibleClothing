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
