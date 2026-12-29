using System;
using System.Collections.Generic;
using System.Reflection;
using HarmonyLib;
using UnityEngine;

namespace VisibleClothing
{
    /// <summary>
    /// Helmet mods that show on the character (the armor pack's gas masks). The game draws the item in an equipment slot,
    /// never the mods installed in it. A mod (item_modifier) with an SDCS model, the same property class clothing and
    /// armor use, is drawn here along with its helmet: right after setupEquipment, through the game's own
    /// setupEquipmentSlot and Stitch, so it gets the shader swap, the per-head fit and the clean-up every other piece
    /// gets. Vanilla rebuilds the character whenever a worn item changes, installing or removing a mod included, and
    /// sends the worn items with their mods to other players, so nothing has to be kept up to date here.
    /// - Drawn only with a helmet it can be installed in: the helmet seen on the character (which a cosmetic may have
    ///   replaced) must have one of the mod's installable tags. A hidden helmet hides the mod too.
    /// - Head pieces are not drawn in first person, as in vanilla.
    /// - The mod's HairMaskType / FacialHairMaskType add to the helmet's (a gas mask hides beards).
    /// - A helmet can have a part that gives way to the mod (the ghillie hood's balaclava and goggles): its property class
    ///   VisibleClothingMasked lists the helmet mesh's vertices to drop, per sex ("male" = "35959:" + base64 bitmask,
    ///   made by tools/make_mod.py from pack.json "under_mask").
    /// </summary>
    public static class HelmetMods
    {
        public const string MaskedClass = "VisibleClothingMasked";
        const string HeadPart = "head";

        /// <summary>For the character setupEquipment is building: the drawn mod's model, or null.</summary>
        static SDCSUtils.SlotData mod;
        /// <summary>The model of the helmet drawn with it, and that model's head part once the game has loaded it.</summary>
        static SDCSUtils.SlotData helmet;
        static ItemClass helmetClass;
        static GameObject helmetPart;

        // ItemValue's installed mods: a field (V3.2) or a method (V3.3+). Delegates: with the GP-9 Gas Mask they are asked every frame
        static readonly FieldInfo modsField = typeof(ItemValue).GetField("Modifications", AccessTools.all);
        static readonly Func<ItemValue, int> modCount = (Func<ItemValue, int>)AccessTools.PropertyGetter(typeof(ItemValue), "ModificationCount")
            ?.CreateDelegate(typeof(Func<ItemValue, int>));
        static readonly Func<ItemValue, int, ItemValue> modAt = (Func<ItemValue, int, ItemValue>)AccessTools.Method(typeof(ItemValue), "GetModification", new[] { typeof(int) })
            ?.CreateDelegate(typeof(Func<ItemValue, int, ItemValue>));

        static readonly MethodInfo slotMethod = AccessTools.Method(typeof(SDCSUtils), "setupEquipmentSlot", new[]
        {
            typeof(GameObject), typeof(SDCSUtils.TransformCatalog), typeof(string[]), typeof(SDCSUtils.SlotData),
            typeof(List<Transform>), typeof(bool)
        });

        static readonly Dictionary<string, SkinCover.Mask> masked = new Dictionary<string, SkinCover.Mask>();
        static ItemClass[] maskedFor;

        /// <summary>How many mod slots the item has.</summary>
        public static int Count(ItemValue item) => modsField != null ? (modsField.GetValue(item) as ItemValue[])?.Length ?? 0 : modCount == null || modAt == null ? 0 : modCount(item);

        /// <summary>The mod in slot i, null or empty if there is none.</summary>
        public static ItemValue At(ItemValue item, int i) => modsField != null ? ((ItemValue[])modsField.GetValue(item))[i] : modAt(item, i);

        public static void Clear()
        {
            mod = helmet = null;
            helmetClass = null;
            helmetPart = null;
        }

        /// <summary>Before the character is built: which mod to draw, if any. drawn = the item the game will draw in the
        /// head slot (the helmet, or the cosmetic worn over it), null for none.</summary>
        public static void Find(EntityAlive entity, Equipment eq, ItemClass drawn)
        {
            Clear();
            ItemValue worn = eq.GetSlotItem((int)EquipmentSlots.Head);
            if (drawn?.SDCSData == null || worn == null || worn.IsEmpty())
                return;
            for (int i = 0, n = Count(worn); i < n; i++)
            {
                ItemValue iv = At(worn, i);
                if (iv == null || iv.IsEmpty() || !(iv.ItemClass is ItemClassModifier m) || m.SDCSData == null)
                    continue;
                if (!HeadPart.Equals(m.SDCSData.PartName, StringComparison.OrdinalIgnoreCase)
                    || !drawn.HasAnyTags(m.InstallableTags) || MetroMaskLink.Off(entity, iv))
                    continue;
                mod = m.SDCSData;
                helmet = drawn.SDCSData;
                helmetClass = drawn;
                return;
            }
        }

        /// <summary>setupEquipmentSlot found the model part for an item: remember the helmet's.</summary>
        public static void SlotLoaded(SDCSUtils.SlotData item, Transform part)
        {
            if (mod != null && part != null && item == helmet)
                helmetPart = part.gameObject;
        }

        /// <summary>A gear part was put on the character: drop what the mod covers, if this is the helmet.</summary>
        public static void Stitched(GameObject source, GameObject part)
        {
            if (mod == null || part == null || helmetPart == null || source != helmetPart)
                return;
            helmetPart = null;
            string sex = SDCSUtils.tmpArchetype != null && !SDCSUtils.tmpArchetype.IsMale ? "female" : "male";
            SkinCover.Mask mask = MaskFor(helmetClass, sex);
            if (mask == null)
                return;
            string what = helmetClass.GetItemName() + " (" + sex + ")";
            // the helmet's own mesh, not its child pieces (jute, cloth)
            SkinnedMeshRenderer smr = part.GetComponent<SkinnedMeshRenderer>();
            if (smr != null)
                SkinCover.Trim(smr, mask, what);
        }

        static SkinCover.Mask MaskFor(ItemClass item, string sex)
        {
            if (maskedFor != ItemClass.list)   // items were reloaded
            {
                maskedFor = ItemClass.list;
                masked.Clear();
            }
            string key = item.GetItemName() + "|" + sex;
            if (masked.TryGetValue(key, out SkinCover.Mask m))
                return m;
            if (item.Properties != null && item.Properties.Classes.TryGetValue(MaskedClass, out DynamicProperties dp)
                && dp != null && dp.Values.TryGetValue(sex, out string v))
                m = SkinCover.Parse(v, item.GetItemName(), MaskedClass, sex);
            masked[key] = m;
            return m;
        }

        /// <summary>After the worn items are on the character: draw the mod's model, if there is one.</summary>
        public static void Draw(GameObject rig, SDCSUtils.TransformCatalog bones, string[] ignoredParts, EntityAlive entity,
            bool isUI, bool ignoreDlc)
        {
            if (mod == null || rig == null || slotMethod == null || !(entity?.emodel is EModelSDCS emodel))
                return;
            if (emodel.IsFPV && !isUI)
                return;
            var part = (Transform)slotMethod.Invoke(null, new object[]
                { rig, bones, ignoredParts, mod, new List<Transform>(), ignoreDlc });
            if (part == null)
                return;   // the game logged the missing model
            SDCSUtils.Stitch(part.gameObject, rig, bones, emodel, emodel.IsFPV, isUI, null, true);
            if (mod.HairMaskType > emodel.HairMaskType)
                emodel.HairMaskType = mod.HairMaskType;
            if (mod.FacialHairMaskType > emodel.FacialHairMaskType)
                emodel.FacialHairMaskType = mod.FacialHairMaskType;
        }
    }
}
