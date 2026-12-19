using System;
using System.Collections.Generic;
using UnityEngine;
using VisibleClothing;

namespace VCPreview
{
    public enum Motion { Still, Turn, Walk, Run, Crouch, CrouchWalk, Jump }

    /// <summary>One worn item: its built prefab (unity/Assets/VC/.../Gen/gear{Sex}<Item>.prefab) and what the item's
    /// XML says about the body under it.</summary>
    [Serializable]
    public class Piece
    {
        public GameObject prefab;
        public bool worn = true;
        [Tooltip("Base parts the item turns off (its SDCS Excludes)")]
        public string excludes = "";
        [Tooltip("VisibleClothingSkin masks for this sex, \"<count>:<base64>\": body, hands, feet")]
        public string maskBody = "", maskHands = "", maskFeet = "";

        [NonSerialized] public GameObject part;
        [NonSerialized] List<Transform> added;
        /// <summary>The jute swing bones this piece added to the character.</summary>
        public List<Transform> Added => added ?? (added = new List<Transform>());
    }

    /// <summary>
    /// The armor preview's character: the game's body and head on the vanilla skeleton (built by the preview window
    /// from the extracted game meshes), wearing the pack's prefabs the way the game does it (each garment's skin moved
    /// onto the character's bones, the jute swing bones added under theirs, the swing code from the mod DLL, the skin
    /// under the armor hidden with the item's VisibleClothingSkin masks), moved by simple procedural motions.
    /// </summary>
    [ExecuteAlways]
    public class ArmorPreview : MonoBehaviour
    {
        public Transform origin;                 // the skeleton's root ("Origin")
        public List<Piece> pieces = new List<Piece>();
        public Shader juteShader;
        public OrbitCamera orbit;
        public PreviewAO ao;
        public Light sun;

        public Motion motion = Motion.Still;
        [Range(0.1f, 2f)] public float speed = 1f;
        [Range(0f, 1f)] public float armsDown = 0.8f;
        public bool swing = true, showJute = true, inPlace;
        [Tooltip("Test: turn every jute normal around, to see what screen-space AO does with normals that face the body")]
        public bool flipJuteNormals;
        public float circleRadius = 3f;

        readonly Dictionary<string, Transform> bones = new Dictionary<string, Transform>();
        readonly Dictionary<Transform, Quaternion> bindRot = new Dictionary<Transform, Quaternion>();
        readonly Dictionary<string, Mesh> baseMesh = new Dictionary<string, Mesh>();
        readonly List<Material> made = new List<Material>();
        readonly List<CapsuleCollider> capsules = new List<CapsuleCollider>();
        readonly Dictionary<Transform, Quaternion> swingRest = new Dictionary<Transform, Quaternion>();
        Vector3 hipsBindPos;
        Transform hips;
        float clock, travel;
        bool built, showUi = true;
        Rect uiRect = new Rect(10, 10, 270, 10);

        static readonly string[] Posed =
        {
            "Hips", "Spine", "Spine1", "Spine2", "Spine3", "Neck", "Head",
            "LeftArm", "LeftForeArm", "RightArm", "RightForeArm",
            "LeftUpLeg", "LeftLeg", "LeftFoot", "RightUpLeg", "RightLeg", "RightFoot",
        };

        void OnEnable()
        {
            if (Application.isPlaying)
                Build();
        }

        void OnDisable()
        {
            if (Application.isPlaying)
                Clear();
        }

        // ------------------------------------------------------------------ wearing the pieces

        public void Build()
        {
            Clear();
            if (origin == null)
                return;
            bones.Clear();
            foreach (Transform t in origin.GetComponentsInChildren<Transform>(true))
                if (!bones.ContainsKey(t.name))
                    bones[t.name] = t;
            hips = Bone("Hips");
            bindRot.Clear();
            foreach (string n in Posed)
            {
                Transform b = Bone(n);
                if (b != null)
                    bindRot[b] = b.localRotation;
            }
            if (hips != null)
                hipsBindPos = hips.localPosition;
            baseMesh.Clear();
            foreach (string p in new[] { "body", "hands", "feet" })
            {
                Transform t = transform.Find(p);
                var smr = t != null ? t.GetComponent<SkinnedMeshRenderer>() : null;
                if (smr != null)
                    baseMesh[p] = smr.sharedMesh;
            }
            AddCapsules();
            foreach (Piece pc in pieces)
                if (pc.worn)
                    Wear(pc);
            ApplySkin();
            built = true;
        }

        public void Clear()
        {
            foreach (Piece pc in pieces)
                TakeOff(pc);
            foreach (KeyValuePair<string, Mesh> kv in baseMesh)
            {
                Transform t = transform.Find(kv.Key);
                if (t == null)
                    continue;
                t.gameObject.SetActive(true);
                var smr = t.GetComponent<SkinnedMeshRenderer>();
                if (smr != null && smr.sharedMesh != kv.Value)
                {
                    Kill(smr.sharedMesh);
                    smr.sharedMesh = kv.Value;
                }
            }
            foreach (CapsuleCollider c in capsules)
                if (c != null)
                    Kill(c);
            capsules.Clear();
            swingRest.Clear();
            foreach (Material m in made)
                Kill(m);
            made.Clear();
            foreach (KeyValuePair<Transform, Quaternion> kv in bindRot)
                if (kv.Key != null)
                    kv.Key.localRotation = kv.Value;
            if (hips != null)
                hips.localPosition = hipsBindPos;
            if (origin != null)
            {
                var rig = origin.GetComponent<JuteSpringRig>();
                if (rig != null)
                    Kill(rig);
            }
            built = false;
        }

        Transform Bone(string n) => bones.TryGetValue(n, out Transform t) ? t : null;

        void Wear(Piece pc)
        {
            if (pc.prefab == null || pc.part != null)
                return;
            // instantiated inactive, so its Cloth (a helmet drape) starts on the character's bones
            var holder = new GameObject("_stitch");
            holder.SetActive(false);
            GameObject inst = Instantiate(pc.prefab, holder.transform);
            Transform part = null;
            foreach (Transform c in inst.transform)
                if (c.name != "Origin")
                {
                    part = c;
                    break;
                }
            if (part == null)
            {
                Kill(holder);
                return;
            }
            foreach (SkinnedMeshRenderer smr in part.GetComponentsInChildren<SkinnedMeshRenderer>(true))
            {
                Transform[] bs = smr.bones;
                for (int i = 0; i < bs.Length; i++)
                    bs[i] = Map(bs[i], pc);
                smr.bones = bs;
                smr.rootBone = Bone("Hips");
                smr.updateWhenOffscreen = true;
                Material[] ms = smr.sharedMaterials;
                for (int i = 0; i < ms.Length; i++)
                    if (ms[i] != null && ms[i].name.StartsWith("VCJute_") && juteShader != null)
                    {
                        var m = new Material(juteShader) { name = ms[i].name + " (preview)" };
                        m.SetTexture("_MainTex", ms[i].GetTexture("_MainTex"));
                        m.SetFloat("_Cutoff", 0.5f);
                        m.SetFloat("_Glossiness", 0.08f);
                        m.SetFloat("_FlipNormals", flipJuteNormals ? 1f : 0f);
                        made.Add(m);
                        ms[i] = m;
                    }
                smr.sharedMaterials = ms;
                if (smr.name.EndsWith("_jute"))
                    smr.enabled = showJute;
            }
            foreach (Cloth cl in part.GetComponentsInChildren<Cloth>(true))
                cl.capsuleColliders = capsules.ToArray();
            part.SetParent(transform, false);
            Kill(holder);
            pc.part = part.gameObject;
            if (Application.isPlaying)
            {
                JuteSprings.Attach(pc.part);
                var rig = origin.GetComponent<JuteSpringRig>();
                if (rig != null)
                    rig.enabled = swing;
            }
        }

        /// <summary>A garment bone -> the character's bone of the same name; a jute swing bone (VCJ_*) moves under
        /// the character's bone it hangs from, as the game's rig matching does.</summary>
        Transform Map(Transform b, Piece pc)
        {
            if (b == null)
                return null;
            if (bones.TryGetValue(b.name, out Transform t))
                return t;
            Transform par = b.parent != null ? Bone(b.parent.name) : null;
            if (par == null)
                throw new Exception($"{pc.prefab.name}: bone {b.name} has no match on the character");
            b.SetParent(par, false);
            foreach (Transform x in b.GetComponentsInChildren<Transform>(true))
                bones[x.name] = x;
            swingRest[b] = b.localRotation;
            pc.Added.Add(b);
            return b;
        }

        void TakeOff(Piece pc)
        {
            if (pc.part != null)
            {
                foreach (Renderer r in pc.part.GetComponentsInChildren<Renderer>(true))
                    foreach (Material m in r.sharedMaterials)
                        if (m != null && made.Remove(m))
                            Kill(m);
                Kill(pc.part);
            }
            pc.part = null;
            foreach (Transform b in pc.Added)
                if (b != null)
                {
                    foreach (Transform x in b.GetComponentsInChildren<Transform>(true))
                        bones.Remove(x.name);
                    swingRest.Remove(b);
                    Kill(b.gameObject);
                }
            pc.Added.Clear();
        }

        public void SetWorn(Piece pc, bool on)
        {
            pc.worn = on;
            if (!built)
                return;
            if (on)
                Wear(pc);
            else
                TakeOff(pc);
            ApplySkin();
        }

        /// <summary>The body under the worn armor: parts an item excludes turn off, and the triangles every worn item's
        /// mask covers are left out (the mod DLL's SkinCover does the same in the game).</summary>
        void ApplySkin()
        {
            var off = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            var masks = new Dictionary<string, byte[]>();
            var counts = new Dictionary<string, int>();
            foreach (Piece pc in pieces)
            {
                if (!pc.worn || pc.part == null)
                    continue;
                foreach (string e in (pc.excludes ?? "").Split(','))
                    if (e.Trim().Length > 0)
                        off.Add(e.Trim());
                Merge(masks, counts, "body", pc.maskBody);
                Merge(masks, counts, "hands", pc.maskHands);
                Merge(masks, counts, "feet", pc.maskFeet);
            }
            foreach (KeyValuePair<string, Mesh> kv in baseMesh)
            {
                Transform t = transform.Find(kv.Key);
                var smr = t.GetComponent<SkinnedMeshRenderer>();
                if (smr.sharedMesh != kv.Value)
                {
                    Kill(smr.sharedMesh);
                    smr.sharedMesh = kv.Value;
                }
                t.gameObject.SetActive(!off.Contains(kv.Key));
                // like the DLL: a mask made for another vertex count (another body) is not used
                if (masks.TryGetValue(kv.Key, out byte[] b) && counts[kv.Key] == kv.Value.vertexCount
                    && b.Length * 8 >= kv.Value.vertexCount)
                    smr.sharedMesh = Trim(kv.Value, b);
            }
        }

        /// <summary>One item's mask ("<vertex count>:<base64 bits>") into the union of the worn items' masks.</summary>
        static void Merge(Dictionary<string, byte[]> masks, Dictionary<string, int> counts, string part, string v)
        {
            int colon = string.IsNullOrEmpty(v) ? -1 : v.IndexOf(':');
            if (colon <= 0 || !int.TryParse(v.Substring(0, colon), out int count))
                return;
            byte[] bits;
            try { bits = Convert.FromBase64String(v.Substring(colon + 1)); }
            catch (FormatException) { return; }
            if (!masks.TryGetValue(part, out byte[] u))
            {
                masks[part] = bits;
                counts[part] = count;
            }
            else if (counts[part] != count)
                return;
            else
                for (int i = 0; i < u.Length && i < bits.Length; i++)
                    u[i] |= bits[i];
        }

        static Mesh Trim(Mesh src, byte[] b)
        {
            Mesh dst = Instantiate(src);
            dst.name = src.name + " (under armor)";
            for (int s = 0; s < src.subMeshCount; s++)
            {
                int[] tris = src.GetTriangles(s);
                var keep = new List<int>(tris.Length);
                for (int t = 0; t + 2 < tris.Length; t += 3)
                {
                    int a = tris[t], c = tris[t + 1], d = tris[t + 2];
                    bool hid = (b[a >> 3] & (1 << (a & 7))) != 0 && (b[c >> 3] & (1 << (c & 7))) != 0
                               && (b[d >> 3] & (1 << (d & 7))) != 0;
                    if (!hid)
                    {
                        keep.Add(a);
                        keep.Add(c);
                        keep.Add(d);
                    }
                }
                dst.SetTriangles(keep, s, false);
            }
            return dst;
        }

        /// <summary>Capsules on the torso, head and arms for cloth (a helmet's drape) to rest on, like the game's
        /// character colliders.</summary>
        void AddCapsules()
        {
            Capsule("Spine1", "Neck", 0.15f);
            Capsule("Neck", "Head", 0.065f);
            Capsule("Head", null, 0.11f);
            Capsule("LeftArm", "LeftForeArm", 0.06f);
            Capsule("RightArm", "RightForeArm", 0.06f);
            Capsule("LeftForeArm", "LeftHand", 0.05f);
            Capsule("RightForeArm", "RightHand", 0.05f);
        }

        void Capsule(string from, string to, float r)
        {
            Transform a = Bone(from), b = to != null ? Bone(to) : null;
            if (a == null)
                return;
            Vector3 local = b != null ? a.InverseTransformPoint(b.position) : a.InverseTransformDirection(Vector3.up) * 0.2f;
            var c = a.gameObject.AddComponent<CapsuleCollider>();
            Vector3 l = new Vector3(Mathf.Abs(local.x), Mathf.Abs(local.y), Mathf.Abs(local.z));
            c.direction = l.x > l.y && l.x > l.z ? 0 : (l.y > l.z ? 1 : 2);
            c.center = local * 0.5f;
            c.radius = r;
            c.height = local.magnitude + 2f * r;
            capsules.Add(c);
        }

        /// <summary>Gone at once, also in Play mode: everything it removes was made by the preview at run time, and a
        /// deferred Destroy would leave dying bones and a dying swing rig for a Build() in the same frame to pick up.</summary>
        static void Kill(UnityEngine.Object o)
        {
            if (o != null)
                DestroyImmediate(o);
        }

        // ------------------------------------------------------------------ motion

        void Update()
        {
            if (!Application.isPlaying || !built)
                return;
            float dt = Time.deltaTime * speed;
            clock += dt;
            float v = motion == Motion.Walk ? 1.6f : motion == Motion.Run ? 5.5f : motion == Motion.CrouchWalk ? 1.1f : 0f;
            if (!inPlace)
                travel += v * dt;
            Pose(clock, travel);
        }

        /// <summary>Puts the character in the current motion's pose at time t, having moved dist along its circle.
        /// Also used by the editor's still renders.</summary>
        public void Pose(float t, float dist)
        {
            foreach (KeyValuePair<Transform, Quaternion> kv in bindRot)
                kv.Key.localRotation = kv.Value;
            if (hips != null)
                hips.localPosition = hipsBindPos;

            bool moving = motion == Motion.Walk || motion == Motion.Run || motion == Motion.CrouchWalk;
            if (moving && !inPlace)
            {
                float a = dist / circleRadius;
                transform.localPosition = new Vector3(Mathf.Sin(a), 0f, Mathf.Cos(a)) * circleRadius;
                transform.localRotation = Quaternion.LookRotation(new Vector3(Mathf.Cos(a), 0f, -Mathf.Sin(a)));
            }
            else if (motion == Motion.Turn)
            {
                transform.localPosition = Vector3.zero;
                transform.localRotation = Quaternion.Euler(0f, 110f * Mathf.Sin(t * 2.2f), 0f);
            }
            else
            {
                transform.localPosition = Vector3.zero;
                transform.localRotation = Quaternion.identity;
            }

            Vector3 R = transform.right, U = Vector3.up;
            LowerArm("Left");
            LowerArm("Right");
            switch (motion)
            {
                case Motion.Walk:
                    Stride(t * 2f * Mathf.PI * 0.95f, 25f, 40f, 20f, 15f, 3f, 0.03f);
                    break;
                case Motion.Run:
                    Stride(t * 2f * Mathf.PI * 1.45f, 45f, 95f, 40f, 85f, 14f, 0.06f);
                    break;
                case Motion.Crouch:
                case Motion.CrouchWalk:
                {
                    Crouch(1f);
                    if (motion == Motion.CrouchWalk)
                    {
                        float ph = t * 2f * Mathf.PI * 0.8f;
                        Rot("LeftUpLeg", -15f * Mathf.Sin(ph), R);
                        Rot("RightUpLeg", 15f * Mathf.Sin(ph), R);
                        Rot("LeftArm", 12f * Mathf.Sin(ph), R);
                        Rot("RightArm", -12f * Mathf.Sin(ph), R);
                    }
                    break;
                }
                case Motion.Jump:
                {
                    const float period = 1.6f, air = 0.55f;
                    float s = Mathf.Repeat(t, period) / period;
                    float h = 0f, tuck = 0f;
                    if (s < air)
                    {
                        float x = s / air;
                        h = 4f * 0.45f * x * (1f - x);
                        tuck = Mathf.Sin(x * Mathf.PI);
                    }
                    else
                    {
                        float x = (s - air) / (1f - air);
                        Crouch(0.45f * Mathf.Sin(x * Mathf.PI));
                    }
                    transform.localPosition += U * h;
                    Rot("LeftUpLeg", -35f * tuck, R);
                    Rot("RightUpLeg", -35f * tuck, R);
                    Rot("LeftLeg", 60f * tuck, R);
                    Rot("RightLeg", 60f * tuck, R);
                    Rot("LeftArm", -40f * tuck, R);
                    Rot("RightArm", -40f * tuck, R);
                    break;
                }
            }
        }

        void Rot(string bone, float deg, Vector3 axis)
        {
            Transform b = Bone(bone);
            if (b != null)
                b.rotation = Quaternion.AngleAxis(deg, axis) * b.rotation;
        }

        /// <summary>The bind pose holds the arms out (an A pose): bring them down toward the sides.</summary>
        void LowerArm(string side)
        {
            Transform a = Bone(side + "Arm"), f = Bone(side + "ForeArm");
            if (a == null || f == null)
                return;
            Vector3 d = (f.position - a.position).normalized;
            float ang = Vector3.Angle(d, Vector3.down) * armsDown;
            Vector3 axis = Vector3.Cross(d, Vector3.down);
            if (axis.sqrMagnitude > 1e-6f)
                a.rotation = Quaternion.AngleAxis(ang, axis.normalized) * a.rotation;
            // the bind pose bends the elbows forward: straighten them most of the way, keep a slight bend
            Transform h = Bone(side + "Hand");
            if (h != null)
            {
                Vector3 fd = (h.position - f.position).normalized;
                Vector3 want = (Vector3.down + 0.25f * transform.forward).normalized;
                float fa = Vector3.Angle(fd, want) * armsDown;
                Vector3 fax = Vector3.Cross(fd, want);
                if (fax.sqrMagnitude > 1e-6f)
                    f.rotation = Quaternion.AngleAxis(fa, fax.normalized) * f.rotation;
            }
        }

        /// <summary>A walk or run cycle: thighs, knees, arms, forearms (degrees), forward lean, hip bob (m).</summary>
        void Stride(float ph, float thigh, float knee, float arm, float fore, float lean, float bob)
        {
            Vector3 R = transform.right, U = Vector3.up;
            float s = Mathf.Sin(ph), c = Mathf.Cos(ph);
            Rot("Spine", lean, R);
            Rot("Spine2", 0.3f * thigh * s, U);
            Rot("LeftUpLeg", -thigh * s, R);
            Rot("RightUpLeg", thigh * s, R);
            Rot("LeftLeg", 5f + knee * Mathf.Max(0f, c), R);
            Rot("RightLeg", 5f + knee * Mathf.Max(0f, -c), R);
            Rot("LeftArm", arm * s, R);
            Rot("RightArm", -arm * s, R);
            Rot("LeftForeArm", -fore, R);
            Rot("RightForeArm", -fore, R);
            if (hips != null)
                hips.position += U * (bob * Mathf.Abs(c));
        }

        void Crouch(float k)
        {
            Vector3 R = transform.right;
            if (hips != null)
                hips.position += Vector3.down * 0.38f * k;
            Rot("Spine", 25f * k, R);
            Rot("Head", -20f * k, R);
            Rot("LeftUpLeg", -80f * k, R);
            Rot("RightUpLeg", -80f * k, R);
            Rot("LeftLeg", 110f * k, R);
            Rot("RightLeg", 110f * k, R);
            Rot("LeftFoot", -30f * k, R);
            Rot("RightFoot", -30f * k, R);
        }

        // ------------------------------------------------------------------ controls

        void OnGUI()
        {
            if (!Application.isPlaying)
                return;
            if (!showUi)
            {
                if (GUI.Button(new Rect(10, 10, 90, 24), "Controls"))
                    showUi = true;
                return;
            }
            uiRect = GUILayout.Window(7101, uiRect, Panel, "Armor preview");
        }

        void Panel(int id)
        {
            GUILayout.Label("Motion");
            var names = Enum.GetNames(typeof(Motion));
            int sel = GUILayout.SelectionGrid((int)motion, names, 3);
            if (sel != (int)motion)
            {
                motion = (Motion)sel;
                travel = 0f;
            }
            GUILayout.Label($"Speed {speed:0.00}");
            speed = GUILayout.HorizontalSlider(speed, 0.1f, 2f);
            GUILayout.Label($"Arms down {armsDown:0.00}");
            armsDown = GUILayout.HorizontalSlider(armsDown, 0f, 1f);
            inPlace = GUILayout.Toggle(inPlace, "Walk / run in place (no travel)");
            if (orbit != null)
            {
                bool f = GUILayout.Toggle(orbit.follow, "Camera follows");
                if (f != orbit.follow)
                    orbit.SetFollow(f);
            }

            GUILayout.Space(6);
            bool sw = GUILayout.Toggle(swing, "Jute swing (the mod's code)");
            if (sw != swing)
            {
                swing = sw;
                var rig = origin != null ? origin.GetComponent<JuteSpringRig>() : null;
                if (rig != null)
                    rig.enabled = swing;
                if (!swing)   // the rig puts the bones back to rest only while it runs
                    foreach (KeyValuePair<Transform, Quaternion> kv in swingRest)
                        if (kv.Key != null)
                            kv.Key.localRotation = kv.Value;
            }
            bool sj = GUILayout.Toggle(showJute, "Show jute");
            if (sj != showJute)
            {
                showJute = sj;
                foreach (Piece pc in pieces)
                    if (pc.part != null)
                        foreach (SkinnedMeshRenderer smr in pc.part.GetComponentsInChildren<SkinnedMeshRenderer>(true))
                            if (smr.name.EndsWith("_jute"))
                                smr.enabled = showJute;
            }

            if (ao != null)
            {
                GUILayout.Space(6);
                ao.enabled = GUILayout.Toggle(ao.enabled, "Screen-space AO (like Torch's GTAO)");
                if (ao.enabled)
                {
                    GUILayout.Label($"AO strength {ao.intensity:0.00}");
                    ao.intensity = GUILayout.HorizontalSlider(ao.intensity, 0f, 2f);
                    GUILayout.Label($"AO radius {ao.radius:0.00} m");
                    ao.radius = GUILayout.HorizontalSlider(ao.radius, 0.05f, 1.5f);
                    ao.aoOnly = GUILayout.Toggle(ao.aoOnly, "Show AO only");
                }
                bool fl = GUILayout.Toggle(flipJuteNormals, "Test: flip jute normals");
                if (fl != flipJuteNormals)
                {
                    flipJuteNormals = fl;
                    foreach (Material m in made)
                        if (m != null && m.HasProperty("_FlipNormals"))
                            m.SetFloat("_FlipNormals", fl ? 1f : 0f);
                }
            }
            if (sun != null)
            {
                GUILayout.Label("Sun direction");
                Vector3 e = sun.transform.eulerAngles;
                float y = GUILayout.HorizontalSlider(e.y, 0f, 360f);
                sun.transform.rotation = Quaternion.Euler(e.x, y, 0f);
            }

            GUILayout.Space(6);
            GUILayout.Label("Wearing");
            foreach (Piece pc in pieces)
            {
                if (pc.prefab == null)
                    continue;
                bool on = GUILayout.Toggle(pc.worn, pc.prefab.name);
                if (on != pc.worn)
                    SetWorn(pc, on);
            }
            GUILayout.Space(6);
            GUILayout.Label("Right drag: orbit. Middle drag: pan. Wheel: zoom. F: frame.");
            if (GUILayout.Button("Hide controls"))
                showUi = false;
            GUI.DragWindow();
        }

    }
}
