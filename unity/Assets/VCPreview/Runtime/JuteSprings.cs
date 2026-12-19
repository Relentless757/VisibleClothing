// GENERATED COPY of the jute swing code in src/VisibleClothing.cs (JuteSprings, JuteSpringRig), so the armor preview
// swings the jute exactly like the game. Don't edit it here: edit src/VisibleClothing.cs, then press "Refresh swing
// code" in the preview window (Visible Clothing > Preview Armor), which also tells you when this copy is out of date.
using System.Collections.Generic;
using UnityEngine;

namespace VisibleClothing
{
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
}
