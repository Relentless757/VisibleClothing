using System;
using System.Runtime.CompilerServices;
using HarmonyLib;
using UnityEngine;

namespace VisibleClothing
{
    /// <summary>
    /// Radiation resistance (the armor pack's gas masks). The game has the stat, ElementalDamageResist tagged "radiation"
    /// (0-100%), but only applies it to damage from outside; every radiation source it has is a buff, whose damage counts
    /// as internal and skips armor. Players with the stat now take that much less from:
    /// - buffs that deal radiation damage over time (irradiated barrels, radiation pools, the edge of the map, other mods'
    ///   radiation buffs), and
    /// - buffs that take health directly and are radiation by name: the Wasteland's fallout and radiation storm
    ///   (buffWasteland_*) and any buff named ...Radiat... . AddHealth has no damage type to go by.
    /// Damage comes in whole points, mostly 1 at a time, so the part left over after the reduction is carried to the next
    /// hit: at 75%, one hit of 1 in four lands. Nothing changes for anyone without the stat, and no vanilla item gives it.
    /// Timers (the biome hazard countdowns, the storm's build-up) are left as they are.
    /// </summary>
    public static class RadiationResist
    {
        static readonly FastTags<TagGroup.Global> Tag = FastTags<TagGroup.Global>.Parse("radiation");

        sealed class Carry
        {
            public float Left;
        }

        static readonly ConditionalWeakTable<EntityPlayer, Carry> carries = new ConditionalWeakTable<EntityPlayer, Carry>();

        /// <summary>0-100. Under 1 counts as none: armor pieces roll a random +-0.2 that has no damage type.</summary>
        static float Percent(EntityPlayer player)
        {
            float p = EffectManager.GetValue(PassiveEffects.ElementalDamageResist, null, 0f, player, null, Tag);
            return p < 1f ? 0f : Mathf.Min(p, 100f);
        }

        /// <summary>What is left of a hit of this many points.</summary>
        public static int Reduce(EntityPlayer player, int points)
        {
            if (points <= 0)
                return points;
            float percent = Percent(player);
            if (percent <= 0f)
                return points;
            Carry c = carries.GetOrCreateValue(player);
            return Split(points, percent, ref c.Left);
        }

        /// <summary>points less percent, in whole points; the fraction waits in carry (kept in 0..1).</summary>
        public static int Split(int points, float percent, ref float carry)
        {
            float left = points * (1f - percent / 100f) + carry;
            int whole = (int)Math.Floor(left + 1e-4f);
            carry = Mathf.Clamp01(left - whole);
            return whole;
        }

        public static bool IsRadiation(BuffClass buff)
        {
            if (buff == null)
                return false;
            if (buff.DamageType == EnumDamageTypes.Radiation)
                return true;
            string n = buff.Name;
            return n != null && (n.StartsWith("buffWasteland_", StringComparison.OrdinalIgnoreCase)
                                 || n.IndexOf("radiat", StringComparison.OrdinalIgnoreCase) >= 0);
        }
    }

    /// <summary>Radiation damage over time: buffs damage the player each tick with an internal damage source.</summary>
    [HarmonyPatch(typeof(EntityPlayerLocal), nameof(EntityPlayerLocal.DamageEntity))]
    public static class RadiationDamagePatch
    {
        static bool Prefix(EntityPlayerLocal __instance, DamageSource __0, ref int __1, ref int __result)
        {
            try
            {
                // from outside: the game applies the resistance itself (Equipment.CalcDamage)
                if (__1 <= 0 || __0 == null || __0.GetDamageType() != EnumDamageTypes.Radiation || __0.AffectedByArmor())
                    return true;
                __1 = RadiationResist.Reduce(__instance, __1);
                if (__1 > 0)
                    return true;
                __result = 0;   // all of this hit was resisted
                return false;
            }
            catch (Exception e)
            {
                Log.Warning("[VisibleClothing] radiation resistance failed: " + e.Message);
                return true;
            }
        }
    }

    /// <summary>Health taken directly by a radiation buff (fallout, radiation storm).</summary>
    [HarmonyPatch(typeof(MinEventActionAddHealth), nameof(MinEventActionAddHealth.Execute))]
    public static class RadiationAddHealthPatch
    {
        static bool Prefix(MinEventActionAddHealth __instance, MinEventParams __0, ref int? __state)
        {
            __state = null;
            try
            {
                if (__instance.health >= 0 || __instance.cvarRef || !(__0?.Self is EntityPlayer player)
                    || !RadiationResist.IsRadiation(__0.Buff?.BuffClass))
                    return true;
                int full = __instance.health, left = RadiationResist.Reduce(player, -full);
                if (left <= 0)
                    return false;
                if (left != -full)
                {
                    __state = full;   // one action object serves every player: put its value back afterwards
                    __instance.health = -left;
                }
            }
            catch (Exception e)
            {
                Log.Warning("[VisibleClothing] radiation resistance failed: " + e.Message);
            }
            return true;
        }

        static void Finalizer(MinEventActionAddHealth __instance, int? __state)
        {
            if (__state.HasValue)
                __instance.health = __state.Value;
        }
    }
}
