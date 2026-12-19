using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text.RegularExpressions;
using System.Xml;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;
using UnityEngine.Rendering;
using UnityEngine.SceneManagement;

namespace VCPreview
{
    /// <summary>
    /// Visible Clothing > Preview Armor: puts built armor (the prefabs a pack build leaves in Assets/VC/Packs/*/Gen, or
    /// the base mod's in Assets/VC/Gen) on the game's body and head, in a scene of its own
    /// (Assets/VC/Preview/ArmorPreview.unity), and plays it: walk, run, turn, crouch, jump, with the mod's jute swing
    /// and an optional screen-space AO. Or renders stills to previews/ (also in batch mode, see RenderBatch).
    /// The body and heads come from the extracted game files in _work/ (body_{sex}.json, heads/{sex}_*.json) and the
    /// skeleton from Assets/VC/Data: game data, so everything it makes stays under Assets/VC (not in Git).
    /// </summary>
    public class ArmorPreviewWindow : EditorWindow
    {
        const string PreviewDir = "Assets/VC/Preview";
        const string ScenePath = PreviewDir + "/ArmorPreview.unity";
        const string SwingCopy = "Assets/VCPreview/Runtime/JuteSprings.cs";
        const string PrefsWear = "VCPreview.wear", PrefsSex = "VCPreview.sex", PrefsHead = "VCPreview.head";

        static string RepoDir => Path.GetFullPath(Path.Combine(Application.dataPath, "..", ".."));

        string sex = "male", head = "";
        HashSet<string> wear = new HashSet<string>();
        readonly Dictionary<string, bool> fold = new Dictionary<string, bool>();
        Vector2 scroll;
        string swingState;

        [MenuItem("Visible Clothing/Preview Armor")]
        static void Open() => GetWindow<ArmorPreviewWindow>("Armor Preview");

        void OnEnable()
        {
            sex = EditorPrefs.GetString(PrefsSex, "male");
            head = EditorPrefs.GetString(PrefsHead, "");
            wear = new HashSet<string>(EditorPrefs.GetString(PrefsWear, "").Split(new[] { ';' }, StringSplitOptions.RemoveEmptyEntries));
            swingState = SwingCopyState();
        }

        void Save()
        {
            EditorPrefs.SetString(PrefsSex, sex);
            EditorPrefs.SetString(PrefsHead, head);
            EditorPrefs.SetString(PrefsWear, string.Join(";", wear));
        }

        void OnGUI()
        {
            if (swingState != null)
            {
                EditorGUILayout.HelpBox(swingState, MessageType.Warning);
                if (GUILayout.Button("Refresh swing code"))
                {
                    try
                    {
                        File.WriteAllText(SwingCopy, SwingCopyText());
                        AssetDatabase.ImportAsset(SwingCopy);
                    }
                    catch (Exception e)
                    {
                        EditorUtility.DisplayDialog("Armor Preview", "The swing code was not copied:\n" + e.Message, "OK");
                    }
                    swingState = SwingCopyState();
                    GUIUtility.ExitGUI();
                }
            }
            int s = GUILayout.Toolbar(sex == "female" ? 1 : 0, new[] { "Male", "Female" });
            string ns = s == 1 ? "female" : "male";
            if (ns != sex)
            {
                sex = ns;
                head = "";
            }
            var heads = Heads(sex);
            int hi = Math.Max(0, heads.IndexOf(head));
            hi = EditorGUILayout.Popup("Head", hi, heads.ToArray());
            head = heads.Count > 0 ? heads[hi] : "";

            scroll = EditorGUILayout.BeginScrollView(scroll);
            foreach (string root in Roots())
            {
                string label = root == "Assets/VC" ? "Visible Clothing (base)" : Path.GetFileName(root);
                fold.TryGetValue(root, out bool open);
                var items = Items(root);
                int on = items.Count(i => wear.Contains(root + "|" + i));
                open = EditorGUILayout.Foldout(open, $"{label}  ({on}/{items.Count} worn)", true);
                fold[root] = open;
                if (!open)
                    continue;
                EditorGUI.indentLevel++;
                using (new EditorGUILayout.HorizontalScope())
                {
                    GUILayout.Space(16);
                    if (GUILayout.Button("Wear all", GUILayout.Width(80)))
                        foreach (string i in items) wear.Add(root + "|" + i);
                    if (GUILayout.Button("None", GUILayout.Width(80)))
                        foreach (string i in items) wear.Remove(root + "|" + i);
                }
                foreach (string i in items)
                {
                    string key = root + "|" + i;
                    bool w = EditorGUILayout.ToggleLeft(i, wear.Contains(key));
                    if (w) wear.Add(key); else wear.Remove(key);
                }
                EditorGUI.indentLevel--;
            }
            EditorGUILayout.EndScrollView();
            Save();

            EditorGUILayout.Space();
            using (new EditorGUI.DisabledScope(EditorApplication.isPlayingOrWillChangePlaymode))
            {
                if (GUILayout.Button("Open preview and play", GUILayout.Height(28)))
                {
                    if (EditorSceneManager.SaveCurrentModifiedScenesIfUserWantsTo())
                    {
                        SetupScene(sex, head, wear.ToList(), true);
                        EditorApplication.EnterPlaymode();
                    }
                    GUIUtility.ExitGUI();
                }
                if (GUILayout.Button("Render stills to previews/"))
                {
                    if (EditorSceneManager.SaveCurrentModifiedScenesIfUserWantsTo())
                    {
                        var pv = SetupScene(sex, head, wear.ToList(), true);
                        string dir = Path.Combine(RepoDir, "previews");
                        var files = RenderStills(pv, dir, "preview_" + sex, false);
                        if (files.Count > 0)
                            EditorUtility.RevealInFinder(files[0]);
                    }
                    GUIUtility.ExitGUI();
                }
            }
            if (EditorApplication.isPlaying)
                EditorGUILayout.HelpBox("Playing: use the panel in the Game view. Stop Play mode to change the set.", MessageType.Info);
            EditorGUILayout.HelpBox("The body, heads and skeleton are the game's (from _work/ and Assets/VC/Data). " +
                "Materials are Unity Standard, not the game's character shader, so colors are close but not exact; " +
                "the jute is drawn two-sided like in the game.", MessageType.None);
        }

        // ------------------------------------------------------------------ what can be worn

        static List<string> Roots()
        {
            var r = new List<string>();
            if (Directory.Exists("Assets/VC/Gen") && Directory.GetFiles("Assets/VC/Gen", "gear*.prefab").Length > 0)
                r.Add("Assets/VC");
            if (Directory.Exists("Assets/VC/Packs"))
                foreach (string d in Directory.GetDirectories("Assets/VC/Packs").OrderBy(x => x))
                    if (Directory.Exists(d + "/Gen") && Directory.GetFiles(d + "/Gen", "gear*.prefab").Length > 0)
                        r.Add(d.Replace('\\', '/'));
            return r;
        }

        static List<string> Items(string root)
        {
            var set = new SortedSet<string>();
            foreach (string f in Directory.GetFiles(root + "/Gen", "gear*.prefab"))
            {
                string n = Path.GetFileNameWithoutExtension(f);
                if (n.StartsWith("gearMale")) set.Add(n.Substring(8));
                else if (n.StartsWith("gearFemale")) set.Add(n.Substring(10));
            }
            return set.ToList();
        }

        static List<string> Heads(string sex)
        {
            string d = Path.Combine(RepoDir, "_work", "heads");
            if (!Directory.Exists(d))
                return new List<string>();
            return Directory.GetFiles(d, sex + "_*.json").Select(Path.GetFileNameWithoutExtension).OrderBy(x => x).ToList();
        }

        static string Cap(string sex) => sex == "female" ? "Female" : "Male";

        static List<Piece> Pieces(string sex, IEnumerable<string> keys)
        {
            var list = new List<Piece>();
            var skins = new Dictionary<string, Dictionary<string, SkinInfo>>();
            foreach (string key in keys.OrderBy(k => k))
            {
                int bar = key.IndexOf('|');
                if (bar < 0)
                    continue;
                string root = key.Substring(0, bar), item = key.Substring(bar + 1);
                string name = "gear" + Cap(sex) + item;
                var prefab = AssetDatabase.LoadAssetAtPath<GameObject>($"{root}/Gen/{name}.prefab");
                if (prefab == null)
                    continue;
                if (!skins.TryGetValue(root, out var byPrefab))
                    skins[root] = byPrefab = ReadSkins(root);
                var pc = new Piece { prefab = prefab };
                if (byPrefab.TryGetValue(name.ToLowerInvariant(), out SkinInfo si))
                {
                    pc.excludes = si.excludes;
                    si.masks.TryGetValue(sex + "_body", out pc.maskBody);
                    si.masks.TryGetValue(sex + "_hands", out pc.maskHands);
                    si.masks.TryGetValue(sex + "_feet", out pc.maskFeet);
                }
                list.Add(pc);
            }
            return list;
        }

        class SkinInfo
        {
            public string excludes = "";
            public readonly Dictionary<string, string> masks = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
        }

        /// <summary>From the built mod's items.xml: per prefab (gearMale.../gearFemale...), the item's SDCS Excludes and its
        /// VisibleClothingSkin masks (which body vertices it covers).</summary>
        static Dictionary<string, SkinInfo> ReadSkins(string root)
        {
            var map = new Dictionary<string, SkinInfo>();
            string mod = root == "Assets/VC" ? "VisibleClothing" : Path.GetFileName(root);
            var cands = new List<string> { Path.Combine(RepoDir, "Mod", mod, "Config", "items.xml") };
            foreach (string top in new[] { "packs", "examples" })
            {
                string d = Path.Combine(RepoDir, top);
                if (Directory.Exists(d))
                    foreach (string p in Directory.GetDirectories(d))
                        cands.Add(Path.Combine(p, "dist", mod, "Config", "items.xml"));
            }
            string xml = cands.FirstOrDefault(File.Exists);
            if (xml == null)
                return map;
            var doc = new XmlDocument();
            doc.Load(xml);
            foreach (XmlElement sdcs in doc.SelectNodes("//property[@class='SDCS']"))
            {
                string pf = (sdcs.SelectSingleNode("property[@name='Prefab']") as XmlElement)?.GetAttribute("value") ?? "";
                int q = pf.LastIndexOf('?');
                if (q < 0)
                    continue;
                var si = new SkinInfo
                {
                    excludes = (sdcs.SelectSingleNode("property[@name='Excludes']") as XmlElement)?.GetAttribute("value") ?? "",
                };
                if (sdcs.ParentNode?.SelectSingleNode("property[@class='VisibleClothingSkin']") is XmlElement skin)
                    foreach (XmlElement p in skin.SelectNodes("property"))
                        si.masks[p.GetAttribute("name")] = p.GetAttribute("value");
                string pn = pf.Substring(q + 1);
                foreach (string sx in new[] { "Male", "Female" })
                    map[pn.Replace("{sex}", sx).ToLowerInvariant()] = si;
            }
            return map;
        }

        // ------------------------------------------------------------------ the scene and the character

        public static ArmorPreview SetupScene(string sex, string head, List<string> wearKeys, bool save)
        {
            Directory.CreateDirectory(PreviewDir + "/Meshes");
            Scene scene = EditorSceneManager.NewScene(NewSceneSetup.EmptyScene, NewSceneMode.Single);

            var sunGo = new GameObject("Sun");
            var sun = sunGo.AddComponent<Light>();
            sun.type = LightType.Directional;
            sun.intensity = 1.2f;
            sun.color = new Color(1f, 0.96f, 0.9f);
            sun.shadows = LightShadows.Soft;
            sunGo.transform.rotation = Quaternion.Euler(42f, 150f, 0f);
            RenderSettings.sun = sun;
            RenderSettings.skybox = AssetDatabase.GetBuiltinExtraResource<Material>("Default-Skybox.mat");
            // fixed outdoor-ish ambient (sky above, darker ground), so the look doesn't wait on a lighting bake
            var sh = new SphericalHarmonicsL2();
            sh.AddAmbientLight(new Color(0.32f, 0.34f, 0.37f));
            sh.AddDirectionalLight(Vector3.up, new Color(0.30f, 0.33f, 0.38f), 1f);
            RenderSettings.ambientMode = AmbientMode.Custom;
            RenderSettings.ambientProbe = sh;
            RenderSettings.defaultReflectionMode = DefaultReflectionMode.Custom;

            var ground = GameObject.CreatePrimitive(PrimitiveType.Plane);
            ground.name = "Ground";
            ground.transform.localScale = new Vector3(4f, 1f, 4f);
            ground.GetComponent<Renderer>().sharedMaterial = Mat("Ground", new Color(0.33f, 0.32f, 0.30f), 0.15f);

            var camGo = new GameObject("Main Camera") { tag = "MainCamera" };
            var cam = camGo.AddComponent<Camera>();
            cam.renderingPath = RenderingPath.DeferredShading;
            cam.allowHDR = true;
            cam.allowMSAA = false;
            cam.nearClipPlane = 0.05f;
            cam.farClipPlane = 200f;
            cam.fieldOfView = 40f;
            var ao = camGo.AddComponent<PreviewAO>();
            ao.shader = Shader.Find("Hidden/VCPreview/AO");
            ao.enabled = false;
            var orbit = camGo.AddComponent<OrbitCamera>();

            GameObject ch = BuildCharacter(sex, head);
            var pv = ch.AddComponent<ArmorPreview>();
            pv.origin = ch.transform.Find("Origin");
            pv.juteShader = Shader.Find("VCPreview/Jute");
            pv.orbit = orbit;
            pv.ao = ao;
            pv.sun = sun;
            pv.pieces = Pieces(sex, wearKeys);
            orbit.target = ch.transform;
            orbit.Apply(orbit.pivot);
            if (save)
                EditorSceneManager.SaveScene(scene, ScenePath);
            return pv;
        }

        [Serializable]
        class Skeleton
        {
            public string[] names;
            public int[] parents;
            public float[] pos, rot, scl;
        }

        static GameObject BuildCharacter(string sex, string head)
        {
            string skPath = $"Assets/VC/Data/skeleton_{sex}.json";
            if (!File.Exists(skPath))
                skPath = Directory.GetFiles("Assets/VC/Packs", $"skeleton_{sex}.json", SearchOption.AllDirectories).FirstOrDefault();
            if (skPath == null)
                throw new Exception($"no skeleton_{sex}.json in Assets/VC: build the base mod or a pack first");
            var s = JsonUtility.FromJson<Skeleton>(File.ReadAllText(skPath));
            DateTime skTime = File.GetLastWriteTimeUtc(skPath);
            var root = new GameObject("Character");
            var bones = new Transform[s.names.Length];
            for (int i = 0; i < s.names.Length; i++)
            {
                var t = new GameObject(s.names[i]).transform;
                t.SetParent(s.parents[i] < 0 ? root.transform : bones[s.parents[i]], false);
                t.localPosition = new Vector3(s.pos[i * 3], s.pos[i * 3 + 1], s.pos[i * 3 + 2]);
                t.localRotation = new Quaternion(s.rot[i * 4], s.rot[i * 4 + 1], s.rot[i * 4 + 2], s.rot[i * 4 + 3]);
                t.localScale = new Vector3(s.scl[i * 3], s.scl[i * 3 + 1], s.scl[i * 3 + 2]);
                bones[i] = t;
            }
            var byName = new Dictionary<string, Transform>();
            foreach (var b in bones)
                if (!byName.ContainsKey(b.name))
                    byName[b.name] = b;

            var skin = Mat("Skin", new Color(0.78f, 0.60f, 0.50f), 0.3f);
            var eyes = Mat("Eyes", new Color(0.12f, 0.11f, 0.10f), 0.8f);
            string bodyPath = Path.Combine(RepoDir, "_work", $"body_{sex}.json");
            var body = Smrs(bodyPath);
            DateTime bodyTime = Newer(skTime, File.GetLastWriteTimeUtc(bodyPath));
            foreach (string part in new[] { "body", "hands", "feet" })
                if (body.TryGetValue(part, out var d))
                    AddPart(root, byName, d, part, $"{sex}_{part}", skin, bodyTime);
            if (string.IsNullOrEmpty(head))
                head = Heads(sex).FirstOrDefault();
            if (!string.IsNullOrEmpty(head))
            {
                string headPath = Path.Combine(RepoDir, "_work", "heads", head + ".json");
                var h = Smrs(headPath);
                DateTime headTime = Newer(skTime, File.GetLastWriteTimeUtc(headPath));
                if (h.TryGetValue("head", out var hd))
                    AddPart(root, byName, hd, "head", head + "_head", skin, headTime);
                if (h.TryGetValue("eyes", out var ed))
                    AddPart(root, byName, ed, "eyes", head + "_eyes", eyes, headTime);
            }
            return root;
        }

        static Dictionary<string, Dictionary<string, object>> Smrs(string path)
        {
            if (!File.Exists(path))
                throw new Exception($"{path} not found: the preview needs the extracted game body and heads (_work/)");
            var j = (Dictionary<string, object>)MiniJson.Parse(File.ReadAllText(path));
            var r = new Dictionary<string, Dictionary<string, object>>();
            foreach (Dictionary<string, object> smr in (List<object>)j["smrs"])
                r[(string)smr["node"]] = smr;
            return r;
        }

        static float F(object o) => (float)(double)o;

        static DateTime Newer(DateTime a, DateTime b) => a > b ? a : b;

        /// <summary>A skinned part of the body from the extracted JSON. Its mesh is kept in Assets/VC/Preview/Meshes and
        /// made again when the JSON or the skeleton is newer (srcTime).</summary>
        static void AddPart(GameObject root, Dictionary<string, Transform> byName, Dictionary<string, object> d, string part,
            string meshName, Material mat, DateTime srcTime)
        {
            var go = new GameObject(part);
            go.transform.SetParent(root.transform, false);
            var boneNames = ((List<object>)d["bones"]).Cast<string>().ToArray();
            Transform fallback = byName.TryGetValue("Head", out var hb) ? hb : byName["Hips"];
            var smrBones = boneNames.Select(n => byName.TryGetValue(n, out var t) ? t : fallback).ToArray();
            string path = $"{PreviewDir}/Meshes/{meshName}.asset";
            var mesh = AssetDatabase.LoadAssetAtPath<Mesh>(path);
            if (mesh != null && File.GetLastWriteTimeUtc(path) < srcTime)
            {
                AssetDatabase.DeleteAsset(path);
                mesh = null;
            }
            if (mesh == null)
            {
                var V = (List<object>)d["verts"];
                var N = (List<object>)d["normals"];
                var UV = (List<object>)d["uv"];
                var BW = (List<object>)d["bw"];
                var BI = (List<object>)d["bi"];
                int n = V.Count;
                var v = new Vector3[n];
                var nr = new Vector3[n];
                var uv = new Vector2[n];
                var bw = new BoneWeight[n];
                for (int i = 0; i < n; i++)
                {
                    var p = (List<object>)V[i];
                    v[i] = new Vector3(F(p[0]), F(p[1]), F(p[2]));
                    var q = (List<object>)N[i];
                    nr[i] = new Vector3(F(q[0]), F(q[1]), F(q[2]));
                    var u = (List<object>)UV[i];
                    uv[i] = new Vector2(F(u[0]), F(u[1]));
                    var x = ((List<object>)BI[i]).Select(o => (int)(double)o).ToArray();
                    // rigid parts (the eyes) have one bone per vertex and no weights
                    var w = i < BW.Count ? ((List<object>)BW[i]).Select(F).ToArray() : x.Select(_ => 1f / x.Length).ToArray();
                    var order = Enumerable.Range(0, Math.Min(4, w.Length)).OrderByDescending(k => w[k]).ToArray();
                    var b = new BoneWeight();
                    if (order.Length > 0) { b.boneIndex0 = x[order[0]]; b.weight0 = w[order[0]]; }
                    if (order.Length > 1) { b.boneIndex1 = x[order[1]]; b.weight1 = w[order[1]]; }
                    if (order.Length > 2) { b.boneIndex2 = x[order[2]]; b.weight2 = w[order[2]]; }
                    if (order.Length > 3) { b.boneIndex3 = x[order[3]]; b.weight3 = w[order[3]]; }
                    bw[i] = b;
                }
                var tris = new List<int>();
                foreach (List<object> t in (List<object>)d["tris"])
                    foreach (object k in t)
                        tris.Add((int)(double)k);
                mesh = new Mesh { name = meshName };
                if (n > 65000)
                    mesh.indexFormat = IndexFormat.UInt32;
                mesh.vertices = v;
                mesh.normals = nr;
                mesh.uv = uv;
                mesh.boneWeights = bw;
                mesh.SetTriangles(tris, 0);
                mesh.RecalculateBounds();
                // bind pose = the freshly built skeleton (the vanilla bind pose; the verts are in that space)
                mesh.bindposes = smrBones.Select(t => t.worldToLocalMatrix * go.transform.localToWorldMatrix).ToArray();
                AssetDatabase.CreateAsset(mesh, path);
            }
            var smr = go.AddComponent<SkinnedMeshRenderer>();
            smr.sharedMesh = mesh;
            smr.bones = smrBones;
            smr.rootBone = byName["Hips"];
            smr.sharedMaterial = mat;
            smr.updateWhenOffscreen = true;
        }

        static Material Mat(string name, Color c, float smooth)
        {
            string path = $"{PreviewDir}/{name}.mat";
            var m = AssetDatabase.LoadAssetAtPath<Material>(path);
            if (m == null)
            {
                m = new Material(Shader.Find("Standard"));
                AssetDatabase.CreateAsset(m, path);
            }
            m.color = c;
            m.SetFloat("_Glossiness", smooth);
            EditorUtility.SetDirty(m);
            return m;
        }

        // ------------------------------------------------------------------ stills

        /// <summary>Renders the preview character from the front, back and left, standing still, mid-stride in a run
        /// and crouched, without and with the AO, into dir. Returns the files written.</summary>
        public static List<string> RenderStills(ArmorPreview pv, string dir, string tag, bool closeups)
        {
            Directory.CreateDirectory(dir);
            var cam = pv.orbit.GetComponent<Camera>();
            var files = new List<string>();
            const int W = 900, H = 1200;
            var rt = new RenderTexture(W, H, 24, RenderTextureFormat.ARGB32, RenderTextureReadWrite.sRGB);
            var tex = new Texture2D(W, H, TextureFormat.RGB24, false);
            var shots = new List<(string name, Motion m, float t, float yaw, float pitch, float dist, float py)>
            {
                ("front", Motion.Still, 0f, 180f, 5f, 3.4f, 1.0f),
                ("back", Motion.Still, 0f, 0f, 5f, 3.4f, 1.0f),
                ("left", Motion.Still, 0f, 90f, 5f, 3.4f, 1.0f),
                ("run", Motion.Run, 0.18f, 150f, 5f, 3.4f, 1.0f),
                ("crouch", Motion.Crouch, 0f, 135f, 12f, 3.0f, 0.75f),
            };
            if (closeups)
                shots.Add(("back_close", Motion.Still, 0f, 20f, 8f, 1.3f, 1.25f));
            try
            {
                pv.Build();
                pv.inPlace = true;
                foreach (var shot in shots)
                {
                    pv.motion = shot.m;
                    pv.Pose(shot.t, 0f);
                    pv.orbit.yaw = shot.yaw;
                    pv.orbit.pitch = shot.pitch;
                    pv.orbit.distance = shot.dist;
                    pv.orbit.pivot = new Vector3(0f, shot.py, 0f);
                    pv.orbit.Apply(pv.orbit.pivot);
                    // outside play mode nothing skins the meshes between renders: draw each in its posed shape
                    var baked = BakePose(pv.transform);
                    try
                    {
                        var variants = new List<(string suffix, bool ao, bool only)> { ("", false, false), ("_ao", true, false) };
                        if (shot.name == "front" || shot.name == "back_close")
                            variants.Add(("_aoonly", true, true));
                        foreach (var v in variants)
                        {
                            pv.ao.enabled = v.ao;
                            pv.ao.aoOnly = v.only;
                            cam.targetTexture = rt;
                            cam.Render();
                            RenderTexture.active = rt;
                            tex.ReadPixels(new Rect(0, 0, W, H), 0, 0);
                            tex.Apply();
                            RenderTexture.active = null;
                            cam.targetTexture = null;
                            string f = Path.Combine(dir, $"{tag}_{shot.name}{v.suffix}.png");
                            File.WriteAllBytes(f, tex.EncodeToPNG());
                            files.Add(f);
                        }
                    }
                    finally
                    {
                        foreach (var (go, smr) in baked)
                        {
                            UnityEngine.Object.DestroyImmediate(go.GetComponent<MeshFilter>().sharedMesh);
                            UnityEngine.Object.DestroyImmediate(go);
                            smr.enabled = true;
                        }
                    }
                }
            }
            finally
            {
                pv.ao.aoOnly = false;
                pv.ao.enabled = false;
                pv.motion = Motion.Still;
                pv.Clear();
                UnityEngine.Object.DestroyImmediate(rt);
                UnityEngine.Object.DestroyImmediate(tex);
            }
            return files;
        }

        /// <summary>Stand-ins for the stills: each drawn skinned mesh baked in the current pose (the skinned renderers
        /// are turned off until the stand-ins go).</summary>
        static List<(GameObject go, SkinnedMeshRenderer smr)> BakePose(Transform root)
        {
            var made = new List<(GameObject, SkinnedMeshRenderer)>();
            foreach (SkinnedMeshRenderer smr in root.GetComponentsInChildren<SkinnedMeshRenderer>(false))
            {
                if (!smr.enabled || smr.sharedMesh == null)
                    continue;
                var m = new Mesh { indexFormat = smr.sharedMesh.indexFormat };
                smr.BakeMesh(m, true);
                var go = new GameObject(smr.name + " (still)") { hideFlags = HideFlags.DontSave };
                go.transform.SetPositionAndRotation(smr.transform.position, smr.transform.rotation);
                go.AddComponent<MeshFilter>().sharedMesh = m;
                var mr = go.AddComponent<MeshRenderer>();
                mr.sharedMaterials = smr.sharedMaterials;
                mr.shadowCastingMode = smr.shadowCastingMode;
                smr.enabled = false;
                made.Add((go, smr));
            }
            return made;
        }

        /// <summary>Batch: Unity.exe -batchmode -quit -projectPath unity -executeMethod VCPreview.ArmorPreviewWindow.RenderBatch
        /// -vcSex male -vcWear "Assets/VC/Packs/VisibleClothing_GhillieArmor|GhillieOutfit;..." -vcOut dir [-vcTag name]
        /// [-vcHead male_white01] [-vcCloseups] [-vcFlipJute]. Needs graphics (no -nographics).</summary>
        public static void RenderBatch()
        {
            string Arg(string n, string def)
            {
                var a = Environment.GetCommandLineArgs();
                int i = Array.IndexOf(a, n);
                return i >= 0 && i + 1 < a.Length ? a[i + 1] : def;
            }
            string sex = Arg("-vcSex", "male");
            var keys = Arg("-vcWear", "").Split(new[] { ';' }, StringSplitOptions.RemoveEmptyEntries).ToList();
            string outDir = Arg("-vcOut", Path.Combine(RepoDir, "previews"));
            bool close = Environment.GetCommandLineArgs().Contains("-vcCloseups");
            var pv = SetupScene(sex, Arg("-vcHead", ""), keys, false);
            pv.flipJuteNormals = Environment.GetCommandLineArgs().Contains("-vcFlipJute");
            Debug.Log($"[VCPreview] wearing {pv.pieces.Count}: " + string.Join(", ", pv.pieces.Select(p =>
                $"{p.prefab.name} (excludes '{p.excludes}', masks {(string.IsNullOrEmpty(p.maskBody) ? "-" : "body")}" +
                $"{(string.IsNullOrEmpty(p.maskHands) ? "" : "+hands")}{(string.IsNullOrEmpty(p.maskFeet) ? "" : "+feet")})")));
            var files = RenderStills(pv, outDir, Arg("-vcTag", "preview_" + sex), close);
            Debug.Log("[VCPreview] wrote " + string.Join(", ", files));
            Debug.Log("[VCPreview] swing copy: " + (SwingCopyState() ?? "current"));
        }

        // ------------------------------------------------------------------ the swing code copy

        /// <summary>The jute swing classes cut out of src/VisibleClothing.cs, as the preview's copy should read.</summary>
        static string SwingCopyText()
        {
            string src = File.ReadAllText(Path.Combine(RepoDir, "src", "VisibleClothing.cs")).Replace("\r\n", "\n");
            string Block(string header)
            {
                int i = src.IndexOf(header, StringComparison.Ordinal);
                if (i < 0)
                    throw new Exception($"src/VisibleClothing.cs: '{header}' not found");
                int start = src.LastIndexOf('\n', i) + 1, depth = 0;
                for (int k = src.IndexOf('{', i); k < src.Length; k++)
                {
                    if (src[k] == '{') depth++;
                    else if (src[k] == '}' && --depth == 0)
                        return src.Substring(start, k + 1 - start) + "\n";
                }
                throw new Exception($"src/VisibleClothing.cs: '{header}' has no end");
            }
            string code = Block("public static class JuteSprings") + "\n" + Block("public class JuteSpringRig");
            string game = GameRefs(code);
            if (game != null)
                throw new Exception("the swing code in src/VisibleClothing.cs now uses " + game + ", which the preview " +
                    "(UnityEngine only) can't compile; a copy with it would stop every Unity build of the project. " +
                    "Keep the swing classes free of game types, or keep the preview's copy as it is.");
            return "// GENERATED COPY of the jute swing code in src/VisibleClothing.cs (JuteSprings, JuteSpringRig), so the armor preview\n" +
                   "// swings the jute exactly like the game. Don't edit it here: edit src/VisibleClothing.cs, then press \"Refresh swing\n" +
                   "// code\" in the preview window (Visible Clothing > Preview Armor), which also tells you when this copy is out of date.\n" +
                   "using System.Collections.Generic;\nusing UnityEngine;\n\nnamespace VisibleClothing\n{\n" +
                   code + "}\n";
        }

        /// <summary>The first game type (from the game's assemblies, not UnityEngine) the code uses, else null. A rough
        /// check on the names the mod uses elsewhere, comments and strings left out.</summary>
        static string GameRefs(string code)
        {
            string bare = Regex.Replace(code, @"//[^\n]*|/\*.*?\*/|""(?:\\.|[^""\\])*""", " ", RegexOptions.Singleline);
            Match m = Regex.Match(bare, @"\b(Log|GameManager|GameStats|GamePrefs|GameUtils|World|Entity\w*|EModel\w*|SDCS\w*|" +
                @"ItemValue|ItemClass|ItemStack|Inventory|XUi\w*|Harmony\w*|Constants|Utils|Vector3i|ConnectionManager|" +
                @"NetPackage\w*|Buff\w*|MinEvent\w*|PassiveEffects|Progression\w*|LocalPlayerUI)\b");
            return m.Success ? "'" + m.Value + "' (a game type)" : null;
        }

        /// <summary>null when the preview's copy matches the DLL source, else what is wrong.</summary>
        static string SwingCopyState()
        {
            try
            {
                string want = SwingCopyText();
                string have = File.Exists(SwingCopy) ? File.ReadAllText(SwingCopy).Replace("\r\n", "\n") : "";
                return want == have ? null
                    : "The jute swing code in src/VisibleClothing.cs changed since the preview copied it: refresh it so the preview swings like the game.";
            }
            catch (Exception e)
            {
                return "Can't check the swing code copy: " + e.Message;
            }
        }
    }
}
