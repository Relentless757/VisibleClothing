using System;
using System.Collections.Generic;
using System.Linq;
using System.Reflection;
using HarmonyLib;
using UnityEngine;
using UnityEngine.Rendering;
using UnityEngine.Scripting;

namespace VisibleClothing
{
    /// <summary>
    /// Works with Brotteil's GP-9 Gas Mask (mod "MetroGasMask", with the author's permission): a gas mask installed in the
    /// worn helmet counts as the worn mask there. That mod asks one method, MetroMask.WornMask, for the item, and takes the
    /// switch (Activated) and the cracks in the visor (UseTimes) from it, so filters, clean air, breathing, choking, the view
    /// through the visor, cracks and the Change Filter entry all follow. Without that mod nothing here runs.
    /// - A helmet mod takes part if its item_modifier has the property MetroMask = true. The rest is XML, added only when that
    ///   mod is there (the armor pack's packs/GasMasks/pack.json, "metro_mask"): the on/off triggers, durability, repair.
    /// - With a GP-9 worn as well, the one that is switched on counts; the GP-9 if both are.
    /// - The mask is drawn on the character only while it is switched on (MaskSwitch builds the character again when that changes,
    ///   AfterSync tells the other players), and the GP-9's own model stays off that head.
    /// - In first person the hands put on this mask instead of the GP-9.
    /// - There is no room for the Reinforced Framing in a mod: the mask's quality counts as the framing's tier.
    /// </summary>
    public static class MetroMaskLink
    {
        public const string Property = "MetroMask";
        const string Mod = "MetroGasMask", Ns = "MetroGasMask.";

        /// <summary>That mod is installed and its method was found.</summary>
        public static bool Active { get; private set; }

        static bool placing;        // that mod is putting its own model on the players' heads
        // ItemValue.Quality: a field in V3.2, a property from V3.3 on
        static readonly MemberInfo quality = (MemberInfo)AccessTools.Property(typeof(ItemValue), "Quality") ?? AccessTools.Field(typeof(ItemValue), "Quality");
        static MethodInfo load;
        static FieldInfo wornPos, wornRot;

        /// <summary>When the mods start (all are loaded by then).</summary>
        public static void Init()
        {
            if (!ModManager.ModLoaded(Mod))
                return;
            var harmony = new Harmony("elisk.visibleclothing.metromask");
            Type mask = AccessTools.TypeByName(Ns + "MetroMask"), runtime = AccessTools.TypeByName(Ns + "MetroMaskRuntime"), hands = AccessTools.TypeByName(Ns + "ViewmodelPlayer");
            MethodInfo Find(Type type, string name) => type == null ? null : AccessTools.Method(type, name);
            HarmonyMethod Mine(string name) => new HarmonyMethod(typeof(MetroMaskLink), name);
            bool Patch(string what, MethodInfo m, HarmonyMethod prefix, HarmonyMethod postfix, HarmonyMethod finalizer = null)
            {
                try
                {
                    if (m == null)
                        throw new MissingMethodException("not found");
                    harmony.Patch(m, prefix: prefix, postfix: postfix, finalizer: finalizer);
                    return true;
                }
                catch (Exception e)
                {
                    Log.Warning($"[VisibleClothing] GP-9 Gas Mask (other version?): {what}: {(e.InnerException ?? e).Message}");
                    return false;
                }
            }
            // these two first: without them a mask in a helmet would get mod slots of its own, or two masks on one head
            if (!Patch("mod slots", AccessTools.Method(typeof(ItemValue), nameof(ItemValue.CalcModSlotCount), Type.EmptyTypes), null, Mine(nameof(NoSlots)))
                || !Patch("its model on the head", Find(runtime, "ScanWorn"), Mine(nameof(BeforePlacing)), null, Mine(nameof(AfterPlacing)))
                || !(Active = Patch("gas masks in helmets don't work as masks", Find(mask, "WornMask"), null, Mine(nameof(AfterWornMask)))))
                return;
            Patch("other players don't see masks going on and off", Find(runtime, "SyncLocalState"), null, Mine(nameof(AfterSync)));
            Patch("quality doesn't protect the visor", Find(mask, "FramingTier"), null, Mine(nameof(AfterFramingTier)));
            load = Find(mask, "Load");
            wornPos = runtime == null ? null : AccessTools.Field(runtime, "WornPos");
            wornRot = runtime == null ? null : AccessTools.Field(runtime, "WornRot");
            if (load != null && wornPos != null && wornRot != null && Patch("which mask was switched", Find(AccessTools.TypeByName("MinEventActionMetroMask"), "Execute"),
                    Mine(nameof(BeforeAction)), null, Mine(nameof(AfterAction))))
                Patch("the hands show the GP-9", Find(hands, "Init"), null, Mine(nameof(AfterHands)));
            Log.Out("[VisibleClothing] gas masks in helmets work with the GP-9 Gas Mask's filters");
        }

        public static bool Is(ItemClass item) =>
            item is ItemClassModifier && item.Properties != null && item.Properties.Values.TryGetValue(Property, out string v) && v.EqualsCaseInsensitive("true");

        /// <summary>The gas mask in the worn helmet, or null.</summary>
        public static ItemValue Worn(EntityAlive entity)
        {
            Equipment eq = entity != null ? entity.equipment : null;
            ItemValue helmet = eq?.GetSlotItem((int)EquipmentSlots.Head);
            if (helmet == null || helmet.IsEmpty())
                return null;
            for (int i = 0, n = HelmetMods.Count(helmet); i < n; i++)
            {
                ItemValue mod = HelmetMods.At(helmet, i);
                if (mod != null && !mod.IsEmpty() && Is(mod.ItemClass))
                    return mod;
            }
            return null;
        }

        /// <summary>In the helmet but not on the face: switched off, or a GP-9 is on. (Only players have the switch.)</summary>
        public static bool Off(EntityAlive entity, ItemValue mod) => Active && entity is EntityPlayer && Is(mod.ItemClass) && !Shown(entity, mod);

        internal static bool Shown(EntityAlive entity, ItemValue mask) => mask != null && mask.Activated && Gp9(entity)?.Activated != true;

        /// <summary>A GP-9 is worn and switched on.</summary>
        public static bool Gp9On(EntityAlive entity) => Active && entity is EntityPlayer && Gp9(entity)?.Activated == true;

        /// <summary>What the body depends on: our mask on the face, or (only for a helmet with a visor) a GP-9.</summary>
        internal static int Face(EntityAlive entity, bool visor) => Shown(entity, Worn(entity)) ? 1 : visor && Gp9On(entity) ? 2 : 0;

        static ItemValue Gp9(EntityAlive entity)
        {
            for (int i = 0, n = entity.equipment.GetSlotCount(); i < n; i++)
            {
                ItemValue item = entity.equipment.GetSlotItem(i);
                if (IsGp9(item))
                    return item;
            }
            return null;
        }

        static bool IsGp9(ItemValue item) => item?.ItemClass?.HasAnyTags(WearsGasMask.Tag) == true;

        static void AfterWornMask(EntityAlive __0, ref int __1, ref ItemValue __result)
        {
            if (placing || __result != null && __result.Activated)
                return;
            ItemValue mask = Worn(__0);
            if (mask == null || __result != null && !mask.Activated)
                return;
            __result = mask;
            __1 = (int)EquipmentSlots.Head;
        }

        static int lastState;

        /// <summary>
        /// Twice a second for the local player. The radial menu only marks the player's stats as changed, which don't carry worn items
        /// (V3.5): other players would go on seeing the mask as it was when something was last put on or taken off.
        /// </summary>
        static void AfterSync()
        {
            EntityPlayerLocal player = GameManager.Instance?.World?.GetPrimaryPlayer();
            if (player == null)
                return;
            ItemValue mask = Worn(player), gp9 = Gp9(player);
            // both decide what is on the face; a GP-9 alone matters for a helmet whose visor goes up
            bool visor = mask == null && gp9 != null && HelmetMods.HasVisor(SetupEquipmentPatch.DrawnArmor(player.equipment, (int)EquipmentSlots.Head, false, false));
            int state = mask == null && !visor ? 0 : (mask?.Activated == true ? 1 : 0) + (gp9?.Activated == true ? 2 : 0);
            if (state != lastState)
                player.bPlayerEquipmentChanged = true;
            lastState = state;
        }

        static void AfterFramingTier(ItemValue __0, ref int __result)
        {
            if (__0 != null && Is(__0.ItemClass))
                __result = Mathf.Clamp(Convert.ToInt32(quality is PropertyInfo p ? p.GetValue(__0, null) : ((FieldInfo)quality).GetValue(__0)), 1, 6);
        }

        static void NoSlots(ItemValue __instance, ref int __result)
        {
            if (__result > 0 && Is(__instance.ItemClass))
                __result = 0;
        }

        static void BeforePlacing() => placing = true;

        static void AfterPlacing() => placing = false;

        // ---- on the character

        /// <summary>A player's third-person body was built: build it again once its mask is switched.</summary>
        public static void Watch(GameObject rig, EntityAlive entity, bool isUI)
        {
            if (!Active || isUI || rig == null || !(entity is EntityPlayer) || !(entity.emodel is EModelSDCS model) || model.IsFPV)
                return;
            bool visor = HelmetMods.Visor, any = visor || Worn(entity) != null;
            if (!rig.TryGetComponent(out MaskSwitch s))
            {
                if (!any)
                    return;
                s = rig.AddComponent<MaskSwitch>();
            }
            s.enabled = any;
            s.entity = entity;
            s.visor = visor;
            s.face = Face(entity, visor);
        }

        // ---- in the hands

        static ItemValue used;      // the item whose switch is being used; the game's own note of it is overwritten when the mask's buff is added

        static void BeforeAction(MinEventParams __0) => used = __0?.ItemValue;

        static void AfterAction() => used = null;

        static void AfterHands(MonoBehaviour __instance, EntityPlayerLocal __0, string __1)
        {
            try
            {
                if (__instance == null || __0 == null)
                    return;
                ItemValue mask = Worn(__0), gp9 = Gp9(__0);
                // the switch that was just used says which mask it is; a filter goes into the one that counts as worn
                bool ours = mask != null && (used == mask || !IsGp9(used) && (gp9 == null || !gp9.Activated && mask.Activated));
                if (ours)
                    Swap(__instance.gameObject, __0, mask.ItemClass.SDCSData, __1 != null && __1.StartsWith("reload"));
            }
            catch (Exception e)
            {
                Log.Warning("[VisibleClothing] the hands show the GP-9: " + (e.InnerException ?? e).Message);
            }
        }

        /// <summary>
        /// Shows our mask in place of the GP-9 in the hands. Both of that mod's models, in the hands and on the head, hang the
        /// mask on a bone with the same axes ("root", "Bip01_Head1"; the one in the hands is larger), and the one on the head says
        /// where that bone is from the head. Ours is modeled on the head as well, so the two fit together without tuning.
        /// While a filter is changed, the GP-9's filter stays: that is the item in the hand.
        /// </summary>
        static void Swap(GameObject hands, EntityPlayerLocal player, SDCSUtils.SlotData slot, bool filterChange)
        {
            Transform root = Named(hands, "root");
            var gp9 = hands.GetComponentsInChildren<SkinnedMeshRenderer>(true);
            var worn = (GameObject)load.MakeGenericMethod(typeof(GameObject)).Invoke(null, new object[] { "MetroGasMaskWorn", true });
            Transform head1 = worn == null ? null : Named(worn, "ValveBiped.Bip01_Head1");
            if (slot == null || root == null || head1 == null || gp9.Length == 0 || !(player.emodel is EModelSDCS model))
                return;
            GameObject asset;
            Archetype before = SDCSUtils.tmpArchetype;
            try
            {
                SDCSUtils.tmpArchetype = model.Archetype;
                asset = DataLoader.LoadAsset<GameObject>(SDCSUtils.GetPathForSlotData(slot));
            }
            finally
            {
                SDCSUtils.tmpArchetype = before;
            }
            Transform part = asset == null ? null : SDCSUtils.getClothingPartWithName(asset, slot.PartName);
            if (part == null)
                return;
            GameShader.Convert(part.gameObject);
            Transform up = root.Find("up"), up1 = head1.Find("up");
            float size = up != null && up1 != null && up1.localPosition.sqrMagnitude > 0f ? up.localPosition.magnitude / up1.localPosition.magnitude : 1f;
            bool any = false;
            foreach (var r in part.GetComponentsInChildren<SkinnedMeshRenderer>(true))
            {
                int h = Array.FindIndex(r.bones, b => b != null && b.name == "Head");
                if (r.sharedMesh == null || h < 0)
                    continue;
                Matrix4x4 bone = asset.transform.worldToLocalMatrix * r.bones[h].localToWorldMatrix;
                // that mod sets its model down at the head bone, facing where the character faces
                Matrix4x4 placed = Matrix4x4.TRS((Vector3)bone.GetColumn(3) + (Vector3)wornPos.GetValue(null), Quaternion.Euler((Vector3)wornRot.GetValue(null)), Vector3.one);
                Matrix4x4 at = Matrix4x4.Scale(Vector3.one * size) * (placed * worn.transform.worldToLocalMatrix * head1.localToWorldMatrix).inverse * bone * r.sharedMesh.bindposes[h];
                var go = new GameObject("VC_" + r.name) { layer = gp9[0].gameObject.layer };
                go.transform.SetParent(root, false);
                go.transform.localPosition = at.GetColumn(3);
                go.transform.localRotation = at.rotation;
                go.transform.localScale = at.lossyScale;
                go.AddComponent<MeshFilter>().sharedMesh = r.sharedMesh;
                var mr = go.AddComponent<MeshRenderer>();
                mr.sharedMaterials = r.sharedMaterials;
                mr.shadowCastingMode = ShadowCastingMode.Off;
                any = true;
            }
            if (!any)
                return;
            foreach (var r in gp9)
            {
                Mesh filter = filterChange ? FilterOf(r) : null;
                if (filter != null)
                    r.sharedMesh = filter;
                else
                    r.enabled = false;
            }
        }

        static readonly Dictionary<Mesh, Mesh> filters = new Dictionary<Mesh, Mesh>();

        /// <summary>The model without anything but its filter (the triangles on the bone "filtr"), made once; null if it has none.</summary>
        static Mesh FilterOf(SkinnedMeshRenderer r)
        {
            Mesh whole = r.sharedMesh;
            int bone = Array.FindIndex(r.bones, b => b != null && b.name == "filtr");
            if (whole == null || bone < 0 || !whole.isReadable)
                return null;
            if (filters.TryGetValue(whole, out Mesh filter) && filter != null)
                return filter;
            BoneWeight[] w = whole.boneWeights;
            filter = UnityEngine.Object.Instantiate(whole);
            filter.name = "VC_" + whole.name + "_filter";
            for (int s = 0; s < whole.subMeshCount; s++)
            {
                int[] t = whole.GetTriangles(s);
                var keep = new List<int>();
                for (int i = 0; i + 2 < t.Length; i += 3)
                    if (w[t[i]].boneIndex0 == bone && w[t[i + 1]].boneIndex0 == bone && w[t[i + 2]].boneIndex0 == bone)
                        keep.AddRange(new[] { t[i], t[i + 1], t[i + 2] });
                filter.SetTriangles(keep, s, false);
            }
            return filters[whole] = filter;
        }

        static Transform Named(GameObject g, string name) => g.GetComponentsInChildren<Transform>(true).FirstOrDefault(t => t.name == name);
    }

    /// <summary>On a player's third-person body: builds it again when the gas mask in the helmet, or a GP-9 under a helmet with
    /// a visor, was switched on or off.</summary>
    public class MaskSwitch : MonoBehaviour
    {
        public EntityAlive entity;
        public bool visor;
        public int face;
        float next;

        void Update()
        {
            if (Time.time < next)
                return;
            next = Time.time + 0.25f;
            if (entity == null || entity.IsDead() || !(entity.emodel is EModelSDCS model) || model.IsFPV)
                return;
            if (MetroMaskLink.Face(entity, visor) == face)
                return;
            next = Time.time + 1f;      // the game doesn't build a body that is switched off: ask again later
            model.UpdateEquipment();
        }
    }
}

/// <summary>
/// Requirement for XML, like WornItems with tags="metroMask": a GP-9 is worn, or a gas mask in the helmet.
/// &lt;requirement name="WearsGasMask, VisibleClothing"/&gt;
/// </summary>
[Preserve]
public class WearsGasMask : RequirementBase
{
    public static readonly FastTags<TagGroup.Global> Tag = FastTags<TagGroup.Global>.Parse("metroMask");

    public override bool IsValid(MinEventParams _params)
    {
        if (!base.IsValid(_params))
            return false;
        EntityAlive self = _params.Self;
        bool worn = VisibleClothing.MetroMaskLink.Worn(self) != null;
        if (!worn && self != null && self.equipment != null)
            for (int i = 0, n = self.equipment.GetSlotCount(); i < n && !worn; i++)
                worn = self.equipment.GetSlotItem(i)?.ItemClass?.HasAnyTags(Tag) == true;
        return worn != invert;
    }
}
