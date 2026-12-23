using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using UnityEngine;

namespace VCPreview
{
    /// <summary>
    /// Plays recorded bone motion on a built prefab and writes down where Unity's own cloth ends up, frame by frame
    /// (tools/cloth_probe.py makes the motion and reads the result). The previews' cloth solver is stricter than
    /// PhysX: what clips in the game shows here and not there. Started by ClothProbeBatch in batch mode.
    /// </summary>
    public class ClothProbe : MonoBehaviour
    {
        public string motion, output;
        public GameObject prefab;
        public string colliders = "";
        /// <summary>Settings to try without a rebuild: "name=value,..." for every cloth piece (see Tune).</summary>
        public string tune = "";

        readonly List<Transform> bones = new List<Transform>();
        readonly List<Cloth> cloths = new List<Cloth>();
        float[] data;          // per frame: root position (3), then per bone local position (3) and rotation (4)
        int frames, stride, frame = -1, every;
        BinaryWriter bw;

        void Start()
        {
            try
            {
                Load();
            }
            catch (Exception e)
            {
                Failed = e.ToString();       // the batch run stops on it at once
                enabled = false;
            }
        }

        void Load()
        {
            using (var br = new BinaryReader(File.OpenRead(motion)))
            {
                int n = br.ReadInt32();
                frames = br.ReadInt32();
                every = br.ReadInt32();
                Time.captureFramerate = br.ReadInt32();
                var names = new List<string>();
                for (int i = 0; i < n; i++)
                    names.Add(new string(br.ReadChars(br.ReadInt32())));
                stride = 3 + 7 * n;
                data = new float[frames * stride];
                var raw = br.ReadBytes(data.Length * 4);
                Buffer.BlockCopy(raw, 0, data, 0, raw.Length);
                GameObject go = Instantiate(prefab);
                go.name = "probe";
                var all = go.GetComponentsInChildren<Transform>(true).GroupBy(t => t.name).ToDictionary(g => g.Key, g => g.First());
                foreach (string s in names)
                    bones.Add(all.TryGetValue(s, out Transform b) ? b : null);
                go.transform.SetParent(transform, false);
                var caps = new List<CapsuleCollider>();
                foreach (string s in colliders.Split(new[] { ';' }, StringSplitOptions.RemoveEmptyEntries))
                {
                    // bone:radius:height:axis:x:y:z
                    string[] q = s.Split(':');
                    float F(int i) => float.Parse(q[i], System.Globalization.CultureInfo.InvariantCulture);
                    var c = all[q[0]].gameObject.AddComponent<CapsuleCollider>();
                    c.radius = F(1); c.height = F(2); c.direction = (int)F(3); c.center = new Vector3(F(4), F(5), F(6));
                    caps.Add(c);
                }
                foreach (Cloth c in go.GetComponentsInChildren<Cloth>(true))
                {
                    c.capsuleColliders = caps.ToArray();
                    Tune(c);
                    cloths.Add(c);
                }
            }
            bw = new BinaryWriter(File.Create(output));
            bw.Write(cloths.Count);
            foreach (Cloth c in cloths)
            {
                bw.Write(c.name.Length);
                bw.Write(c.name.ToCharArray());
                bw.Write(c.vertices.Length);
            }
            Pose(0);
            foreach (Cloth c in cloths)
                c.ClearTransformMotion();
        }

        void Tune(Cloth c)
        {
            foreach (string s in tune.Split(new[] { ',' }, StringSplitOptions.RemoveEmptyEntries))
            {
                string[] kv = s.Split('=');
                float v = float.Parse(kv[1], System.Globalization.CultureInfo.InvariantCulture);
                ClothSkinningCoefficient[] co = c.coefficients;
                switch (kv[0])
                {
                    case "vel": c.worldVelocityScale = v; break;
                    case "acc": c.worldAccelerationScale = v; break;
                    case "damp": c.damping = v; break;
                    case "freq": c.clothSolverFrequency = v; break;
                    case "stiff": c.stiffnessFrequency = v; break;
                    case "bend": c.bendingStiffness = v; break;
                    case "stretch": c.stretchingStiffness = v; break;
                    case "friction": c.friction = v; break;
                    case "tether": c.useTethers = v > 0; break;
                    case "grav": c.useGravity = v > 0; break;
                    case "ccd": c.enableContinuousCollision = v > 0; break;
                    case "virtual": c.useVirtualParticles = v; break;
                    case "back":
                        for (int i = 0; i < co.Length; i++) co[i].collisionSphereDistance = v;
                        c.coefficients = co;
                        break;
                    case "max":
                        for (int i = 0; i < co.Length; i++) co[i].maxDistance *= v;
                        c.coefficients = co;
                        break;
                    default: throw new Exception("tune: " + kv[0]);
                }
            }
        }

        void Pose(int f)
        {
            int o = f * stride;
            transform.position = new Vector3(data[o], data[o + 1], data[o + 2]);
            o += 3;
            foreach (Transform b in bones)
            {
                if (b != null)
                {
                    b.localPosition = new Vector3(data[o], data[o + 1], data[o + 2]);
                    b.localRotation = new Quaternion(data[o + 3], data[o + 4], data[o + 5], data[o + 6]);
                }
                o += 7;
            }
        }

        void Update()
        {
            frame++;
            if (frame < frames)
                Pose(frame);
        }

        void LateUpdate()
        {
            // the cloth of this frame is simulated after LateUpdate: what is read here belongs to the pose of the frame before
            int f = frame - 1;
            if (f >= 0 && f < frames && f % every == 0)
            {
                bw.Write(f);
                foreach (Cloth c in cloths)      // relative to the renderer's root bone
                    foreach (Vector3 v in c.vertices)
                    {
                        bw.Write(v.x); bw.Write(v.y); bw.Write(v.z);
                    }
            }
            if (frame > frames)
            {
                bw.Dispose();
                bw = null;
                Done = true;
                enabled = false;
            }
        }

        public static bool Done;
        public static string Failed;
    }
}
