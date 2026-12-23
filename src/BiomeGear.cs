using System;
using System.Collections.Generic;
using System.Linq;
using System.Reflection;
using Audio;
using HarmonyLib;
using InControl;
using UnityEngine;

namespace VisibleClothing
{
    /// <summary>
    /// Biome gear you can see. The game's four gear slots (Smoke, Desert, Snow, Radiation Gear) hold items without a model.
    /// A pack can give one a whole outfit: an SDCS class (the body, which the game draws by itself for any worn item that has
    /// one) and a VisibleClothingGear class with the other pieces ("head", "hands", "feet"), drawn here right after it.
    /// All four can be worn at once, so a gear shows only when the player asks for it: right-click its slot on the character
    /// screen; showing one hides the others. While one shows, armor and clothing aren't drawn (their stats stay).
    /// - The choice is a flag in the worn item's metadata. The game already saves worn items and sends them to the other
    ///   players, metadata included, so there is nothing else to store or sync.
    /// - The cosmetics window previews armor, so gear doesn't show there.
    /// - Only items with the VisibleClothingGear class are managed; a gear item another mod gives a model is left alone.
    /// </summary>
    public static class BiomeGear
    {
        public const string PropertyClass = "VisibleClothingGear", ShownKey = "vcGearShown";
        public const int FirstSlot = (int)EquipmentSlots.BiomeBadge, LastSlot = (int)EquipmentSlots.BiomeBadge4;
        const string ClothColliders = "cloth_colliders", HidesAttached = "hides_attached";
        const int BackpackSlot = 12;       // EquipmentSlots.Backpack, 3.3 and later (3.2 has no such slot)
        static readonly string[] PartNames = { "head", "hands", "feet" };              // the names in the XML class
        static readonly string[] PartTransforms = { "head", "handsVC", "feetVC" };     // the parts in the prefabs

        public sealed class Gear
        {
            public SDCSUtils.SlotData body;
            public readonly List<SDCSUtils.SlotData> parts = new List<SDCSUtils.SlotData>();
            public HashSet<string> colliders;     // bones whose capsules push the outfit's cloth; null = all, as in vanilla
            public string[] hides;                // the gear has something big on its back: see GearHidesAttached
        }

        static ItemClass[] indexedList;
        static readonly Dictionary<ItemClass, Gear> gears = new Dictionary<ItemClass, Gear>();

        /// <summary>The gear shown on the character setupEquipment is building, or null.</summary>
        public static Gear Current;

        public static bool IsGearSlot(int slot) => slot >= FirstSlot && slot <= LastSlot;

        /// <summary>The item's outfit, or null if it has none (parsed once per loaded item list).</summary>
        public static Gear Of(ItemClass item)
        {
            if (item?.SDCSData == null || item.Properties == null)
                return null;
            if (indexedList != ItemClass.list)
            {
                indexedList = ItemClass.list;
                gears.Clear();
            }
            if (gears.TryGetValue(item, out Gear g))
                return g;
            if (item.Properties.Classes.TryGetValue(PropertyClass, out DynamicProperties dp) && dp != null)
            {
                g = new Gear { body = item.SDCSData };
                for (int i = 0; i < PartNames.Length; i++)
                    if (dp.Values.TryGetValue(PartNames[i], out string prefab) && !string.IsNullOrEmpty(prefab))
                        g.parts.Add(new SDCSUtils.SlotData
                        {
                            PrefabName = prefab,
                            PartName = PartTransforms[i],
                            BaseToTurnOff = "",       // the body's Excludes covers the whole character
                            HairMaskType = item.SDCSData.HairMaskType,
                            FacialHairMaskType = item.SDCSData.FacialHairMaskType,
                        });
                if (dp.Values.TryGetValue(ClothColliders, out string bones) && !string.IsNullOrEmpty(bones))
                    g.colliders = new HashSet<string>(bones.Split(',').Select(b => b.Trim()));
                if (dp.Values.TryGetValue(HidesAttached, out string names) && !string.IsNullOrEmpty(names))
                    g.hides = names.Split(',').Select(n => n.Trim()).Where(n => n.Length > 0).ToArray();
            }
            gears[item] = g;
            return g;
        }

        static bool Flagged(ItemValue iv) =>
            iv != null && !iv.IsEmpty() && iv.TryGetMetadata(ShownKey, out int on) && on != 0;

        /// <summary>The slot whose gear shows, or -1. A second flagged piece (put on later, flag and all) doesn't count.</summary>
        public static int ShownSlot(Equipment eq)
        {
            if (eq == null)
                return -1;
            for (int i = FirstSlot; i <= LastSlot && i < eq.GetSlotCount(); i++)
            {
                ItemValue iv = eq.GetSlotItem(i);
                if (Flagged(iv) && Of(iv.ItemClass) != null)
                    return i;
            }
            return -1;
        }

        /// <summary>Show the gear in this slot (hiding any other), or hide it if it is the one showing. The local player's
        /// own equipment only: the game sends the change on like any other.</summary>
        public static bool Toggle(Equipment eq, int slot)
        {
            bool show = ShownSlot(eq) != slot;
            for (int i = FirstSlot; i <= LastSlot && i < eq.GetSlotCount(); i++)
            {
                ItemValue iv = eq.GetSlotItem(i);
                if (iv == null || iv.IsEmpty())
                    continue;
                if (show && i == slot)
                    iv.SetMetadata(ShownKey, 1);
                else if (iv.Metadata != null && iv.Metadata.Remove(ShownKey) && iv.Metadata.Count == 0)
                    iv.Metadata = null;
            }
            if (eq.m_entity != null)
                eq.m_entity.bPlayerEquipmentChanged = true;
            return show;
        }

        /// <summary>Which slots setupEquipment must read as empty: every managed gear but the one shown and, with one shown,
        /// all armor and clothing. Sets Current.</summary>
        public static int Suppress(Equipment eq, bool cosmeticsPreview)
        {
            Current = null;
            int shown = cosmeticsPreview ? -1 : ShownSlot(eq), mask = 0;
            for (int i = FirstSlot; i <= LastSlot && i < eq.GetSlotCount(); i++)
            {
                Gear g = Of(eq.GetSlotItem(i)?.ItemClass);
                if (g == null)
                    continue;
                if (i == shown)
                    Current = g;
                else
                    mask |= 1 << i;
            }
            if (Current != null)
                for (int k = 0; k < 4; k++)
                    mask |= 1 << ((int)EquipmentSlots.Head + k) | 1 << ((int)EquipmentSlots.ClothingHead + k);
            if (Current?.hides != null && eq.GetSlotCount() > BackpackSlot)
                mask |= 1 << BackpackSlot;      // a worn backpack some mod gave a model
            return mask;
        }

        static readonly MethodInfo slotMethod = AccessTools.Method(typeof(SDCSUtils), "setupEquipmentSlot", new[]
        {
            typeof(GameObject), typeof(SDCSUtils.TransformCatalog), typeof(string[]), typeof(SDCSUtils.SlotData),
            typeof(List<Transform>), typeof(bool)
        });

        /// <summary>After the game drew the shown gear's body: its other pieces.</summary>
        public static void Draw(GameObject rig, SDCSUtils.TransformCatalog bones, string[] ignoredParts, EntityAlive entity,
            bool isUI, bool ignoreDlc)
        {
            if (Current == null || rig == null || slotMethod == null || !(entity?.emodel is EModelSDCS emodel))
                return;
            if (!SkinCover.Drawn.Contains(Current.body))
                return;   // the bundle is missing: the game logged it, and a lone hood would look odder than nothing
            foreach (SDCSUtils.SlotData part in Current.parts)
            {
                if (part.PartName == "head" && emodel.IsFPV && !isUI)
                    continue;   // not in first person, as in vanilla
                var t = (Transform)slotMethod.Invoke(null, new object[]
                    { rig, bones, ignoredParts, part, new List<Transform>(), ignoreDlc });
                if (t != null)
                    SDCSUtils.Stitch(t.gameObject, rig, bones, emodel, emodel.IsFPV, isUI, null, true);
            }
            emodel.HairMaskType = Current.body.HairMaskType;       // the game takes these from the head slot only
            emodel.FacialHairMaskType = Current.body.FacialHairMaskType;
        }

        /// <summary>The game wires a cloth to every capsule on the character's body. The chest's is wider than a coat, so a
        /// cape would stand off it: keep the ones the pack names.</summary>
        public static void FilterColliders(GameObject part)
        {
            if (Current?.colliders == null || part == null)
                return;
            foreach (Cloth c in part.GetComponentsInChildren<Cloth>(true))
                c.capsuleColliders = c.capsuleColliders.Where(x => x != null && Current.colliders.Contains(x.name)).ToArray();
        }
    }

    /// <summary>
    /// The player's own third-person body can be on screen in first person: mods that show your legs (FPV Legs) draw it with
    /// the head hidden, the arms shrunk away and the spine bent out of view. A cape or bulky shoulders then hang in front of
    /// the camera (a cape most of all: Unity's cloth keeps the shape of the animation's bent spine). While the player looks
    /// through their own eyes this leaves out the shoulders (what the pack marks for first person by vertex color r, as far
    /// as it is up there) and capes; the skirt and what hangs on the belt stay, over the legs. Without such a mod the game doesn't draw this body in first person, and nothing changes.
    /// </summary>
    public class GearFirstPerson : MonoBehaviour
    {
        const float Upper = 1.2f;     // m, bind pose: marked parts above this go; a cloth piece that hangs from above it is a cape
        internal const byte Whole = 254;       // the mark of a piece that goes entirely, its end below Upper too (tools/pack_unity.py whole_pieces)

        EntityPlayerLocal player;
        readonly List<SkinnedMeshRenderer> bodies = new List<SkinnedMeshRenderer>(), capes = new List<SkinnedMeshRenderer>();
        readonly List<Mesh> full = new List<Mesh>(), cut = new List<Mesh>();
        bool hidden;

        public static void Attach(GameObject part, EntityPlayerLocal player)
        {
            if (part == null || player == null || part.GetComponent<GearFirstPerson>() != null)
                return;
            var g = part.AddComponent<GearFirstPerson>();
            g.player = player;
            foreach (var smr in part.GetComponentsInChildren<SkinnedMeshRenderer>(true))
            {
                if (smr.sharedMesh == null)
                    continue;
                if (smr.GetComponent<Cloth>() == null)
                {
                    g.bodies.Add(smr);
                    g.full.Add(smr.sharedMesh);
                    g.cut.Add(null);
                }
                else if (smr.sharedMesh.bounds.max.y > Upper)
                    g.capes.Add(smr);
            }
        }

        bool OwnEyes() => player != null && player.bFirstPersonView && !player.IsDead() && player.IsCameraAttachedToPlayerOrScope();

        void LateUpdate()
        {
            bool now = OwnEyes();
            if (now != hidden)
                Show(!now);
            else if (hidden)
                foreach (SkinnedMeshRenderer cape in capes)     // the game switches every renderer on again, e.g. after spectating
                    if (cape != null && cape.enabled)
                        cape.enabled = false;
        }

        void Show(bool all)
        {
            hidden = !all;
            for (int i = 0; i < bodies.Count; i++)
            {
                SkinnedMeshRenderer smr = bodies[i];
                if (smr == null)
                    continue;
                if (all)
                {
                    if (cut[i] != null && smr.sharedMesh == cut[i])
                        smr.sharedMesh = full[i];
                    continue;
                }
                if (cut[i] == null && (cut[i] = Cut(full[i])) == null)
                    continue;                                               // no marks on this one
                smr.sharedMesh = cut[i];
            }
            foreach (SkinnedMeshRenderer cape in capes)
                if (cape != null)
                    cape.enabled = all;
        }

        /// <summary>A copy without the triangles that touch a marked vertex above Upper or a Whole one; null if there are none.</summary>
        static Mesh Cut(Mesh m)
        {
            Color32[] mark = m.colors32;
            Vector3[] v = m.vertices;
            if (mark.Length != v.Length || v.Length == 0)
                return null;
            var gone = new bool[v.Length];
            bool any = false;
            for (int i = 0; i < v.Length; i++)
                any |= gone[i] = mark[i].r == Whole || mark[i].r > 0 && v[i].y > Upper;
            if (!any)
                return null;
            Mesh copy = Instantiate(m);
            for (int s = 0; s < m.subMeshCount; s++)
            {
                int[] t = m.GetTriangles(s);
                int n = 0;
                for (int i = 0; i + 2 < t.Length; i += 3)
                {
                    if (gone[t[i]] || gone[t[i + 1]] || gone[t[i + 2]])
                        continue;
                    t[n++] = t[i];
                    t[n++] = t[i + 1];
                    t[n++] = t[i + 2];
                }
                Array.Resize(ref t, n);
                copy.SetTriangles(t, s, false);
            }
            return copy;
        }

        void OnDestroy()
        {
            foreach (Mesh m in cut)
                if (m != null)
                    Destroy(m);
        }
    }

    /// <summary>
    /// A gear with an air tank on its back leaves no room for a worn backpack. RE Inventory hangs its pack on the player as
    /// an object of its own ("tempPrefab_gridBackpackT2"), not as equipment the game draws. While the gear shows, objects
    /// under the player whose names start as the pack's "hides_attached" says aren't rendered. They stay where they are,
    /// with everything on them running, and are drawn again as soon as the gear is hidden or taken off. Only
    /// forceRenderingOff is used, so it doesn't fight mods that switch renderers or shadows. For every player on screen.
    /// </summary>
    public class GearHidesAttached : MonoBehaviour
    {
        const float Every = 0.2f;      // s between looks: a pack put on meanwhile disappears that soon (another player's within a second)
        const string BodyPart = "bodyVC";       // one per character is enough: the outfit's body, not its head, gloves, boots
        const int DeepEvery = 5;       // every fifth look goes through the whole skeleton (where a new pack starts out)

        // the newest one per player: when the character is rebuilt, the old part goes after the new one is there
        static readonly Dictionary<Transform, GearHidesAttached> active = new Dictionary<Transform, GearHidesAttached>();

        Transform root;
        string[] names;
        readonly List<Renderer> off = new List<Renderer>();
        float next;
        int looks;

        public static void Attach(GameObject part, Entity entity)
        {
            string[] names = BiomeGear.Current?.hides;
            if (part == null || part.name != BodyPart || names == null || entity?.RootTransform == null
                || part.GetComponent<GearHidesAttached>() != null)
                return;
            var h = part.AddComponent<GearHidesAttached>();
            h.root = entity.RootTransform;
            h.names = names;
        }

        void OnEnable()                    // back in third person: look before the first picture
        {
            next = 0f;
            looks = 0;
        }

        void LateUpdate()
        {
            if (root == null || Time.time < next)
                return;
            next = Time.time + Every;
            if (active.TryGetValue(root, out GearHidesAttached other) && other != this)
            {
                off.AddRange(other.off);           // hidden by the part this one replaces: ours to bring back
                other.off.Clear();
            }
            active[root] = this;
            off.RemoveAll(r => r == null);
            Look(root, looks++ % DeepEvery == 0);
        }

        void Look(Transform t, bool deep)
        {
            for (int i = 0; i < t.childCount; i++)
            {
                Transform c = t.GetChild(i);
                if (Matches(c.name))
                    Hide(c);
                else if (deep && c != transform)
                    Look(c, true);
            }
        }

        bool Matches(string name)
        {
            foreach (string n in names)
                if (name.StartsWith(n, StringComparison.OrdinalIgnoreCase))
                    return true;
            return false;
        }

        void Hide(Transform model)
        {
            foreach (Renderer r in model.GetComponentsInChildren<Renderer>(true))
                if (!r.forceRenderingOff)
                {
                    r.forceRenderingOff = true;
                    off.Add(r);
                }
        }

        void OnDestroy()
        {
            // not ReferenceEquals(root, null) only: a destroyed player's transform still is the key
            if (ReferenceEquals(root, null) || !active.TryGetValue(root, out GearHidesAttached now) || now != this)
                return;                            // never looked, or another part took over
            active.Remove(root);
            foreach (Renderer r in off)
                if (r != null)
                    r.forceRenderingOff = false;
        }
    }

    /// <summary>
    /// Hard pieces that hang on an outfit (spare filters on a belt) and swing. Each is skinned to its own bone
    /// "VCS&lt;largest angle&gt;_&lt;item&gt;" (tools/from_fitting_blend.py swing_bone): it sits where the piece hangs from, +Y points to
    /// the piece's middle, +Z out of the body, and its child "&lt;name&gt;_tip" sits at the middle. The game copies the bones into
    /// the character's skeleton (SDCSUtils.MatchRigs) and removes them on the next re-equip. Each piece is a pendulum in world
    /// space after the animation: gravity, a weak pull to its rest pose, never into the coat, at most its largest angle. A
    /// piece with a small angle (clipped on) only wobbles: a stiff spring, no gravity. tools/gear_motion.py has the same
    /// code for the previews. Off in first person and in the inventory preview, out of sight and far away (the coat's hinges below work in the
    /// inventory preview and at any distance, or the legs would come through the coat there).
    ///
    /// The front of a long coat has a bone per leg too, "VCP&lt;thigh, mm&gt;&lt;L or R&gt;&lt;wide, mm&gt;_&lt;item&gt;" (panel_bones): hinged at the belt, +Y
    /// down to the hem, +Z ahead. It turns up just as far as the raised thigh needs (Lift), and the coat's cloth moves from
    /// there. Skinned to the thigh itself, a coat is squeezed between belt and leg in every crouch and its pockets crumple.
    /// </summary>
    public static class GearSwings
    {
        public const string Prefix = "VCS", PanelPrefix = "VCP";

        static bool IsSwing(string name) => name.Length > 6 && name.StartsWith(Prefix) && name[5] == '_'
            && char.IsDigit(name[3]) && char.IsDigit(name[4]) && !name.EndsWith("_tip");

        static bool IsPanel(string name) => name.Length > 10 && name.StartsWith(PanelPrefix) && name[9] == '_' && (name[6] == 'L' || name[6] == 'R')
            && Number(name, 3, 3) > 0 && Number(name, 7, 2) >= 0 && !name.EndsWith("_tip");

        /// <summary>The number in these places of a name, -1 if something else is there.</summary>
        static int Number(string s, int at, int digits)
        {
            int n = 0;
            for (int i = at; i < at + digits; i++)
            {
                if (s[i] < '0' || s[i] > '9')
                    return -1;
                n = n * 10 + (s[i] - '0');
            }
            return n;
        }

        /// <summary>preview: the inventory's character preview. Only the coat's fronts move there, and the straps in front of them.</summary>
        public static void Attach(GameObject part, bool preview)
        {
            if (part == null)
                return;
            foreach (var smr in part.GetComponentsInChildren<SkinnedMeshRenderer>(true))
            {
                GearSwingRig rig = null;
                foreach (Transform b in smr.bones)
                {
                    bool panel = b != null && IsPanel(b.name);
                    if (b == null || !panel && (!IsSwing(b.name) || preview && !IsPanel(b.parent.name)))
                        continue;
                    if (rig == null)
                    {
                        Transform root = b;
                        while (root.parent != null && root.name != "Origin")
                            root = root.parent;
                        rig = root.gameObject.GetComponent<GearSwingRig>();
                        if (rig == null)   // Unity's null, not ??: a missing component can be a "fake null" object
                            rig = root.gameObject.AddComponent<GearSwingRig>();
                        rig.AddRenderer(smr);
                        rig.still = preview;
                    }
                    if (panel)
                        rig.AddPanel(b, b.name[6] == 'L', Number(b.name, 3, 3) * 0.001f, Number(b.name, 7, 2) * 0.001f);
                    else
                        rig.Add(b, (b.name[3] - '0') * 10 + (b.name[4] - '0'), IsPanel(b.parent.name));
                }
            }
        }
    }

    public class GearSwingRig : MonoBehaviour
    {
        // 1/s^2 and 1/s. A filter hangs about 6 cm below its ring: gravity / length is about 170, so it swings about twice a
        // second and settles in a second or two. The drag is on the move relative to the belt (friction at the ring); AirDrag,
        // on the move through the world, makes the filters trail a little at a run. The meter is on a clip: 6 Hz, a wobble.
        const float FreePull = 40f, FreeDrag = 2.2f, ClipPull = 1600f, ClipDrag = 12f, AirDrag = 0.35f, FreeAngle = 30f;
        const float Inward = 0.01f, MaxStep = 1f / 240f, MaxDelta = 0.1f, MaxDistance = 40f;

        class Swing
        {
            public Transform t, tipT;
            public Quaternion rest;
            public float maxAngle;
            public Vector3 tip, vel, lastOrigin;
            public bool live;
            public Transform hips;          // only for a strap in front of a coat's front: its ring at the belt, in the hips' space
            public Vector3 ring, at;
        }

        class Panel
        {
            public Transform t, tip, hip, knee;
            public Vector3 at;
            public Quaternion rest;
            public float thigh, wide;
        }

        readonly List<Swing> swings = new List<Swing>();
        readonly List<Panel> panels = new List<Panel>();
        readonly List<Renderer> renderers = new List<Renderer>();
        bool resting, panelsResting;
        public bool still;                 // the inventory's character preview: nothing swings

        public void AddRenderer(Renderer r)
        {
            if (r != null && !renderers.Contains(r))
                renderers.Add(r);
        }

        /// <summary>A piece that hangs and swings. onCoat: a strap in front of a coat's front, a child of that front's hinge.</summary>
        public void Add(Transform b, float maxAngle, bool onCoat)
        {
            foreach (Swing s in swings)
                if (s.t == b)
                    return;
            var n = new Swing { t = b, tipT = b.Find(b.name + "_tip"), rest = b.localRotation, maxAngle = maxAngle, at = b.localPosition };
            if (onCoat && n.tipT != null && b.parent.parent != null)
            {
                n.hips = b.parent.parent;
                n.ring = b.parent.localPosition + b.parent.localRotation * b.localPosition;      // the hinge is at rest: its bones were copied just now
            }
            swings.Add(n);
        }

        /// <summary>Rest pose for this frame. A strap in front of a coat's front keeps its top end on its ring at the belt, which stays with the
        /// hips, and points to where it lies on the front now. Moving along with the front as a whole, it would come off the belt.</summary>
        static void Place(Swing s)
        {
            s.t.localRotation = s.rest;            // the animation never touches these bones
            if (s.hips == null)
                return;
            s.t.localPosition = s.at;
            Vector3 onCoat = s.tipT.position, ring = s.hips.TransformPoint(s.ring);
            s.t.position = ring;
            s.t.rotation = Quaternion.FromToRotation(s.t.up, onCoat - ring) * s.t.rotation;
        }

        /// <summary>The front of a coat over one leg. thigh: how thick the leg is, trousers included, from its middle to its front (m); wide: how much
        /// further out to the side the coat sits when it lies on the leg (m).</summary>
        public void AddPanel(Transform b, bool left, float thigh, float wide)
        {
            foreach (Panel p in panels)
                if (p.t == b)
                    return;
            string side = left ? "Left" : "Right";
            Transform hip = b.parent != null ? b.parent.Find(side + "UpLeg") : null, knee = hip != null ? hip.Find(side + "Leg") : null, tip = b.Find(b.name + "_tip");
            if (knee != null && tip != null)
                panels.Add(new Panel { t = b, tip = tip, hip = hip, knee = knee, at = b.localPosition, rest = b.localRotation, thigh = thigh, wide = left ? wide : -wide });
        }

        /// <summary>Turns the front of the coat up about its hinge at the belt until its hem clears the thigh. In a deep crouch the thigh is above the
        /// hinge itself: then the hinge rises with it. The front goes to the side with the leg, at most 45 degrees; while the leg is out less than 11
        /// degrees it only goes ahead, so a coat stays closed on someone who stands. No jumps in any pose a leg can take; a leg that hangs or goes
        /// back leaves the coat hanging. tools/gear_motion.py panel_lift has the same steps.</summary>
        static void Lift(Panel p)
        {
            p.t.localPosition = p.at;              // the animation never touches these bones
            p.t.localRotation = p.rest;
            Vector3 o = p.t.position, down = p.t.up, ahead = p.t.forward, left = Vector3.Cross(down, ahead);
            Vector3 leg = (p.knee.position - p.hip.position).normalized, fromHip = o - p.hip.position;
            float len = (p.tip.position - o).magnitude, below = Vector3.Dot(leg, down);
            if (len < 0.02f)
                return;
            float aside = Mathf.SmoothStep(0f, 1f, Mathf.InverseLerp(0.19f, 0.38f, Mathf.Acos(Mathf.Clamp(below, -1f, 1f))));     // 11 to 22 degrees out
            float turn = aside * Mathf.Clamp(Mathf.Atan2(Vector3.Dot(leg, left), Vector3.Dot(leg, ahead)), -Mathf.PI / 4f, Mathf.PI / 4f);
            Vector3 to = ahead * Mathf.Cos(turn) + left * Mathf.Sin(turn);
            float a = Mathf.Atan2(Vector3.Dot(leg, to), below), cos = Mathf.Cos(a), sin = Mathf.Sin(a);       // a: how far the leg is up
            if (a <= 0f)
                return;
            float dist = Vector3.Dot(fromHip, ahead) * cos - Vector3.Dot(fromHip, down) * sin;                  // from the thigh's middle line to the hinge
            float rise = Mathf.Max(0f, p.thigh - dist);
            float lift = Mathf.Min(a - Mathf.Asin(Mathf.Clamp((dist + rise - p.thigh) / len, -0.5f, 0.95f)), 1.9f);
            Vector3 at = o + (to * cos - down * sin) * rise;
            if (lift > 0f)
            {
                at += left * (p.wide * aside * Mathf.Sin(Mathf.Min(lift, Mathf.PI / 2f)));
                p.t.rotation = Quaternion.AngleAxis(lift * Mathf.Rad2Deg, Vector3.Cross(down, to)) * p.t.rotation;
            }
            p.t.position = at;
        }

        /// <summary>Any camera sees a piece: the player's, or the one that draws the inventory's character preview.</summary>
        bool Seen()
        {
            bool any = false;
            for (int i = renderers.Count - 1; i >= 0; i--)
            {
                Renderer r = renderers[i];
                if (r == null)
                    renderers.RemoveAt(i);
                else if (r.enabled && r.gameObject.activeInHierarchy && r.isVisible)
                    any = true;
            }
            return any;
        }

        bool Near()
        {
            Camera cam = Camera.main;
            return cam == null || (cam.transform.position - transform.position).sqrMagnitude < MaxDistance * MaxDistance;
        }

        static Vector3 Constrain(Vector3 d, Vector3 restDir, Vector3 outward, float maxAngle)
        {
            float m = d.magnitude;
            d = m > 1e-5f ? d / m : restDir;
            float into = Vector3.Dot(restDir - d, outward);
            if (into > Inward)      // it rests against the coat: outward or sideways only
                d = (d + outward * (into - Inward)).normalized;
            float angle = Vector3.Angle(restDir, d);
            return angle > maxAngle ? Vector3.Slerp(restDir, d, maxAngle / angle).normalized : d;
        }

        void LateUpdate()
        {
            for (int i = swings.Count - 1; i >= 0; i--)
                if (swings[i].t == null)
                    swings.RemoveAt(i);
            for (int i = panels.Count - 1; i >= 0; i--)
                if (panels[i].t == null || panels[i].tip == null || panels[i].hip == null || panels[i].knee == null)
                    panels.RemoveAt(i);
            if (swings.Count == 0 && panels.Count == 0)
                return;
            bool seen = Seen();
            foreach (Panel p in panels)            // before the swings: some hang from a coat's front
            {
                if (seen)
                    Lift(p);
                else if (!panelsResting)
                {
                    p.t.localPosition = p.at;
                    p.t.localRotation = p.rest;
                }
            }
            panelsResting = !seen;
            bool swinging = seen && !still && Near();
            foreach (Swing s in swings)
            {
                if (seen && s.hips != null || swinging || !resting)
                    Place(s);
                s.live &= swinging;
            }
            resting = !swinging && !seen;       // once more when out of sight: a strap goes to rest with the coat front it hangs over
            if (!swinging)
                return;
            float dt = Mathf.Min(Time.deltaTime, MaxDelta);
            int steps = dt > 0f ? Mathf.CeilToInt(dt / MaxStep) : 0;
            float h = steps > 0 ? dt / steps : 0f;
            foreach (Swing s in swings)
            {
                Transform t = s.t;
                Vector3 o = t.position, restDir = t.up, outward = t.forward;
                float len = s.tipT != null ? Mathf.Max((s.tipT.position - o).magnitude, 0.02f) : 0.06f;
                bool free = s.maxAngle >= FreeAngle;
                if (!s.live || (o - s.lastOrigin).sqrMagnitude > 0.25f)   // first frame, or a teleport: start at rest
                {
                    s.tip = o + restDir * len;
                    s.vel = Vector3.zero;
                    s.lastOrigin = o;
                    s.live = true;
                }
                Vector3 d = Constrain(s.tip - o, restDir, outward, s.maxAngle);
                Vector3 g = free ? Vector3.down * 9.81f : Vector3.zero;
                float pull = free ? FreePull : ClipPull, drag = free ? FreeDrag : ClipDrag;
                Vector3 belt = dt > 0f ? (o - s.lastOrigin) / dt : Vector3.zero;
                for (int k = 1; k <= steps; k++)
                {
                    Vector3 ok = Vector3.Lerp(s.lastOrigin, o, (float)k / steps), start = s.tip;
                    // the spring is measured from where the belt was when the tip was there, or a run would add a forward pull
                    Vector3 from = Vector3.Lerp(s.lastOrigin, o, (float)(k - 1) / steps);
                    s.vel += (g + pull * (from + restDir * len - s.tip) - drag * (s.vel - belt) - AirDrag * s.vel) * h;
                    d = Constrain(s.tip + s.vel * h - ok, restDir, outward, s.maxAngle);
                    s.tip = ok + d * len;
                    s.vel = (s.tip - start) / h;   // what the limits left of the move
                }
                s.lastOrigin = o;
                t.rotation = Quaternion.FromToRotation(restDir, d) * t.rotation;
            }
        }
    }

    /// <summary>
    /// The eye in the corner of a gear slot on the character screen: open while that gear shows, closed while it doesn't,
    /// none for gear without a model. Right-clicking the slot flips it; on a controller, the "take half" button, which does
    /// nothing on equipment slots. Made in code on the game's own slot, so it is there whatever mod laid out the window.
    /// </summary>
    public class GearEye : MonoBehaviour
    {
        const string Atlas = "ItemIconAtlas", Shown = "vcGearShown", Hidden = "vcGearHidden";
        const int Size = 20;

        XUiC_EquipmentStack slot;
        UISprite eye;
        string hint = "", tipDone;
        bool pad;
        int state = -1;     // -1 not drawn yet, 0 no eye, 1 open, 2 closed

        public static void AddTo(XUiC_EquipmentStack slot)
        {
            Transform t = slot.ViewComponent?.UiTransform;
            if (t == null || !BiomeGear.IsGearSlot(slot.SlotNumber) || t.gameObject.GetComponent<GearEye>() != null)
                return;
            t.gameObject.AddComponent<GearEye>().slot = slot;
            slot.OnRightPress += (sender, button) =>
            {
                // the game's cursor also reports a controller's Inspect button as a right click: that one only opens the info
                if (slot.xui?.playerUI?.playerInput?.GUIActions?.Inspect.WasReleased != true)
                    Press(slot);
            };
        }

        static Equipment Worn(XUiC_EquipmentStack slot) => slot.xui?.PlayerEquipment?.Equipment;

        /// <summary>The worn item in this slot if its gear has a model (from the equipment, not the slot's own copy).</summary>
        static ItemClass GearIn(XUiC_EquipmentStack slot, Equipment eq)
        {
            ItemValue iv = eq?.GetSlotItem(slot.SlotNumber);
            ItemClass item = iv != null && !iv.IsEmpty() ? iv.ItemClass : null;
            return BiomeGear.Of(item) != null ? item : null;
        }

        static void Press(XUiC_EquipmentStack slot)
        {
            try
            {
                Equipment eq = Worn(slot);
                ItemClass item = GearIn(slot, eq);
                XUiC_DragAndDropWindow drag = slot.xui.DragAndDropWindow;
                if (item == null || (drag != null && drag.CurrentStack != null && !drag.CurrentStack.IsEmpty()))
                    return;
                bool on = BiomeGear.Toggle(eq, slot.SlotNumber);
                string sound = on ? item.SoundPlace : item.SoundPickup;
                if (!string.IsNullOrEmpty(sound))
                    Manager.PlayInsidePlayerHead(sound);
                slot.xui.PlayerEquipment.RefreshEquipment();   // rebuilds the character and the preview, as after equipping
            }
            catch (Exception e)
            {
                Log.Warning("[VisibleClothing] showing or hiding biome gear failed: " + e.Message);
            }
        }

        void MakeSprite()
        {
            var go = new GameObject("vcGearEye") { layer = gameObject.layer };
            go.transform.SetParent(transform, false);
            go.transform.localPosition = new Vector3(2 + Size / 2, -2 - Size / 2, 0f);     // the slot's top left corner
            eye = go.AddComponent<UISprite>();
            eye.width = eye.height = Size;
            UISprite icon = slot.itemIcon?.Sprite;
            eye.depth = (icon != null ? icon.depth : 10) + 4;
        }

        void Update()
        {
            if (slot == null)
                return;
            Equipment eq = Worn(slot);
            ItemClass item = GearIn(slot, eq);
            XUiView view = slot.ViewComponent;
            PlayerActionsGUI input = slot.xui.playerUI?.playerInput?.GUIActions;
            bool onPad = input != null && input.LastInputType == BindingSourceType.DeviceBindingSource;
            if (onPad && item != null && view != null && view.UiTransformIsHovered && input.HalfStack.WasPressed)
                Press(slot);
            int now = item == null ? 0 : BiomeGear.ShownSlot(eq) == slot.SlotNumber ? 1 : 2;
            if (now != state || onPad != pad)
            {
                state = now;
                pad = onPad;
                tipDone = null;
                hint = now == 0 ? "" : Localization.Get(now == 1 ? "vcGearHide" : "vcGearShow").Replace("{0}",
                    onPad ? input.HalfStack.GetBindingXuiMarkupString() : Localization.Get("vcGearRightClick"));
                if (now != 0 && eye == null)
                    MakeSprite();
                if (eye != null)
                {
                    string sprite = now == 1 ? Shown : Hidden;
                    if (now != 0)
                    {
                        eye.atlas = slot.xui.GetAtlasByName(Atlas, sprite);
                        eye.spriteName = sprite;
                    }
                    eye.enabled = now != 0;
                }
            }
            // the slot sets its tooltip to the item's name whenever it redraws: add what a right click does
            if (now != 0 && view != null && (tipDone == null || view.ToolTip != tipDone))
                view.ToolTip = tipDone = item.GetLocalizedItemName() + " (" + hint + ")";
        }
    }

    [HarmonyPatch(typeof(XUiC_EquipmentStack), nameof(XUiC_EquipmentStack.Init))]
    public static class GearEyePatch
    {
        static void Postfix(XUiC_EquipmentStack __instance)
        {
            try
            {
                GearEye.AddTo(__instance);
            }
            catch (Exception e)
            {
                Log.Warning("[VisibleClothing] no eye on the biome gear slots: " + e.Message);
            }
        }
    }
}
