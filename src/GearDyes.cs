using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Xml;
using HarmonyLib;
using UnityEngine;

namespace VisibleClothing
{
    /// <summary>
    /// Dyes on Visible Clothing gear, with LittleRedSonja's Never Enough Colors. Without that mod nothing here runs.
    /// Never Enough keeps the list of colors, the dye squares in the Modify window and the chosen names on the item
    /// (metadata "SonjaDye_0" to "_3", "SonjaCosmeticDye_0" to "_3" for the cosmetic worn over it). Its own armor is colored by
    /// its shader; gear from Visible Clothing wears the game's character shader, so the colors are painted into a copy of the
    /// piece's texture instead (unity/Assets/VCDye/VCDye.shader), once per look, and shared by everyone who wears it. The game
    /// gives every drawn part its own copy of the material (and destroys it with the part), so only the texture is exchanged.
    /// Which spots a dye reaches, and what is divided out before it, comes with the texture: tools/dye_maps.py makes the two
    /// maps, the bundle material carries them in _DetailAlbedoMap (zones) and _ParallaxMap (tone), unused by Standard here.
    /// A color can be a camo: any mod's SonjaArmorDyes.xml may add camo="texture" and tile="meters" to a Color, and
    /// bundle="Resources/file.unity3d" to its root. Never Enough reads the same entry as the plain average color.
    /// </summary>
    public static class GearDyes
    {
        const string DyeMod = "LittleRedSonja_NeverEnough";
        const string DyeFile = "SonjaArmorDyes.xml";
        const string Worn = "SonjaDye_", Cosmetic = "SonjaCosmeticDye_";
        const int Slots = 4;
        const int SparePaints = 2;      // painted textures kept after nobody wears them (a rig is rebuilt often) ...
        const long SpareBytes = 48L << 20;      // ... as long as they are small: one of 4096 x 4096 takes 85 MB

        static string modPath;      // this mod's folder: the painter's bundle lies in it

        static string Bundle => "#" + modPath + "/Resources/vc_dye.unity3d?";

        /// <summary>When the mods start (all are loaded by then). The colors themselves are only read once gear is drawn.</summary>
        public static void Init(Mod mod)
        {
            modPath = mod.Path;
            if (GameManager.IsDedicatedServer || !ModManager.ModLoaded(DyeMod))
                return;
            try
            {
                Listen();
            }
            catch (Exception e)
            {
                Log.Warning("[VisibleClothing] following Never Enough Colors failed, new dyes may show late: " + (e.InnerException ?? e).Message);
            }
        }

        internal sealed class Look
        {
            public int id;
            public Texture albedo, zones, tone;
            public readonly Dictionary<string, List<KeyValuePair<Mesh, int>>> meshes = new Dictionary<string, List<KeyValuePair<Mesh, int>>>();
        }

        sealed class Camo
        {
            public string uri;
            public float repeats;
            public Texture tile;
            public bool tried;
        }

        internal sealed class Painted
        {
            internal string key, part;
            internal Look look;
            internal string[] names;
            internal RenderTexture texture;
        }

        static readonly int Albedo = Shader.PropertyToID("_Albedo");
        static readonly Dictionary<Material, Look> looks = new Dictionary<Material, Look>();
        static readonly HashSet<int> knownParts = new HashSet<int>();
        static readonly Dictionary<string, Painted> painted = new Dictionary<string, Painted>();
        static readonly List<Painted> spare = new List<Painted>();
        static readonly List<DyedPart> parts = new List<DyedPart>();
        static readonly Dictionary<string, Camo> camos = new Dictionary<string, Camo>();
        static bool looked, active;
        static FieldInfo knownDyes;
        static Material painter;

        // ---- what can be dyed (GameShader.Convert)

        public static void Register(Material game, Material bundle)
        {
            const string Zones = "_DetailAlbedoMap", Tone = "_ParallaxMap";
            if (GameManager.IsDedicatedServer || !bundle.HasProperty(Zones) || !bundle.HasProperty(Tone))
                return;
            if (!ModManager.ModLoaded(DyeMod))
            {
                bundle.SetTexture(Zones, null);      // nobody will ask for them: let the game unload them
                bundle.SetTexture(Tone, null);
                return;
            }
            Texture zones = bundle.GetTexture(Zones), tone = bundle.GetTexture(Tone), albedo = bundle.GetTexture("_MainTex");
            if (zones == null && albedo != null && bundle.name.StartsWith("VC_Clothing"))
            {
                // the mod's own 12 clothing items: their maps lie in the painter's bundle (clothing_dyes/dyes.json)
                zones = DataLoader.LoadAsset<Texture2D>(Bundle + albedo.name + "_zones");
                tone = DataLoader.LoadAsset<Texture2D>(Bundle + albedo.name + "_tone");
            }
            if (zones != null && tone != null)
                looks[game] = looks.Values.FirstOrDefault(k => k.albedo == albedo)      // a cloth part with the same texture
                    ?? new Look { id = looks.Count, albedo = albedo, zones = zones, tone = tone };
        }

        /// <summary>Remembers the source part's meshes: a camo is laid over the piece as it was modeled, not as it moves.</summary>
        public static void RememberMeshes(GameObject part)
        {
            if (looks.Count == 0 || !knownParts.Add(part.GetInstanceID()))
                return;
            string id = PartId(part);
            foreach (var r in part.GetComponentsInChildren<SkinnedMeshRenderer>(true))
            {
                Material[] mats = r.sharedMaterials;
                for (int i = 0; i < mats.Length; i++)
                {
                    if (mats[i] == null || r.sharedMesh == null || mats[i].name.StartsWith("VCJute_") || !looks.TryGetValue(mats[i], out Look k))
                        continue;
                    if (!k.meshes.TryGetValue(id, out var list))
                        k.meshes[id] = list = new List<KeyValuePair<Mesh, int>>();
                    var draw = new KeyValuePair<Mesh, int>(r.sharedMesh, i);
                    if (!list.Contains(draw))
                        list.Add(draw);
                }
            }
        }

        /// <summary>The part's prefab and its own name: every outfit's part is called bodyVC.</summary>
        static string PartId(GameObject part) => part.transform.root.name + "/" + part.name;

        // ---- Never Enough Colors

        static bool Active()
        {
            if (looked)
                return active;
            looked = true;
            try
            {
                if (looks.Count == 0)
                    return looked = false;      // nothing that takes dye has been drawn yet: look again later
                if (!ModManager.ModLoaded(DyeMod))
                    return false;
                Type registry = AccessTools.TypeByName("SonjaDyesSystem.SonjaArmorDyeRegistry");
                knownDyes = registry == null ? null : AccessTools.Field(registry, "KnownDyes");
                if (!(knownDyes?.GetValue(null) is Dictionary<string, Color> list))
                {
                    Log.Warning("[VisibleClothing] Never Enough Colors is installed, but its color list wasn't found: gear can't be dyed (other version?)");
                    return false;
                }
                painter = DataLoader.LoadAsset<Material>(Bundle + "VCDye");
                if (painter == null || painter.shader == null || !painter.shader.isSupported)
                {
                    Log.Warning("[VisibleClothing] the dye painter (Resources/vc_dye.unity3d) didn't load: gear can't be dyed");
                    return false;
                }
                ReadCamos();
                active = true;
                Log.Out($"[VisibleClothing] gear can be dyed with Never Enough Colors: {list.Count} colors, {camos.Count} of them camo");
            }
            catch (Exception e)
            {
                active = false;
                Log.Warning("[VisibleClothing] dyes are off: " + (e.InnerException ?? e).Message);
            }
            return active;
        }

        static void ReadCamos()
        {
            foreach (Mod mod in ModManager.GetLoadedMods())
            {
                string file = mod.Path + "/" + DyeFile;
                if (!File.Exists(file))
                    continue;
                try
                {
                    var xml = new XmlDocument();
                    xml.Load(file);
                    string bundle = xml.DocumentElement?.GetAttribute("bundle");
                    if (string.IsNullOrEmpty(bundle))
                        continue;
                    foreach (XmlNode n in xml.DocumentElement.ChildNodes)
                        if (n is XmlElement e && e.HasAttribute("camo") && e.HasAttribute("name"))
                        {
                            float tile = float.TryParse(e.GetAttribute("tile"), NumberStyles.Float, CultureInfo.InvariantCulture, out float t) && t > 0.01f ? t : 0.6f;
                            camos[e.GetAttribute("name")] = new Camo { uri = "#" + mod.Path + "/" + bundle + "?" + e.GetAttribute("camo"), repeats = 1f / tile };
                        }
                }
                catch (Exception e)
                {
                    Log.Warning("[VisibleClothing] " + file + ": " + e.Message);
                }
            }
        }

        /// <summary>
        /// Never Enough goes over a character after the game has built it, and again when a color is picked or arrives from
        /// another player. Ours has to come last each time.
        /// </summary>
        static void Listen()
        {
            var harmony = new Harmony("elisk.visibleclothing.dyes");
            ModEvents.WorldShuttingDown.RegisterHandler(Leave);
            harmony.Patch(AccessTools.Method(typeof(XUiC_ItemActionList), nameof(XUiC_ItemActionList.SetCraftingActionList)),
                postfix: new HarmonyMethod(typeof(GearDyes), nameof(OfferModify)));
            void After(string type, string method, string then)
            {
                try
                {
                    MethodInfo m = AccessTools.TypeByName(type) is Type t ? AccessTools.Method(t, method) : null;
                    if (m == null)
                        throw new MissingMethodException("not found");
                    harmony.Patch(m, postfix: new HarmonyMethod(typeof(GearDyes), then));
                }
                catch (Exception e)      // another version of that mod: the others still help
                {
                    Log.Warning($"[VisibleClothing] Never Enough Colors' {type}.{method}: {e.Message}. A new color may show only after the armor is put on again");
                }
            }
            After("SonjaDyesSystem.SonjaDyes_ShaderFixes", "ApplyShaderFixes", nameof(AfterModel));
            After("SonjaDyesSystem.SonjaArmorDyes", "ApplyAllEquippedDyes", nameof(AfterRenderer));
            After("XUiC_SonjaArmorDyePanel", "OnDyePickerChanged", nameof(RefreshAll));
            After("XUiC_SonjaArmorDyePanel", "ClearAllDyes", nameof(RefreshAll));
            After("SonjaDyesSystem.NetPackageSonjaDyeUpdate", "ProcessPackage", nameof(RefreshAll));
        }

        static readonly FastTags<TagGroup.Global> dyeable = FastTags<TagGroup.Global>.Parse("SonjaArmor");

        // ItemStack.itemValue: a field in V3.2, a property from V3.3 on
        static readonly FieldInfo valueField = typeof(ItemStack).GetField("itemValue", AccessTools.all);
        static readonly PropertyInfo valueProperty = typeof(ItemStack).GetProperty("itemValue", AccessTools.all);

        // V3.3 put a new value in front of this enum: go by name, not by the numbers compiled in
        static readonly XUiC_ItemStack.StackLocationTypes inBackpack = Location("Backpack"), inToolBelt = Location("ToolBelt");

        static XUiC_ItemStack.StackLocationTypes Location(string name) =>
            (XUiC_ItemStack.StackLocationTypes)Enum.Parse(typeof(XUiC_ItemStack.StackLocationTypes), name);

        static ItemValue ValueOf(ItemStack stack) => (valueProperty != null ? valueProperty.GetValue(stack, null) : valueField?.GetValue(stack)) as ItemValue;

        /// <summary>
        /// The dye squares are in the Modify window, which the game only offers for items with room for mods. Clothing has
        /// none: worn or in the backpack, what can be dyed gets the entry too. Not at a trader: there the game only offers Sell.
        /// </summary>
        static void OfferModify(XUiC_ItemActionList __instance, XUiController itemController)
        {
            if (__instance.xui.Trader?.TraderData != null)
                return;
            ItemStack stack = null;
            if (itemController is XUiC_EquipmentStack worn)
                stack = worn.ItemStack;
            else if (itemController is XUiC_ItemStack slot && (slot.StackLocation == inBackpack || slot.StackLocation == inToolBelt))
                stack = slot.ItemStack;
            if (stack == null || stack.IsEmpty() || !(ValueOf(stack)?.ItemClass is ItemClassArmor item) || !item.HasAnyTags(dyeable)
                || __instance.itemActionEntries.Any(e => e is ItemActionEntryAssemble))
                return;
            __instance.AddActionListEntry(new ItemActionEntryAssemble(itemController));
            __instance.RefreshActionList();
        }

        /// <summary>Leaving a world: its characters are gone, so are their textures.</summary>
        static void Leave(ref ModEvents.SWorldShuttingDownData _data)
        {
            parts.Clear();
            foreach (Painted p in painted.Values.ToArray())
                Discard(p);
        }

        static void AfterModel(GameObject __0)
        {
            if (__0 == null)
                return;
            foreach (var p in __0.GetComponentsInChildren<DyedPart>(true))
                Refresh(p);
        }

        static void AfterRenderer(SkinnedMeshRenderer __0)
        {
            if (__0 != null && __0.TryGetComponent(out DyedPart p))
                Refresh(p);
        }

        static void RefreshAll()
        {
            parts.RemoveAll(p => p == null);
            foreach (DyedPart p in parts.ToArray())
                Refresh(p);
            Tidy();
        }

        // ---- a part was put on a character (StitchPatch), the character is complete (SetupEquipmentPatch)

        public static void Mark(GameObject source, GameObject part)
        {
            if (source == null || part == null || looks.Count == 0 || !Active())
                return;
            // the part is a copy of the source, whose materials are the ones looks knows
            var from = source.GetComponentsInChildren<SkinnedMeshRenderer>(true);
            foreach (var smr in part.GetComponentsInChildren<SkinnedMeshRenderer>(true))
            {
                int slot = SlotOf(smr.name);
                SkinnedMeshRenderer src = slot < 0 ? null : Array.Find(from, r => r.name == smr.name);
                if (src == null || smr.TryGetComponent(out DyedPart _))
                    continue;
                Look[] of = src.sharedMaterials.Select(m => m != null && looks.TryGetValue(m, out Look k) ? k : null).ToArray();
                if (of.All(k => k == null))
                    continue;
                DyedPart p = smr.gameObject.AddComponent<DyedPart>();
                p.renderer = smr;
                p.looks = of;
                p.slot = slot;
                p.source = PartId(source);
                parts.Add(p);
            }
        }

        public static void Apply(GameObject rig, EntityAlive entity, bool ignoreDlc, bool tempCosmetics)
        {
            if (rig == null || entity == null || entity.equipment == null || !Active())
                return;
            foreach (var p in rig.GetComponentsInChildren<DyedPart>(true))
            {
                p.owner = entity;
                p.ignoreDlc = ignoreDlc;
                p.tempCosmetics = tempCosmetics;
                Refresh(p);
            }
            parts.RemoveAll(p => p == null);
            Tidy();
        }

        /// <summary>
        /// For UI mods that build a piece on a rig of their own, without a character: shows this item's dyes on it. Call it after
        /// the piece is built and again when a color was picked. The rig has to stay (it may be inactive) as long as the piece is
        /// shown; once it is destroyed, ShowItem(null, null, false) frees the textures only it used.
        /// cosmetic: the dyes of the cosmetic worn over the item.
        /// </summary>
        /// <returns>false: nothing on this rig takes dye, or Never Enough Colors isn't there</returns>
        public static bool ShowItem(GameObject rig, ItemValue item, bool cosmetic)
        {
            if (!Active())
                return false;
            DyedPart[] on = rig == null ? new DyedPart[0] : rig.GetComponentsInChildren<DyedPart>(true);
            foreach (DyedPart p in on)
            {
                p.item = item;
                p.itemCosmetic = cosmetic;
                Refresh(p);
            }
            parts.RemoveAll(p => p == null);
            Tidy();
            return on.Length > 0;
        }

        /// <summary>Armor slot a part belongs to by its name (headVC, bodyVC_cape, ...).</summary>
        static int SlotOf(string part)
        {
            if (part.StartsWith("head")) return (int)EquipmentSlots.Head;
            if (part.StartsWith("body")) return (int)EquipmentSlots.Chest;
            if (part.StartsWith("hands")) return (int)EquipmentSlots.Hands;
            if (part.StartsWith("feet")) return (int)EquipmentSlots.Feet;
            return -1;
        }

        static readonly string[] none = new string[Slots];

        /// <summary>The dye names on the item this part is drawn from.</summary>
        static string[] NamesFor(DyedPart p)
        {
            ItemValue item = p.item;
            bool cosmetic = p.itemCosmetic;
            if (item == null)
            {
                Equipment eq = p.owner != null ? p.owner.equipment : null;
                if (eq == null)
                    return none;
                bool armor = SetupEquipmentPatch.DrawnArmor(eq, p.slot, p.ignoreDlc, p.tempCosmetics, out cosmetic) != null;
                item = eq.GetSlotItem(armor ? p.slot : p.slot + SetupEquipmentPatch.ClothingOffset);
            }
            string prefix = cosmetic ? Cosmetic : Worn;
            if (item == null || item.IsEmpty())
                return none;
            string[] names = null;
            for (int i = 0; i < Slots; i++)
                if (item.TryGetMetadata(prefix + i, out string name) && !string.IsNullOrEmpty(name) && ColorOf(name).a > 0f)
                    (names ?? (names = new string[Slots]))[i] = name;
            return names ?? none;
        }

        static Color ColorOf(string name) =>
            knownDyes.GetValue(null) is Dictionary<string, Color> list && list.TryGetValue(name, out Color c) ? c : Color.clear;

        internal static void Refresh(DyedPart p)
        {
            if (p == null || p.renderer == null || p.looks == null)
                return;
            try
            {
                string[] names = NamesFor(p);
                bool any = names.Any(n => n != null);
                Material[] mats = p.renderer.sharedMaterials;
                p.wears.Clear();
                for (int i = 0; i < mats.Length && i < p.looks.Length; i++)
                {
                    Look k = p.looks[i];
                    if (k == null || mats[i] == null || mats[i].GetInstanceID() > 0 || !mats[i].HasProperty(Albedo))
                        continue;      // above 0: an asset from a bundle, not this part's own copy
                    Texture t = k.albedo;
                    if (any)
                    {
                        Painted w = Get(k, names, p.source, p.item != null || p.owner is EntityPlayerLocal);
                        p.wears.Add(w);
                        t = w.texture;
                    }
                    if (mats[i].GetTexture(Albedo) != t)
                        mats[i].SetTexture(Albedo, t);
                }
            }
            catch (Exception e)
            {
                Log.Warning("[VisibleClothing] dyeing " + p.name + " failed: " + e.Message);
            }
        }

        // ---- painting

        static Painted Get(Look k, string[] names, string source, bool full)
        {
            // a camo is laid over the piece's shape: men's and women's, and outfits that share a texture, each get their own
            string part = names.Any(n => n != null && camos.ContainsKey(n)) ? source : null;
            string key = k.id + "|" + part + "|" + full + "|" + string.Join("|", names);
            if (painted.TryGetValue(key, out Painted p))
            {
                spare.Remove(p);
                if (p.texture != null && p.texture.IsCreated())
                    return p;
                Discard(p);      // the graphics device was reset
            }
            // the game drops the largest mips of every texture below full quality: a copy larger than what is loaded shows nothing
            // more. Other players are seen from further away: half the size, a quarter of the memory
            int drop = Mathf.Clamp(QualitySettings.globalTextureMipmapLimit, 0, 3) + (full ? 0 : 1);
            int w = Mathf.Max(256, k.albedo.width >> drop), h = Mathf.Max(256, k.albedo.height >> drop);
            var rt = new RenderTexture(w, h, 0, RenderTextureFormat.ARGB32, RenderTextureReadWrite.sRGB)
            {
                name = k.albedo.name + "_dyed", useMipMap = true, autoGenerateMips = false, wrapMode = k.albedo.wrapMode,
                filterMode = FilterMode.Trilinear, anisoLevel = Mathf.Max(1, k.albedo.anisoLevel)
            };
            rt.Create();
            p = new Painted { key = key, part = part, look = k, names = names, texture = rt };
            Paint(p);
            painted[key] = p;
            return p;
        }

        static readonly Vector2[] around =
        {
            new Vector2(-1, -1), new Vector2(0, -1), new Vector2(1, -1), new Vector2(-1, 0), new Vector2(1, 0),
            new Vector2(-1, 1), new Vector2(0, 1), new Vector2(1, 1), Vector2.zero
        };

        static void Paint(Painted p)
        {
            Look k = p.look;
            Vector4 repeats = Vector4.zero;
            for (int i = 0; i < Slots; i++)
            {
                Color c = p.names[i] == null ? Color.clear : ColorOf(p.names[i]);
                c.a = p.names[i] == null ? 0f : 1f;
                painter.SetColor("_Dye" + i, c);
                Texture tile = null;
                if (p.names[i] != null && camos.TryGetValue(p.names[i], out Camo m))
                {
                    if (m.tile == null && !m.tried)
                    {
                        m.tried = true;
                        m.tile = DataLoader.LoadAsset<Texture2D>(m.uri);
                        if (m.tile == null)
                            Log.Warning("[VisibleClothing] camo not found: " + m.uri);
                    }
                    tile = m.tile;
                    if (tile != null)
                        repeats[i] = m.repeats;
                }
                painter.SetTexture("_Camo" + i, tile != null ? tile : Texture2D.whiteTexture);
            }
            painter.SetTexture("_Zones", k.zones);
            painter.SetTexture("_Tone", k.tone);
            RenderTexture before = RenderTexture.active;
            try
            {
                Graphics.Blit(k.albedo, p.texture, painter, 0);
                if (repeats != Vector4.zero && p.part != null && k.meshes.TryGetValue(p.part, out var meshes))
                {
                    painter.SetTexture("_MainTex", k.albedo);
                    painter.SetVector("_CamoScale", repeats);
                    Graphics.SetRenderTarget(p.texture);
                    foreach (Vector2 d in around)      // first a little wider all around, so no edge shows at the UV seams
                    {
                        painter.SetVector("_Shift", new Vector4(d.x * 3f / p.texture.width, d.y * 3f / p.texture.height));
                        if (painter.SetPass(1))
                            foreach (var m in meshes)
                                if (m.Key != null)
                                    Graphics.DrawMeshNow(m.Key, Matrix4x4.identity, m.Value);
                    }
                }
                p.texture.GenerateMips();
            }
            finally
            {
                RenderTexture.active = before;
            }
        }

        /// <summary>Painted textures nobody wears any more: the last few stay for a while, the rest are freed.</summary>
        static void Tidy()
        {
            var worn = new HashSet<Painted>(parts.Where(p => p != null).SelectMany(p => p.wears));
            foreach (Painted p in painted.Values)
                if (!worn.Contains(p) && !spare.Contains(p))
                    spare.Add(p);
            while (spare.Count > SparePaints || spare.Sum(p => p.texture == null ? 0L : p.texture.width * (long)p.texture.height * 16 / 3) > SpareBytes)
                Discard(spare[0]);
        }

        static void Discard(Painted p)
        {
            painted.Remove(p.key);
            spare.Remove(p);
            if (p.texture != null)
            {
                p.texture.Release();
                UnityEngine.Object.Destroy(p.texture);
            }
        }
    }

    /// <summary>On every drawn part that takes dye: whose it is and which slot it shows, so a new color finds it again.</summary>
    public class DyedPart : MonoBehaviour
    {
        public SkinnedMeshRenderer renderer;
        internal GearDyes.Look[] looks;      // by material, null = takes no dye
        public EntityAlive owner;
        internal ItemValue item;      // shown without a character (ShowItem)
        internal bool itemCosmetic;
        public string source;      // the prefab it was attached from
        public int slot;
        public bool ignoreDlc, tempCosmetics;
        internal readonly List<GearDyes.Painted> wears = new List<GearDyes.Painted>();
        float next;

        /// <summary>Unity can lose what was painted (screen mode change, graphics device reset): paint it again.</summary>
        void Update()
        {
            if (wears.Count == 0 || Time.unscaledTime < next)
                return;
            next = Time.unscaledTime + 2f;
            foreach (var w in wears)
                if (w.texture == null || !w.texture.IsCreated())
                {
                    GearDyes.Refresh(this);
                    return;
                }
        }
    }
}
