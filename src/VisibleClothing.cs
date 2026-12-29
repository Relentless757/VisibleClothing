using System;
using System.Collections.Generic;
using System.Linq;
using System.Reflection;
using HarmonyLib;
using UnityEngine;

namespace VisibleClothing
{
    public class VisibleClothingModApi : IModApi
    {
        public void InitMod(Mod _modInstance)
        {
            try
            {
                new Harmony("elisk.visibleclothing").PatchAll(Assembly.GetExecutingAssembly());
                Log.Out("[VisibleClothing] patched SDCSUtils.setupEquipment / Stitch");
                GearDyes.Init(_modInstance);
                MetroMaskLink.Init();
            }
            catch (Exception e)
            {
                Log.Error("[VisibleClothing] patching failed, clothing will draw on top of armor: " + e);
            }
        }
    }

    /// <summary>
    /// Cosmetics for armor from clothing packs. The cosmetics window lists every armor item with IsCosmetic, but
    /// unlocking one (vanilla unlocks a piece when you scrap it) and wearing it as a cosmetic both look the item up in
    /// Equipment.CosmeticMappingStringID, a table of ids the game builds from its own code before items load. A pack
    /// item without an id there shows locked forever, so packs used to set IsCosmetic=false.
    /// Armor that sets IsCosmetic=true and the property VisibleClothingCosmetic=true now gets an id when its item class
    /// initializes: a hash of the item name in 0x40000000-0x7FFFFFFF, far above vanilla's ids (under 1000). It doesn't
    /// depend on load order or on which other mods are installed, so saves (unlocked cosmetics and the worn cosmetic
    /// are saved as ids) and multiplayer packets agree on every machine that has the pack.
    /// </summary>
    [HarmonyPatch(typeof(ItemClassArmor), nameof(ItemClassArmor.Init))]
    public static class CosmeticIdPatch
    {
        public const string Property = "VisibleClothingCosmetic";
        const uint IdBase = 0x40000000u, IdMask = 0x3FFFFFFFu;

        static void Postfix(ItemClassArmor __instance)
        {
            if (!__instance.IsCosmetic)
                return;
            bool optIn = false;
            __instance.Properties.ParseBool(Property, ref optIn);
            if (!optIn)
                return;
            string name = __instance.GetItemName();
            if (Equipment.CosmeticMappingStringID.ContainsKey(name))
                return;   // vanilla already maps it, or items.xml was reloaded without a fresh mapping table
            int id = StableId(name);
            if (Equipment.CosmeticMappingIDString.TryGetValue(id, out string other))
            {
                Log.Error($"[VisibleClothing] cosmetic id {id} for {name} is already {other}'s; {name} has no cosmetic");
                return;
            }
            Equipment.AddCosmeticMapping(id, name);
        }

        /// <summary>FNV-1a of the name's UTF-16 code units, folded into the mod's id range.</summary>
        public static int StableId(string name)
        {
            uint h = 2166136261u;
            foreach (char c in name)
            {
                h ^= c;
                h *= 16777619u;
            }
            return (int)(IdBase | (h & IdMask));
        }
    }

    /// <summary>
    /// The clothing items carry SDCS data (Config/items.xml), so vanilla's setupEquipment would draw them
    /// in addition to armor. While it runs, each clothing slot whose matching armor slot is actually drawn reads
    /// as empty (GetSlotItemPatch); an empty armor slot, or one set to Hidden in the cosmetic menu, lets clothing show.
    /// setupEquipment reads every slot through Equipment.GetSlotItem in V3.2 (an ItemValue array) and V3.3+ (an
    /// ItemStackGrid), so nothing in the equipment itself is changed.
    /// </summary>
    [HarmonyPatch]
    public static class SetupEquipmentPatch
    {
        // armor slot k (Head, Chest, Hands, Feet) pairs with clothing slot k + ClothingOffset
        public const int ClothingOffset = (int)EquipmentSlots.ClothingHead;
        const int Pairs = 4;

        /// <summary>True while setupEquipment builds a character whose Visible Clothing outfit is drawn.</summary>
        public static bool OutfitDrawn;

        /// <summary>Clothing slots that read as empty while setupEquipment runs (bit = slot index).</summary>
        public static int Suppressed;
        public static Equipment SuppressedEq;

        static MethodBase Target() => AccessTools.Method(typeof(SDCSUtils), "setupEquipment", new[]
        {
            typeof(GameObject), typeof(SDCSUtils.TransformCatalog), typeof(string[]), typeof(EntityAlive),
            typeof(bool), typeof(bool), typeof(bool)
        });

        // skip the patch (clothing then draws on top of armor) instead of failing every character build
        static bool Prepare()
        {
            if (Target() != null)
                return true;
            Log.Error("[VisibleClothing] SDCSUtils.setupEquipment(entity overload) not found - game version changed?");
            return false;
        }

        static MethodBase TargetMethod() => Target();

        static bool HasModel(Equipment eq, int slot) => eq.GetSlotItem(slot)?.ItemClass?.SDCSData != null;

        /// <summary>The item setupEquipment draws in armor slot k: the armor, the cosmetic worn over it, or null.</summary>
        public static ItemClass DrawnArmor(Equipment eq, int k, bool ignoreDlc, bool useTempCosmetics) =>
            DrawnArmor(eq, k, ignoreDlc, useTempCosmetics, out _);

        /// <param name="asCosmetic">The model comes from the cosmetic slot (it can be the worn item's own).</param>
        public static ItemClass DrawnArmor(Equipment eq, int k, bool ignoreDlc, bool useTempCosmetics, out bool asCosmetic)
        {
            // mirrors the slot test in SDCSUtils.setupEquipment
            asCosmetic = false;
            ItemClass cosmetic = eq.GetCosmeticSlot(k, useTempCosmetics);
            if (cosmetic == ItemClass.MissingItem)
                return null; // "Hidden"
            bool armor = HasModel(eq, k);
            bool cos = asCosmetic = cosmetic != null && (useTempCosmetics || (armor && (ignoreDlc || eq.HasCosmeticUnlocked(cosmetic).isUnlocked)));
            return cos ? cosmetic : armor ? eq.GetSlotItem(k).ItemClass : null;
        }

        static bool ArmorDrawn(Equipment eq, int k, bool ignoreDlc, bool useTempCosmetics) =>
            DrawnArmor(eq, k, ignoreDlc, useTempCosmetics) != null;

        static void Prefix(EntityAlive entity, bool _ignoreDlcEntitlements, bool useTempCosmetics)
        {
            Suppressed = 0;
            SuppressedEq = null;
            SkinCover.Drawn.Clear();
            HelmetMods.Clear();
            BiomeGear.Current = null;
            try
            {
                Equipment eq = entity?.equipment;
                if (eq == null || eq.GetSlotCount() < ClothingOffset + Pairs)
                    return;
                int gear = BiomeGear.Suppress(eq, useTempCosmetics);
                if (BiomeGear.Current != null)
                {
                    // biome gear shown: it covers the whole character, armor and clothing aren't drawn
                    OutfitDrawn = false;
                    SuppressedEq = eq;
                    Suppressed = gear;
                    return;
                }
                int chest = (int)EquipmentSlots.Chest;
                OutfitDrawn = HasModel(eq, ClothingOffset + chest) && !ArmorDrawn(eq, chest, _ignoreDlcEntitlements, useTempCosmetics);
                int mask = gear;
                for (int k = 0; k < Pairs; k++)
                    if (HasModel(eq, ClothingOffset + k) && ArmorDrawn(eq, k, _ignoreDlcEntitlements, useTempCosmetics))
                        mask |= 1 << (ClothingOffset + k);
                SuppressedEq = eq;
                Suppressed = mask;
                HelmetMods.Find(entity, eq, DrawnArmor(eq, (int)EquipmentSlots.Head, _ignoreDlcEntitlements, useTempCosmetics));
            }
            catch (Exception e)
            {
                Log.Warning("[VisibleClothing] slot check failed: " + e.Message);
            }
        }

        static void Postfix(GameObject _rig, SDCSUtils.TransformCatalog _boneCatalog, string[] ignoredParts, EntityAlive entity,
            bool isUI, bool _ignoreDlcEntitlements, bool useTempCosmetics)
        {
            try
            {
                HelmetMods.Draw(_rig, _boneCatalog, ignoredParts, entity, isUI, _ignoreDlcEntitlements);
            }
            catch (Exception e)
            {
                Log.Warning("[VisibleClothing] drawing the helmet mod failed: " + (e.InnerException ?? e).Message);
            }
            try
            {
                MetroMaskLink.Watch(_rig, entity, isUI);
            }
            catch (Exception e)
            {
                Log.Warning("[VisibleClothing] watching the gas mask's switch failed: " + e.Message);
            }
            try
            {
                BiomeGear.Draw(_rig, _boneCatalog, ignoredParts, entity, isUI, _ignoreDlcEntitlements);
            }
            catch (Exception e)
            {
                Log.Warning("[VisibleClothing] drawing biome gear failed: " + (e.InnerException ?? e).Message);
            }
            try
            {
                if (BiomeGear.Current == null)
                    GearDyes.Apply(_rig, entity, _ignoreDlcEntitlements, useTempCosmetics);
            }
            catch (Exception e)
            {
                Log.Warning("[VisibleClothing] dyes failed: " + (e.InnerException ?? e).Message);
            }
            try
            {
                ApplyHairMask(entity);
            }
            catch (Exception e)
            {
                Log.Warning("[VisibleClothing] hair mask failed: " + e.Message);
            }
            try
            {
                // setupEquipment returns early without an SDCS model: tmpArchetype is then a previous character's
                if (entity?.emodel is EModelSDCS)
                    SkinCover.Apply(_rig);
            }
            catch (Exception e)
            {
                Log.Warning("[VisibleClothing] hiding skin under clothing failed: " + e.Message);
            }
        }

        static void ApplyHairMask(EntityAlive entity)
        {
            // vanilla only takes hair masks from Head armor; a visible clothing hat needs them too
            if (!(entity?.emodel is EModelSDCS emodel) || entity.equipment == null)
                return;
            int c = ClothingOffset + (int)EquipmentSlots.Head;
            if (entity.equipment.GetSlotCount() <= c || (Suppressed & (1 << c)) != 0)
                return;  // no hat slot, or the hat is under a drawn helmet
            SDCSUtils.SlotData sd = entity.equipment.GetSlotItem(c)?.ItemClass?.SDCSData;
            if (sd == null)
                return;
            if (sd.HairMaskType > emodel.HairMaskType)
                emodel.HairMaskType = sd.HairMaskType;
            if (sd.FacialHairMaskType > emodel.FacialHairMaskType)
                emodel.FacialHairMaskType = sd.FacialHairMaskType;
        }

        static Exception Finalizer(Exception __exception)
        {
            OutfitDrawn = false;
            Suppressed = 0;
            SuppressedEq = null;
            HelmetMods.Clear();
            BiomeGear.Current = null;
            return __exception;
        }
    }

    /// <summary>
    /// Skin under a full outfit. Vanilla outfits remove the whole base body (Excludes="body"); pack garments keep it
    /// (it shows at the wrists, ankles and open collars), so a bent elbow or knee could push skin through the cloth.
    /// An item with the property class VisibleClothingSkin lists, per sex and base part, the vertices its garment fully
    /// encloses ("male_body" = "3314:" + base64 bitmask, made by tools/skin_cover.py). After setupEquipment, the base
    /// parts of the rig get a copy of their mesh without the triangles whose three vertices are all hidden by the
    /// drawn items together. The game's shared mesh is never changed. The copy must not be named with MeshMorph's prefix,
    /// though the game would then free it for us: a mod that copies the drawn mesh keeps the name, and the game destroys
    /// that copy too. TacticalSmartWatch puts its last sleeve fit back on after a rebuild; the body was then left without a
    /// mesh, and the next rebuild threw a null reference. So the copies are kept in a list and freed here.
    /// </summary>
    public static class SkinCover
    {
        public const string PropertyClass = "VisibleClothingSkin";
        static readonly string[] Parts = { "body", "hands", "feet" };

        public sealed class Mask
        {
            public int N;
            public byte[] Bits;
        }

        /// <summary>"&lt;vertex count&gt;:&lt;base64 bitmask&gt;" -> mask, or null (logged) if it isn't one.</summary>
        public static Mask Parse(string v, string item, string cls, string key)
        {
            int colon = v != null ? v.IndexOf(':') : -1;
            if (colon <= 0 || !int.TryParse(v.Substring(0, colon), out int n) || n <= 0)
            {
                Log.Warning($"[VisibleClothing] {item}: {cls} {key} is not \"<count>:<base64>\"");
                return null;
            }
            byte[] bits;
            try
            {
                bits = System.Convert.FromBase64String(v.Substring(colon + 1));
            }
            catch (FormatException)
            {
                Log.Warning($"[VisibleClothing] {item}: {cls} {key} has a bad bitmask");
                return null;
            }
            if (bits.Length < (n + 7) / 8)
            {
                Log.Warning($"[VisibleClothing] {item}: {cls} {key} is shorter than {n} vertices");
                return null;
            }
            return new Mask { N = n, Bits = bits };
        }

        static ItemClass[] indexedList;
        static readonly Dictionary<SDCSUtils.SlotData, Dictionary<string, Mask>> masks =
            new Dictionary<SDCSUtils.SlotData, Dictionary<string, Mask>>();
        static readonly HashSet<string> warned = new HashSet<string>();

        /// <summary>Items whose model setupEquipmentSlot really found this build (cleared in setupEquipment's
        /// prefix): a missing or broken bundle must not hide the skin under a garment that isn't there.</summary>
        public static readonly HashSet<SDCSUtils.SlotData> Drawn = new HashSet<SDCSUtils.SlotData>();

        /// <summary>SlotData -> masks of every item with VisibleClothingSkin; rebuilt when the item list is replaced.</summary>
        static void Index()
        {
            ItemClass[] list = ItemClass.list;
            if (list == indexedList)
                return;
            indexedList = list;
            masks.Clear();
            if (list == null)
                return;
            foreach (ItemClass ic in list)
            {
                if (ic?.SDCSData == null || ic.Properties == null
                    || !ic.Properties.Classes.TryGetValue(PropertyClass, out DynamicProperties dp) || dp == null)
                    continue;
                var byKey = new Dictionary<string, Mask>(StringComparer.OrdinalIgnoreCase);
                foreach (KeyValuePair<string, string> kv in dp.Values)
                {
                    Mask m = Parse(kv.Value, ic.GetItemName(), PropertyClass, kv.Key);
                    if (m != null)
                        byKey[kv.Key] = m;
                }
                if (byKey.Count > 0)
                    masks[ic.SDCSData] = byKey;
            }
        }

        public static void Apply(GameObject rig)
        {
            FreeCopies();
            Archetype arch = SDCSUtils.tmpArchetype;
            if (rig == null || arch?.Equipment == null || arch.Equipment.Count == 0)
                return;
            Index();
            if (masks.Count == 0)
                return;
            string sex = arch.IsMale ? "male" : "female";
            Dictionary<string, Mask> union = null;
            HashSet<string> removed = null;   // base parts a drawn item turns off (vanilla destroys them at frame end)
            foreach (SDCSUtils.SlotData sd in arch.Equipment)
            {
                if (sd == null || !Drawn.Contains(sd))
                    continue;   // not drawn: vanilla also leaves its Excludes alone
                if (!string.IsNullOrEmpty(sd.BaseToTurnOff))
                    foreach (string p in sd.BaseToTurnOff.Split(','))
                        (removed ?? (removed = new HashSet<string>(StringComparer.OrdinalIgnoreCase))).Add(p.Trim());
                if (!masks.TryGetValue(sd, out Dictionary<string, Mask> m))
                    continue;
                foreach (string part in Parts)
                {
                    if (!m.TryGetValue(sex + "_" + part, out Mask mk))
                        continue;
                    if (union == null)
                        union = new Dictionary<string, Mask>();
                    if (!union.TryGetValue(part, out Mask u))
                        union[part] = new Mask { N = mk.N, Bits = (byte[])mk.Bits.Clone() };
                    else if (u.N == mk.N)
                        for (int i = 0; i < u.Bits.Length && i < mk.Bits.Length; i++)
                            u.Bits[i] |= mk.Bits[i];
                }
            }
            if (union == null)
                return;
            Transform root = rig.transform;
            foreach (KeyValuePair<string, Mask> kv in union)
            {
                if (removed != null && removed.Contains(kv.Key))
                    continue;
                for (int c = 0; c < root.childCount; c++)
                {
                    Transform child = root.GetChild(c);
                    if (child.name != kv.Key)
                        continue;
                    foreach (SkinnedMeshRenderer smr in child.GetComponentsInChildren<SkinnedMeshRenderer>(true))
                        Trim(smr, kv.Value, sex + " " + kv.Key);
                }
            }
        }

        /// <summary>The copies made here, with the renderer each was made for.</summary>
        static readonly List<KeyValuePair<SkinnedMeshRenderer, Mesh>> copies = new List<KeyValuePair<SkinnedMeshRenderer, Mesh>>();

        /// <summary>Is this mesh the copy made here for this renderer?</summary>
        public static bool Owns(SkinnedMeshRenderer smr, Mesh mesh)
        {
            foreach (KeyValuePair<SkinnedMeshRenderer, Mesh> c in copies)
                if (c.Value == mesh && c.Key == smr)
                    return true;
            return false;
        }

        /// <summary>Frees the copies whose character part is gone. Not while the part is there, even if it shows another
        /// mesh: a mod may have put its own on it and put ours back later.</summary>
        static void FreeCopies()
        {
            for (int i = copies.Count - 1; i >= 0; i--)
            {
                if (copies[i].Key != null)
                    continue;
                if (copies[i].Value != null)
                    UnityEngine.Object.Destroy(copies[i].Value);
                copies.RemoveAt(i);
            }
        }

        /// <summary>Gives the renderer a copy of its mesh without the triangles whose vertices are all in the mask.</summary>
        public static void Trim(SkinnedMeshRenderer smr, Mask mask, string what)
        {
            Mesh src = smr.sharedMesh;
            if (src == null)
                return;
            if (src.vertexCount != mask.N || !src.isReadable)
            {
                // another mod replaced the base body, or the game's body mesh changed: leave it alone
                if (warned.Add(what + src.vertexCount))
                    Log.Warning($"[VisibleClothing] {what} mesh has {src.vertexCount} vertices (readable: {src.isReadable}), "
                                + $"its mask is for {mask.N}; the covered part stays");
                return;
            }
            byte[] b = mask.Bits;
            bool own = MeshMorph.IsInstance(src) || Owns(smr, src);   // already a per-character copy (a morph, or an earlier trim)
            Mesh dst = null;
            for (int s = 0; s < src.subMeshCount; s++)
            {
                int[] tris = src.GetTriangles(s);
                int k = 0;
                for (int t = 0; t + 2 < tris.Length; t += 3)
                {
                    int a = tris[t], bb = tris[t + 1], cc = tris[t + 2];
                    bool hid = (b[a >> 3] & (1 << (a & 7))) != 0 && (b[bb >> 3] & (1 << (bb & 7))) != 0
                               && (b[cc >> 3] & (1 << (cc & 7))) != 0;
                    if (hid)
                        continue;
                    tris[k++] = a;
                    tris[k++] = bb;
                    tris[k++] = cc;
                }
                if (k == tris.Length)
                    continue;
                if (dst == null)
                {
                    dst = own ? src : UnityEngine.Object.Instantiate(src);
                    if (!own)
                        dst.name = "VC-" + src.name;
                }
                Array.Resize(ref tris, k);
                dst.SetTriangles(tris, s, false);
            }
            if (dst != null && dst != src)
            {
                smr.sharedMesh = dst;
                copies.Add(new KeyValuePair<SkinnedMeshRenderer, Mesh>(smr, dst));
            }
        }
    }

    /// <summary>Records which items setupEquipmentSlot found a model for (see SkinCover.Drawn).</summary>
    [HarmonyPatch]
    public static class SetupEquipmentSlotPatch
    {
        static MethodBase Target() => AccessTools.Method(typeof(SDCSUtils), "setupEquipmentSlot");

        // a game version without it: skin hiding then finds nothing drawn and leaves the skin alone
        static bool Prepare()
        {
            if (Target() != null)
                return true;
            Log.Error("[VisibleClothing] SDCSUtils.setupEquipmentSlot not found - game version changed? Skin under clothing stays.");
            return false;
        }

        static MethodBase TargetMethod() => Target();

        static void Postfix(SDCSUtils.SlotData wornItem, Transform __result)
        {
            if (__result != null && wornItem != null)
            {
                SkinCover.Drawn.Add(wornItem);
                HelmetMods.SlotLoaded(wornItem, __result);
            }
        }
    }

    /// <summary>While setupEquipment runs: a clothing slot under drawn armor reads as empty.</summary>
    [HarmonyPatch(typeof(Equipment), nameof(Equipment.GetSlotItem))]
    public static class GetSlotItemPatch
    {
        static void Postfix(Equipment __instance, int index, ref ItemValue __result)
        {
            if (SetupEquipmentPatch.Suppressed != 0 && (uint)index < 32u
                && (SetupEquipmentPatch.Suppressed & (1 << index)) != 0 && __instance == SetupEquipmentPatch.SuppressedEq)
                __result = ItemValue.None;
        }
    }

    /// <summary>
    /// The bundle's materials are Unity Standard (a fallback that renders anywhere). Before a Visible Clothing part is
    /// stitched, give its materials the game's own character shader by copying a vanilla gear material and plugging
    /// our textures in, so the clothing gets the game's lighting, every graphics API, and vanilla's first-person
    /// clipping (Stitch strips the collar polygons for any material with _ClipFPV).
    /// Our materials are named "VC_*"; the RMOE map (roughness, metallic, occlusion, emission) rides in _DetailMask.
    /// Jute strand cards ("VCJute_*", Standard Cutout in the bundle) get the same shader in its alpha-cut mode, drawn
    /// from both sides (Cull Off), the way vanilla draws the Assassin cape. Left on Standard they went pitch black where
    /// no direct light reached them in game. Game/Character never reads the face side, so a card's back lights with
    /// the same (garment) normals as its front.
    /// </summary>
    public static class GameShader
    {
        const string TemplatePrefab = "@:Entities/Player/Male/Gear/Nomad/gearMaleNomadPrefab.prefab";
        static Material character, cloth;
        static bool resolved;
        static readonly Dictionary<Material, Material> converted = new Dictionary<Material, Material>();

        static void Resolve()
        {
            if (resolved)
                return;
            resolved = true;
            var go = DataLoader.LoadAsset<GameObject>(TemplatePrefab);
            if (go != null)
                foreach (var r in go.GetComponentsInChildren<Renderer>(true))
                    foreach (var m in r.sharedMaterials)
                    {
                        if (m == null || m.shader == null)
                            continue;
                        if (m.shader.name == "Game/Character" && m.HasProperty("_RMOE") && (character == null || m.name.Contains("Body")))
                            character = m;
                        else if (m.shader.name == "Game/CharacterCloth" && m.HasProperty("_RMOE") && cloth == null)
                            cloth = m;
                    }
            if (character == null)
                Log.Warning("[VisibleClothing] game character shader not found (" + TemplatePrefab + "); clothing keeps the Standard shader");
            else
                Log.Out("[VisibleClothing] using game shader " + character.shader.name + (cloth != null ? " / " + cloth.shader.name : ""));
        }

        public static void Convert(GameObject part)
        {
            if (part == null)
                return;
            foreach (var r in part.GetComponentsInChildren<Renderer>(true))
            {
                Material[] mats = r.sharedMaterials;
                bool changed = false;
                for (int i = 0; i < mats.Length; i++)
                {
                    Material m = mats[i];
                    bool jute = m != null && m.name.StartsWith("VCJute_");
                    bool sheet = r.GetComponent<Cloth>() != null;
                    if (m == null || !(jute || m.name.StartsWith("VC_")))
                        continue;
                    if (!converted.TryGetValue(m, out Material g))
                    {
                        Resolve();
                        Material tmpl = !jute && sheet && cloth != null ? cloth : character;
                        if (tmpl == null)
                            return;
                        g = new Material(tmpl) { name = m.name };
                        g.SetTexture("_Albedo", m.GetTexture("_MainTex"));
                        g.SetTexture("_Normal", m.GetTexture("_BumpMap"));   // none on jute: the shader's flat "bump"
                        g.SetTexture("_RMOE", m.GetTexture("_DetailMask"));
                        if (g.HasProperty("_Cull"))
                            g.SetFloat("_Cull", jute || sheet ? 0f : 2f);   // garments are built double-sided where
                        // needed; cloth is a single sheet. Up to 3.4 the template's cloth shader (Game/CharacterCloth)
                        // draws both sides by itself; 3.5's Nomad cloth uses Game/Character with culling off, as here
                        if (g.HasProperty("_EmissiveColor"))
                            g.SetColor("_EmissiveColor", Color.black);
                        if (jute)
                        {
                            if (g.HasProperty("_AlphaCut"))
                                g.SetFloat("_AlphaCut", 1f);
                            g.EnableKeyword("_ALPHACUT_ON");
                            if (g.HasProperty("_AlphaCutoff"))
                                g.SetFloat("_AlphaCutoff", m.HasProperty("_Cutoff") ? m.GetFloat("_Cutoff") : 0.5f);
                            if (g.HasProperty("_SoftAlphaCutoff"))
                                g.SetFloat("_SoftAlphaCutoff", 0f);
                            g.DisableKeyword("_SOFTALPHACUTOFF_ON");
                            if (g.HasProperty("_ShowVertexColor"))
                                g.SetFloat("_ShowVertexColor", 0f);
                            g.DisableKeyword("_SHOWVERTEXCOLOR_ON");
                        }
                        converted[m] = g;
                        converted[g] = g;
                        GearDyes.Register(g, m);
                    }
                    if (g != m)
                    {
                        mats[i] = g;
                        changed = true;
                    }
                }
                if (changed)
                    r.sharedMaterials = mats;
            }
            GearDyes.RememberMeshes(part);
        }
    }

    /// <summary>
    /// Keeps a Visible Clothing cloth piece drawn while the game has cloth turned off. Vanilla switches cloth by
    /// deactivating each Cloth's whole GameObject: EModelBase.ClothSimInit turns every one off after a model is
    /// built, and World turns them back on for players only (not in a vehicle, not for other players beyond 25 m or
    /// 55 m while aiming, never for NPCs). Its own cloth bits are extras, but ours can be the garment itself (a
    /// helmet's nape guard exists only as its cloth child), so for a renderer with our "VC_" materials keep the
    /// GameObject active and switch the simulation instead: a disabled Cloth draws its plain skinned pose, as on
    /// vanilla's first-person rig. That rig's cloths (and the UI preview rig's) are left to vanilla.
    /// </summary>
    public static class ClothKeepDrawn
    {
        static bool Ours(Cloth c)
        {
            for (Transform t = c.transform; t != null; t = t.parent)
                if (t.name == "baseRigFP" || t.name == "baseRigUI")
                    return false;
            var r = c.GetComponent<SkinnedMeshRenderer>();
            return r != null && r.sharedMaterials.Any(m => m != null && m.name.StartsWith("VC_"));
        }

        public static void Apply(EModelBase model)
        {
            Cloth[] cloths = model.clothSim;
            if (cloths == null)
                return;
            foreach (Cloth c in cloths)
            {
                if (c == null || !Ours(c))
                    continue;
                if (!c.gameObject.activeSelf)
                    c.gameObject.SetActive(true);
                c.enabled = model.isClothSimOn;
            }
        }
    }

    [HarmonyPatch]
    public static class ClothSimInitPatch
    {
        static MethodBase Target() => AccessTools.Method(typeof(EModelBase), "ClothSimInit");

        static bool Prepare()
        {
            if (Target() != null)
                return true;
            Log.Error("[VisibleClothing] EModelBase.ClothSimInit not found - game version changed? Clothing cloth hides while the game has cloth off.");
            return false;
        }

        static MethodBase TargetMethod() => Target();

        static void Postfix(EModelBase __instance)
        {
            try
            {
                ClothKeepDrawn.Apply(__instance);
            }
            catch (Exception e)
            {
                Log.Warning("[VisibleClothing] cloth setup failed: " + e.Message);
            }
        }
    }

    [HarmonyPatch]
    public static class ClothSimOnPatch
    {
        static MethodBase Target() => AccessTools.Method(typeof(EModelBase), "ClothSimOn", new[] { typeof(bool), typeof(bool) });

        static bool Prepare()
        {
            if (Target() != null)
                return true;
            Log.Error("[VisibleClothing] EModelBase.ClothSimOn(bool, bool) not found - game version changed? Clothing cloth hides while the game has cloth off.");
            return false;
        }

        static MethodBase TargetMethod() => Target();

        static void Prefix(EModelBase __instance, out bool __state) => __state = __instance.isClothSimOn;

        // World calls this every update for every player: act only when vanilla really switched something
        static void Postfix(EModelBase __instance, bool __state, bool _force)
        {
            if (__state == __instance.isClothSimOn && !_force)
                return;
            try
            {
                ClothKeepDrawn.Apply(__instance);
            }
            catch (Exception e)
            {
                Log.Warning("[VisibleClothing] cloth switch failed: " + e.Message);
            }
        }
    }

    [HarmonyPatch(typeof(SDCSUtils), nameof(SDCSUtils.Stitch))]
    public static class StitchPatch
    {
        static void Prefix(GameObject sourceObj)
        {
            try
            {
                GameShader.Convert(sourceObj);
            }
            catch (Exception e)
            {
                Log.Warning("[VisibleClothing] shader swap failed: " + e.Message);
            }
        }

        /// <summary>
        /// Fallback when the shader swap did not happen: vanilla only strips first-person collar polygons for
        /// materials with _ClipFPV, so do it for our Standard-shader outfit (same vertex-color marking, r = 1).
        /// </summary>
        /// <summary>
        /// Hats carry one blend shape per head variant (see tools/pack_unity.py head_shapes): fitted around the
        /// largest head, the shape of the character's own head pulls the hat in to sit as snug on it.
        /// </summary>
        const string ReferenceHead = "white04";

        static void FitToHead(GameObject part)
        {
            Archetype arch = SDCSUtils.tmpArchetype;
            if (arch == null || part == null)
                return;
            string key = (arch.Race + arch.Variant.ToString("00")).ToLowerInvariant();
            foreach (var smr in part.GetComponentsInChildren<SkinnedMeshRenderer>(true))
            {
                Mesh m = smr.sharedMesh;
                // any hat built for Visible Clothing (this mod or a clothing pack) carries one shape per head,
                // named race + variant ("white04"); the reference head's shape is always there
                if (m == null || m.blendShapeCount == 0 || m.GetBlendShapeIndex(ReferenceHead) < 0)
                    continue;
                int idx = m.GetBlendShapeIndex(key);
                for (int i = 0; i < m.blendShapeCount; i++)
                    smr.SetBlendShapeWeight(i, i == idx ? 100f : 0f);
            }
        }

        static void Postfix(GameObject sourceObj, GameObject parentObj, SDCSUtils.TransformCatalog boneCatalog, GameObject __result, EModelSDCS emodel,
            bool isFPV, bool isUI, bool isGear)
        {
            try
            {
                GearDyes.Mark(sourceObj, __result);
            }
            catch (Exception e)
            {
                Log.Warning("[VisibleClothing] marking a part for dyes failed: " + e.Message);
            }
            try
            {
                HelmetMods.Stitched(sourceObj, __result);   // before the head fit: it may swap in a trimmed mesh. isGear or not: only a helmet it was told about
            }
            catch (Exception e)
            {
                Log.Warning("[VisibleClothing] trimming a helmet under its mod failed: " + e.Message);
            }
            try
            {
                if (isGear)
                    FitToHead(__result);
            }
            catch (Exception e)
            {
                Log.Warning("[VisibleClothing] head fit failed: " + e.Message);
            }
            try
            {
                if (isGear && (isUI || !isFPV))  // the inventory's character preview counts as first person if the player is in first person
                {
                    if (!isUI)                   // nothing swings in that preview, but a coat lies on the legs there too
                        JuteSprings.Attach(__result);
                    GearSwings.Attach(__result, isUI);
                }
            }
            catch (Exception e)
            {
                Log.Warning("[VisibleClothing] jute springs failed: " + e.Message);
            }
            try
            {
                if (isGear)
                    BiomeGear.FilterColliders(__result);
            }
            catch (Exception e)
            {
                Log.Warning("[VisibleClothing] cloth colliders failed: " + e.Message);
            }
            try
            {
                if (isGear && !isFPV && !isUI && BiomeGear.Current != null)
                    GearFirstPerson.Attach(__result, emodel?.entity as EntityPlayerLocal);
            }
            catch (Exception e)
            {
                Log.Warning("[VisibleClothing] first-person view of the third-person gear failed: " + e.Message);
            }
            try
            {
                if (isGear && !isFPV && !isUI && BiomeGear.Current != null)
                    GearHidesAttached.Attach(__result, emodel?.entity);
            }
            catch (Exception e)
            {
                Log.Warning("[VisibleClothing] hiding a worn backpack under biome gear failed: " + e.Message);
            }
            try
            {
                if (!isFPV || isUI || !isGear || __result == null || __result.name != "bodyVC")
                    return;
                foreach (var smr in __result.GetComponentsInChildren<SkinnedMeshRenderer>(true))
                    if (!smr.sharedMaterials.Any(m => m != null && m.HasProperty("_ClipFPV")))
                        SDCSUtils.RemoveFPViewObstructingGearPolygons(smr);
                FirstPersonSleeves.Cut(__result, sourceObj, parentObj.transform, boneCatalog);
            }
            catch (Exception e)
            {
                Log.Warning("[VisibleClothing] first-person clip failed: " + e.Message);
            }
        }
    }

    /// <summary>
    /// In first person an outfit shows its sleeves only, as the game's own bulky outfits do (Raider and Lumberjack have their whole torso marked for
    /// removal). The outfit moves with the arms there, so a mod that lowers or turns the gun in first person turns a plate carrier up into the view.
    /// The sleeves stay whole, up to the shoulder: the marks round the neck, which the game goes by, cut into them, and with a wide weapon view one looked
    /// into the open end (bow, axe). The bare body under the outfit goes the same way, or a bare chest would show where the fabric was. For everything
    /// in a "bodyVC", the part all outfits made for this mod have. The body that a mod like FPV Legs shows in first person is another model: untouched.
    /// </summary>
    static class FirstPersonSleeves
    {
        // A corner belongs to a sleeve from this share of arm weight on (less lets the chest in, more leaves the shoulder open), one marked near the neck from
        // the second on. Picked by drawing all outfits and two add-on packs over 31 recorded weapon poses with a weapon view of 65 degrees.
        const float Least = 0.4f, LeastMarked = 0.5f;
        static readonly Dictionary<Mesh, int[][]> sleeves = new Dictionary<Mesh, int[][]>();    // an outfit's mesh -> the triangles that stay, per submesh
        static readonly Dictionary<Mesh, Mesh> bareArms = new Dictionary<Mesh, Mesh>();         // the game's bare body -> a copy with nothing but the arms

        public static void Cut(GameObject part, GameObject source, Transform rig, SDCSUtils.TransformCatalog bones)
        {
            if (!bones.ContainsKey("LeftArm") || !bones.ContainsKey("RightArm"))
                return;                 // a rig we don't know: rather too much than nothing at all
            SkinnedMeshRenderer[] made = part.GetComponentsInChildren<SkinnedMeshRenderer>(true), from = source.GetComponentsInChildren<SkinnedMeshRenderer>(true);
            for (int i = 0; i < made.Length; i++)
            {
                SkinnedMeshRenderer smr = made[i];
                Mesh m = smr.sharedMesh;
                if (!Usable(m))
                    continue;
                // The game's own removal has just made this part a copy: change that one, its name and life stay as they are. (Not a "MeshMorph-" name, by
                // which the game destroys a mesh with its part: TacticalSmartWatch still works on these meshes a moment after a change of clothes.)
                if (from.Any(r => r.sharedMesh == m))
                    smr.sharedMesh = m = UnityEngine.Object.Instantiate(m);
                // strands near the neck stay away: they would hang before the eyes
                bool strands = smr.sharedMaterials.Any(x => x != null && x.name.StartsWith("VCJute_"));
                Mesh whole = i < from.Length && from[i].name == smr.name ? from[i].sharedMesh : null;
                int[][] keep;
                if (!Usable(whole) || whole.vertexCount != m.vertexCount || whole.subMeshCount != m.subMeshCount)
                    keep = OnArms(m, smr.bones, false);
                else if (!sleeves.TryGetValue(whole, out keep))
                    sleeves[whole] = keep = OnArms(whole, smr.bones, !strands);
                for (int s = 0; s < keep.Length; s++)
                    m.SetTriangles(keep[s], s, false);
                Unmark(m);
            }
            for (int c = 0; c < rig.childCount; c++)
            {
                if (rig.GetChild(c).name != "body")
                    continue;
                foreach (var smr in rig.GetChild(c).GetComponentsInChildren<SkinnedMeshRenderer>(true))
                {
                    Mesh m = smr.sharedMesh;
                    if (!Usable(m))
                        continue;
                    bool own = MeshMorph.IsInstance(m) || SkinCover.Owns(smr, m);     // this character's own copy
                    Mesh arms = own ? m : null;
                    if (!own && bareArms.TryGetValue(m, out arms) && arms != null)
                    {                   // used before: whatever a mod did to it meanwhile (a wrist pulled in under a watch) starts afresh
                        arms.vertices = m.vertices;
                        arms.normals = m.normals;
                        arms.tangents = m.tangents;
                        smr.sharedMesh = arms;
                        continue;
                    }
                    if (!own)
                    {
                        bareArms[m] = arms = UnityEngine.Object.Instantiate(m);
                        arms.name = m.name;
                    }
                    int[][] keep = OnArms(m, smr.bones, false, false);
                    for (int s = 0; s < keep.Length; s++)
                        arms.SetTriangles(keep[s], s, false);
                    smr.sharedMesh = arms;
                }
            }
        }

        static bool Usable(Mesh m) => m != null && m.isReadable && m.vertexCount > 0 && m.boneWeights.Length == m.vertexCount;

        /// <summary>
        /// The triangles of m that are on the arms, per submesh. Corners marked for first person (color red, tools/pack_unity.py) go; with "closed" a mark
        /// near the neck doesn't cut into a sleeve: marked triangles stay if what is left of the outfit still joins them to an unmarked one (the top of a
        /// sleeve does, a flashlight on the shoulder or a scrap of the chest doesn't). Pieces marked to go as a whole (254) always go.
        /// </summary>
        static int[][] OnArms(Mesh m, Transform[] bones, bool closed, bool marked = true)
        {
            BoneWeight[] w = m.boneWeights;
            bool[] arm = bones.Select(OfArm).ToArray();
            float Of(int bone, float weight) => bone < arm.Length && arm[bone] ? weight : 0f;
            Color32[] mark = marked ? m.colors32 : new Color32[0];
            if (mark.Length != w.Length)
                mark = new Color32[w.Length];      // none
            var keep = new bool[w.Length];
            for (int i = 0; i < w.Length; i++)
                keep[i] = Of(w[i].boneIndex0, w[i].weight0) + Of(w[i].boneIndex1, w[i].weight1)
                    + Of(w[i].boneIndex2, w[i].weight2) + Of(w[i].boneIndex3, w[i].weight3) >= (mark[i].r == 0 ? Least : LeastMarked);
            if (marked)
            {
                for (int i = 0; i < keep.Length; i++)
                    keep[i] &= closed ? mark[i].r != GearFirstPerson.Whole : mark[i].r == 0;
                bool[] joined = closed ? Joined(m, keep, mark) : null;
                for (int i = 0; closed && i < keep.Length; i++)
                    keep[i] &= joined[i];
            }
            var result = new int[m.subMeshCount][];
            for (int s = 0; s < result.Length; s++)
            {
                int[] t = m.GetTriangles(s);
                int n = 0;
                for (int i = 0; i + 2 < t.Length; i += 3)
                {
                    if (!keep[t[i]] || !keep[t[i + 1]] || !keep[t[i + 2]])
                        continue;
                    t[n++] = t[i];
                    t[n++] = t[i + 1];
                    t[n++] = t[i + 2];
                }
                Array.Resize(ref t, n);
                result[s] = t;
            }
            return result;
        }

        /// <summary>Per corner: do the kept triangles join it to one without marks?</summary>
        static bool[] Joined(Mesh m, bool[] keep, Color32[] mark)
        {
            Vector3[] v = m.vertices;
            int[] all = m.triangles, up = new int[v.Length];
            var at = new Dictionary<Vector3, int>(v.Length);        // corners in one place are one: texture seams split them
            for (int i = 0; i < up.Length; i++)
            {
                if (!at.TryGetValue(v[i], out int first))
                    at[v[i]] = first = i;
                up[i] = first;
            }
            int Root(int i)
            {
                while (up[i] != i)
                    i = up[i] = up[up[i]];
                return i;
            }
            for (int i = 0; i + 2 < all.Length; i += 3)
            {
                if (!keep[all[i]] || !keep[all[i + 1]] || !keep[all[i + 2]])
                    continue;
                up[Root(all[i])] = Root(all[i + 1]);
                up[Root(all[i + 1])] = Root(all[i + 2]);
            }
            bool Open(int i) => keep[i] && mark[i].r == 0;
            var piece = new bool[v.Length];
            for (int i = 0; i + 2 < all.Length; i += 3)
                if (Open(all[i]) && Open(all[i + 1]) && Open(all[i + 2]))
                    piece[Root(all[i])] = true;
            var result = new bool[v.Length];
            for (int i = 0; i < result.Length; i++)
                result[i] = piece[Root(i)];
            return result;
        }

        /// <summary>No marks left on this part's copy: V3.5's character shader leaves out every marked pixel in first person (_CLIPFPV_ON).</summary>
        static void Unmark(Mesh m)
        {
            Color32[] c = m.colors32;
            if (c.Length == 0)
                return;
            for (int i = 0; i < c.Length; i++)
                c[i].r = 0;
            m.colors32 = c;
        }

        static bool OfArm(Transform bone)
        {
            for (Transform t = bone; t != null; t = t.parent)
                if (t.name == "LeftArm" || t.name == "RightArm")
                    return true;
            return false;
        }
    }

    /// <summary>
    /// Our outfit's pants go over the boots. Vanilla handles that combination with a boot variant (feet_A, usually a
    /// short shaft) picked from GearVariantMatrix for vanilla outfits; for ours, ask for whichever of feet / feet_A
    /// has the shorter shaft.
    /// The pants are fitted to clear every vanilla boot (feet_A where it exists) and our clothing shoes.
    /// V3.2/3.3 ask GearVariantMatrixSO for the variant, V3.4 GearFitMatrixSO (same method); patch whichever exist.
    /// </summary>
    [HarmonyPatch]
    public static class BootVariantPatch
    {
        static readonly Dictionary<string, bool> hasShortShaft = new Dictionary<string, bool>();

        static readonly string[] Matrices = { "GearVariants.GearFitMatrixSO", "GearVariants.GearVariantMatrixSO" };

        static IEnumerable<MethodBase> Targets()
        {
            foreach (string name in Matrices)
            {
                Type t = AccessTools.TypeByName(name);
                MethodBase m = t != null ? AccessTools.Method(t, "GetVariantOrEmpty",
                    new[] { typeof(string), typeof(string), typeof(string), typeof(string) }) : null;
                if (m != null)
                    yield return m;
            }
        }

        static bool Prepare()
        {
            if (Targets().Any())
                return true;
            Log.Warning("[VisibleClothing] GetVariantOrEmpty (GearFitMatrixSO / GearVariantMatrixSO) not found; boots keep their tall shafts under our pants");
            return false;
        }

        static IEnumerable<MethodBase> TargetMethods() => Targets();

        static float Top(GameObject prefab, string part)
        {
            Transform t = prefab != null ? SDCSUtils.getClothingPartWithName(prefab, part) : null;
            Mesh m = t != null ? t.GetComponentInChildren<SkinnedMeshRenderer>(true)?.sharedMesh : null;
            return m != null ? m.bounds.max.y : float.MaxValue;
        }

        static void Postfix(string part, string sourceGearPath, ref string __result)
        {
            try
            {
                if (!SetupEquipmentPatch.OutfitDrawn || !string.IsNullOrEmpty(__result) || string.IsNullOrEmpty(sourceGearPath)
                    || !string.Equals(part, "feet", StringComparison.OrdinalIgnoreCase))
                    return;
                if (!hasShortShaft.TryGetValue(sourceGearPath, out bool a))
                {
                    // the "_A" boot is not always the shorter one (female biker: feet_A is the tall shaft)
                    var go = DataLoader.LoadAsset<GameObject>(sourceGearPath);
                    float top = Top(go, "feet"), topA = Top(go, "feet_A");
                    a = topA < top;
                    hasShortShaft[sourceGearPath] = a;
                }
                if (a)
                    __result = "A";
            }
            catch (Exception e)
            {
                Log.Warning("[VisibleClothing] boot variant check failed: " + e.Message);
            }
        }
    }

    /// <summary>
    /// Weapon mods with their own first-person arms (IGP / IZY Classic and others) hide the player's arms with the
    /// SetTransformActive action on the "hands", "hands_A" and "body" parts. Our gloves and shirts are separate parts
    /// ("handsVC", "bodyVC") next to those, so mirror the change onto them; otherwise they float over the weapon's arms.
    /// Only when the action really ran: a mod that keeps the player's arms (MeleeOverhaulProto) skips it in a prefix.
    /// Our part is looked up by its own name, the same way the action looks up the vanilla one, so it is found in the
    /// same rig even when the vanilla part is gone (full gloves remove "hands": Excludes).
    /// </summary>
    [HarmonyPatch(typeof(MinEventActionSetTransformActive), nameof(MinEventActionSetTransformActive.Execute))]
    public static class SetTransformActivePatch
    {
        static readonly AccessTools.FieldRef<MinEventActionSetTransformActive, string> pathRef =
            AccessTools.FieldRefAccess<MinEventActionSetTransformActive, string>("transformPath");
        static readonly AccessTools.FieldRef<MinEventActionSetTransformActive, string> parentRef =
            AccessTools.FieldRefAccess<MinEventActionSetTransformActive, string>("parent_transform");
        static readonly AccessTools.FieldRef<MinEventActionSetTransformActive, bool> activeRef =
            AccessTools.FieldRefAccess<MinEventActionSetTransformActive, bool>("isActive");

        static string OurPart(string vanilla)
        {
            if (vanilla.Equals("hands", StringComparison.OrdinalIgnoreCase) || vanilla.Equals("hands_A", StringComparison.OrdinalIgnoreCase))
                return "handsVC";
            if (vanilla.Equals("body", StringComparison.OrdinalIgnoreCase))
                return "bodyVC";
            return null;
        }

        static void Postfix(MinEventActionSetTransformActive __instance, MinEventParams _params, bool __runOriginal)
        {
            try
            {
                if (!__runOriginal)
                    return;
                string path = pathRef(__instance);
                string ours = path != null ? OurPart(path) : null;
                if (ours == null || !string.IsNullOrEmpty(parentRef(__instance)) || _params?.Self == null
                    || _params.Self.RootTransform == null)
                    return;
                Transform part = GameUtils.FindDeepChild(_params.Self.RootTransform, ours);
                bool active = activeRef(__instance);
                if (part != null && part.gameObject.activeSelf != active)
                    part.gameObject.SetActive(active);
            }
            catch (Exception e)
            {
                Log.Warning("[VisibleClothing] mirroring a hidden arm part failed: " + e.Message);
            }
        }
    }

    /// <summary>
    /// Jute physics. A pack's jute cards are skinned partly to "swing bones" (tools/pack_unity.py jute_springs: about
    /// thirty cards per bone, the roots stay on the garment, the free ends follow the bone more and more). Each is a
    /// child of the body bone the cards' free ends move with, named "VCJ_&lt;item&gt;_&lt;n&gt;", its local +Y pointing down the
    /// cards, +Z out of the garment, with a child "&lt;name&gt;_tip" at the cards' mean length. The game copies extra gear
    /// bones into the character's skeleton itself (SDCSUtils.MatchRigs, removed again on the next re-equip), so all
    /// that is needed here is to move them: one spring per bone, simulated in world space after the animation
    /// (LateUpdate), so the strands lag, swing and settle as the body moves, droop when it bends and sway a little.
    /// Off in first person (the view rig keeps them at rest) and for characters out of sight or far away.
    /// </summary>
    public static class JuteSprings
    {
        public const string Prefix = "VCJ_";

        public static void Attach(GameObject part)
        {
            if (part == null)
                return;
            foreach (var smr in part.GetComponentsInChildren<SkinnedMeshRenderer>(true))
            {
                JuteSpringRig rig = null;
                foreach (Transform b in smr.bones)
                {
                    if (b == null || !b.name.StartsWith(Prefix) || b.name.EndsWith("_tip"))
                        continue;
                    if (rig == null)
                    {
                        Transform root = b;
                        while (root.parent != null && root.name != "Origin")
                            root = root.parent;
                        rig = root.gameObject.GetComponent<JuteSpringRig>();
                        if (rig == null)   // Unity's null, not ??: a missing component can be a "fake null" object
                            rig = root.gameObject.AddComponent<JuteSpringRig>();
                        rig.AddRenderer(smr);
                    }
                    rig.Add(b);
                }
            }
        }
    }

    public class JuteSpringRig : MonoBehaviour
    {
        // a damped spring on each bone's free end, in world units per second: pull toward the hanging pose (1/s^2) and
        // drag (1/s). About 3.3 swings a second, lightly damped; at a 6 m/s sprint the ends trail about 9 cm (25
        // degrees) at any frame rate. Integrated in steps of at most 1/240 s: with longer ones the length limit drags
        // the end along with the body (at 1/60 s the trail was 1.7 cm, at 1/144 s 7 cm; checked in a Python copy of this loop).
        const float Pull = 432f, Drag = 8.4f, MaxStep = 1f / 240f, MaxDelta = 0.1f;
        // the strands hang toward the ground a little more than they lie on the garment (most when the wearer bends)
        const float Droop = 0.3f;
        const float MaxAngle = 40f, Inward = 0.25f, SwayAmp = 0.05f, MaxDistance = 40f;
        static readonly float CosMaxAngle = Mathf.Cos(MaxAngle * Mathf.Deg2Rad);

        class Spring
        {
            public Transform t, tipT;
            public Quaternion rest;
            public float phase;
            public Vector3 tip, vel, lastOrigin;
            public Quaternion lastRot;
            public bool live;
        }

        readonly List<Spring> springs = new List<Spring>();
        readonly List<Renderer> renderers = new List<Renderer>();
        bool resting;

        public void AddRenderer(Renderer r)
        {
            if (r != null && !renderers.Contains(r))
                renderers.Add(r);
        }

        public void Add(Transform b)
        {
            for (int i = 0; i < springs.Count; i++)
                if (springs[i].t == b)
                    return;
            springs.Add(new Spring
            {
                t = b,
                tipT = b.Find(b.name + "_tip"),
                rest = b.localRotation,
                phase = (b.name.GetHashCode() & 0xFFFF) / 65535f * 6.2831853f,
            });
        }

        bool Visible()
        {
            bool any = false;
            for (int i = renderers.Count - 1; i >= 0; i--)
            {
                Renderer r = renderers[i];
                if (r == null)
                {
                    renderers.RemoveAt(i);
                    continue;
                }
                if (r.enabled && r.gameObject.activeInHierarchy && r.isVisible)
                    any = true;
            }
            if (!any)
                return false;
            Camera cam = Camera.main;
            return cam == null || (cam.transform.position - transform.position).sqrMagnitude < MaxDistance * MaxDistance;
        }

        /// <summary>A direction from the bone's root: within MaxAngle of the rest direction, not into the garment.</summary>
        static Vector3 Constrain(Vector3 d, Vector3 restDir, Vector3 outward)
        {
            float m = d.magnitude;
            d = m > 1e-5f ? d / m : restDir;
            if (Vector3.Dot(restDir, d) < CosMaxAngle)   // the angle only when it is over the limit (runs per substep)
                d = Vector3.Slerp(restDir, d, MaxAngle / Vector3.Angle(restDir, d)).normalized;
            return NotInto(d, restDir, outward);
        }

        /// <summary>Where the free end hangs at rest, as a direction (sway: a slow sideways drift, in strand lengths).</summary>
        static Vector3 Hang(Vector3 restDir, Vector3 outward, float sway)
        {
            Vector3 hang = NotInto((restDir + Vector3.down * Droop).normalized, restDir, outward);
            return hang + Vector3.Cross(restDir, outward) * sway;
        }

        static Vector3 NotInto(Vector3 d, Vector3 restDir, Vector3 outward)
        {
            // not into the garment: the strands lie on it already
            float into = Vector3.Dot(restDir, outward) - Vector3.Dot(d, outward);
            return into > Inward ? (d + outward * (into - Inward)).normalized : d;
        }

        void LateUpdate()
        {
            for (int i = springs.Count - 1; i >= 0; i--)
                if (springs[i].t == null)
                    springs.RemoveAt(i);
            if (springs.Count == 0)
                return;
            if (!Visible())
            {
                if (!resting)
                {
                    foreach (var s in springs)
                    {
                        s.t.localRotation = s.rest;
                        s.live = false;
                    }
                    resting = true;
                }
                return;
            }
            resting = false;
            float dt = Mathf.Min(Time.deltaTime, MaxDelta);
            int steps = dt > 0f ? Mathf.CeilToInt(dt / MaxStep) : 0;
            float h = steps > 0 ? dt / steps : 0f;
            float time = Time.time;
            foreach (var s in springs)
            {
                Transform t = s.t;
                t.localRotation = s.rest;            // the animation never touches these bones
                Vector3 o = t.position;
                Quaternion r = t.rotation;
                float len = s.tipT != null ? Mathf.Max((s.tipT.position - o).magnitude, 0.02f) : 0.2f;
                float sway = (Mathf.Sin(time * 1.3f + s.phase) + 0.5f * Mathf.Sin(time * 2.9f + 2f * s.phase)) * SwayAmp;
                Vector3 restDir = t.up, outward = t.forward;
                if (!s.live || (o - s.lastOrigin).sqrMagnitude > 0.25f)
                {
                    s.tip = o + Hang(restDir, outward, sway) * len;   // first frame, or a teleport: start at rest
                    s.vel = Vector3.zero;
                    s.lastOrigin = o;
                    s.lastRot = r;
                    s.live = true;
                }
                Vector3 d = Constrain(s.tip - o, restDir, outward);
                for (int k = 1; k <= steps; k++)
                {
                    // the body bone moves and turns during the frame (root and rest pose in between last frame's and
                    // this one's); the free end follows on its spring
                    float a = (float)k / steps;
                    Vector3 ok = Vector3.Lerp(s.lastOrigin, o, a), start = s.tip, rd = restDir, ow = outward;
                    if (k < steps)
                    {
                        Quaternion rk = Quaternion.Slerp(s.lastRot, r, a);
                        rd = rk * Vector3.up;
                        ow = rk * Vector3.forward;
                    }
                    s.vel += (Pull * (ok + Hang(rd, ow, sway) * len - s.tip) - Drag * s.vel) * h;
                    d = Constrain(s.tip + s.vel * h - ok, rd, ow);
                    s.tip = ok + d * len;
                    s.vel = (s.tip - start) / h;   // what the limits left of the move
                }
                s.lastOrigin = o;
                s.lastRot = r;
                t.rotation = Quaternion.FromToRotation(restDir, d) * t.rotation;
            }
        }
    }

    /// <summary>
    /// Still-crouch camouflage, for a set bonus (the Ghillie set): a player with a buff tagged "vcStillCamo" who
    /// crouches and holds still for two seconds, while nothing is after them, turns undetectable, until they move, turn
    /// or look around, stand up, make a noise, hurt something, or something targets them anyway. So a chase has to be
    /// shaken off first (out of sight until the hunters give up), then the player can go to ground. Undetectable
    /// = Entity.IsIgnoredByAI (vanilla AI: targeting, keeping a target, hearing) and a stealth light level of 0 (AI that
    /// judges sight by light, like SCore's NPCs). All on the server, where the AI and the player's stealth run; the HUD
    /// buff "buffVCStillHidden" follows it to the client.
    /// </summary>
    public static class StillCamo
    {
        public const string EnableTag = "vcStillCamo", HiddenBuff = "buffVCStillHidden";
        public const float StillSeconds = 2f;
        /// <summary>Turning or looking further than this from where the still spell began starts it over (a remote
        /// player's rotation reaches the server in steps of 1.4 degrees).</summary>
        public const float TurnDegrees = 5f;
        /// <summary>How often to look for anything targeting the player, while it matters (crouched and still).</summary>
        public const float HuntCheckSeconds = 0.25f;
        static FastTags<TagGroup.Global> tag;
        static bool tagReady;

        class State
        {
            public float stillFor, lastTime, nextHuntCheck;
            public Vector3 lastPos;
            public Vector2 refLook;
            public bool hidden, refSet, hunted;
        }

        static readonly Dictionary<int, State> states = new Dictionary<int, State>();

        public static bool IsHidden(Entity e) => e is EntityPlayer && states.TryGetValue(e.entityId, out State s) && s.hidden;

        static void SetHidden(EntityPlayer p, State s, bool on)
        {
            s.hidden = on;
            if (p.Buffs == null)
                return;
            if (on)
                AddBuff(p.Buffs, HiddenBuff);
            else if (p.Buffs.HasBuff(HiddenBuff))
                p.Buffs.RemoveBuff(HiddenBuff);
        }

        static MethodInfo addBuff;
        static object[] addBuffArgs;

        /// <summary>EntityBuffs.AddBuff(name, ...) gained a parameter in 3.5: found by reflection so one DLL runs on
        /// every game version, the rest of the arguments left at their defaults.</summary>
        static void AddBuff(EntityBuffs buffs, string name)
        {
            if (addBuff == null)
            {
                foreach (MethodInfo m in typeof(EntityBuffs).GetMethods(BindingFlags.Public | BindingFlags.Instance))
                {
                    ParameterInfo[] ps = m.GetParameters();
                    if (m.Name != "AddBuff" || ps.Length < 2 || ps[0].ParameterType != typeof(string) || ps[1].ParameterType != typeof(int))
                        continue;
                    addBuff = m;
                    addBuffArgs = ps.Select(x => x.HasDefaultValue ? x.DefaultValue : null).ToArray();
                    break;
                }
                if (addBuff == null)
                    throw new MissingMethodException("EntityBuffs.AddBuff(string, int, ...)");
            }
            var args = (object[])addBuffArgs.Clone();
            args[0] = name;
            addBuff.Invoke(buffs, args);
        }

        /// <summary>By ref: PlayerStealth is a struct (EntityPlayer.Stealth), a copy would drop the light level.</summary>
        public static void Tick(ref PlayerStealth stealth)
        {
            EntityPlayer p = stealth.player;
            if (p == null)
                return;
            if (!tagReady)
            {
                tag = FastTags<TagGroup.Global>.Parse(EnableTag);
                tagReady = true;
            }
            bool enabled = p.IsAlive() && p.Buffs != null && p.Buffs.HasBuffByTag(tag);
            if (!states.TryGetValue(p.entityId, out State s))
            {
                if (!enabled)
                    return;
                s = new State { lastTime = Time.time, lastPos = p.position };
                states[p.entityId] = s;
            }
            float now = Time.time, dt = Mathf.Clamp(now - s.lastTime, 0f, 0.5f);
            Vector3 d = p.position - s.lastPos;
            d.y = 0f;
            s.lastTime = now;
            s.lastPos = p.position;
            bool calm = enabled && p.IsCrouching && p.AttachedToEntity == null
                && p.speedForward * p.speedForward + p.speedStrafe * p.speedStrafe < 0.0025f
                && (dt <= 0f || d.magnitude < 0.1f * dt + 0.005f);
            // turning or looking around counts as moving: measured from where the still spell began, so a slow turn
            // adds up
            Vector2 look = calm ? Look(p) : Vector2.zero;
            bool turned = calm && s.refSet && (Mathf.Abs(Mathf.DeltaAngle(look.x, s.refLook.x)) > TurnDegrees
                || Mathf.Abs(Mathf.DeltaAngle(look.y, s.refLook.y)) > TurnDegrees);
            if (!calm || turned)
            {
                s.refSet = false;
                s.nextHuntCheck = 0f;   // a new spell looks for hunters at once
            }
            if (calm && !s.refSet)
            {
                s.refLook = look;
                s.refSet = true;
            }
            bool still = calm && !turned;
            // also on the tick the player would vanish, so nothing that spotted them since the last look is missed
            if (still && (now >= s.nextHuntCheck || (!s.hidden && s.stillFor + dt >= StillSeconds)))
            {
                s.hunted = Hunted(p);
                s.nextHuntCheck = now + HuntCheckSeconds;
            }
            bool counting = still && !s.hunted;   // nothing hides from what is already after it
            s.stillFor = counting ? s.stillFor + dt : 0f;
            bool hide = counting && s.stillFor >= StillSeconds;
            if (hide != s.hidden)
                SetHidden(p, s, hide);
            if (s.hidden)
                stealth.lightLevel = 0f;
            else if (!enabled)
                states.Remove(p.entityId);
        }

        /// <summary>Where the player looks, as (pitch, yaw) in degrees. The host's own player: the camera itself, so
        /// a third-person camera swung round a still body counts too. A remote player: their pitch and facing as
        /// sent to the server (the server never sees a client's third-person camera; the body follows it only once it
        /// is about 18 degrees off).</summary>
        static Vector2 Look(EntityPlayer p)
        {
            if (p is EntityPlayerLocal lp && lp.vp_FPCamera != null)
            {
                Vector3 e = lp.vp_FPCamera.transform.eulerAngles;
                return new Vector2(e.x, e.y);
            }
            return new Vector2(p.rotation.x, p.rotation.y);
        }

        /// <summary>Is anything hunting the player (its attack target, or the revenge target the game keeps for a
        /// while after a hit)? Other players and drones don't count: a medic drone targets its owner to heal them, a
        /// player hit by friendly fire keeps a revenge target, and neither is AI that hiding fools. One pass over the
        /// loaded entities, a few times a second while the player is still.</summary>
        static bool Hunted(EntityPlayer p)
        {
            if (p.world == null)
                return false;
            List<Entity> list = p.world.Entities.list;
            for (int i = 0; i < list.Count; i++)
            {
                if (list[i] is EntityAlive a && a != p && !(a is EntityPlayer) && !(a is EntityDrone) && !a.IsDead()
                    && (a.GetAttackTarget() == p || a.GetRevengeTarget() == p))
                    return true;
            }
            return false;
        }

        /// <summary>Any noise the player makes that the AI would hear: back in sight, and the count starts over.</summary>
        public static void Noise(Entity instigator, string clipName, float volumeScale)
        {
            if (!(instigator is EntityPlayer p) || !states.TryGetValue(p.entityId, out State s))
                return;
            if (!AIDirectorData.FindNoise(clipName, out AIDirectorData.Noise noise) || noise.volume * volumeScale <= 0f)
                return;
            Reveal(p, s);
        }

        /// <summary>The player hurt something: a hit makes noise even where the swing has none (melee swings carry
        /// no AI noise in sounds.xml), and the one hit gets its revenge target (the game skips players the AI
        /// ignores).</summary>
        public static void Hit(EntityAlive victim, DamageResponse response)
        {
            if (states.Count == 0 || victim == null || victim.world == null)
                return;
            int id = response.Source != null ? response.Source.getEntityId() : -1;
            if (id == -1 || id == victim.entityId || !states.TryGetValue(id, out State s))
                return;
            if (victim.world.GetEntity(id) is EntityPlayer p)
                Reveal(p, s);
        }

        static void Reveal(EntityPlayer p, State s)
        {
            s.stillFor = 0f;
            if (s.hidden)
                SetHidden(p, s, false);
        }
    }

    [HarmonyPatch(typeof(PlayerStealth), nameof(PlayerStealth.TickServer))]
    public static class StillCamoTickPatch
    {
        static void Postfix(ref PlayerStealth __instance)   // a struct: ref, or the light level lands on a copy
        {
            try
            {
                StillCamo.Tick(ref __instance);
            }
            catch (Exception e)
            {
                Log.Warning("[VisibleClothing] still camouflage tick failed: " + e.Message);
            }
        }
    }

    /// <summary>Before the AI director drops a hidden player's noise (it ignores players the AI ignores).</summary>
    [HarmonyPatch(typeof(AIDirector), nameof(AIDirector.NotifyNoise))]
    public static class StillCamoNoisePatch
    {
        static void Prefix(Entity instigator, string clipName, float volumeScale)
        {
            try
            {
                StillCamo.Noise(instigator, clipName, volumeScale);
            }
            catch (Exception e)
            {
                Log.Warning("[VisibleClothing] still camouflage noise failed: " + e.Message);
            }
        }
    }

    /// <summary>Before the hit is handled (its revenge target skips players the AI ignores). Every damage path goes
    /// through here: the host's own hits and the server's copy of a client's hit (NetPackageDamageEntity).</summary>
    [HarmonyPatch(typeof(EntityAlive), nameof(EntityAlive.ProcessDamageResponseLocal))]
    public static class StillCamoHitPatch
    {
        static void Prefix(EntityAlive __instance, DamageResponse _dmResponse)
        {
            try
            {
                StillCamo.Hit(__instance, _dmResponse);
            }
            catch (Exception e)
            {
                Log.Warning("[VisibleClothing] still camouflage hit failed: " + e.Message);
            }
        }
    }

    [HarmonyPatch(typeof(Entity), nameof(Entity.IsIgnoredByAI))]
    public static class StillCamoIgnorePatch
    {
        static void Postfix(Entity __instance, ref bool __result)
        {
            if (!__result && StillCamo.IsHidden(__instance))
                __result = true;
        }
    }
}
