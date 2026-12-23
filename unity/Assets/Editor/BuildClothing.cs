// Builds the Visible Clothing gear prefabs from <root>/Data/*.json and packs them into one AssetBundle.
// Batch:  Unity.exe -batchmode -quit -projectPath <unity> -executeMethod BuildClothing.Build
//         [-vcRoot Assets/VC/Packs/<name>] [-vcBundle <name>.unity3d]      (clothing packs; default: the base mod)
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.RegularExpressions;
using UnityEditor;
using UnityEngine;

public static class BuildClothing
{
    static string Root = "Assets/VC";
    static string BundleName = "visibleclothing.unity3d";

    static string Arg(string name, string fallback)
    {
        var a = Environment.GetCommandLineArgs();
        int i = Array.IndexOf(a, name);
        return i >= 0 && i + 1 < a.Length ? a[i + 1] : fallback;
    }

    [Serializable] class Sub { public string texture; public int[] tris; }

    [Serializable]
    class MeshData
    {
        public float[] verts, normals, uv, boneW;
        public float[] clip;  // optional: 1 = vertex removed in first person (game reads vertex color r)
        public float[] cloth; // optional (cloth child): per-vertex freedom, 0 = pinned .. 1 = maxDistance
        public string[] shapeNames;   // optional (hats): one blend shape per head variant, e.g. "asian02"
        public float[] shapeDeltas;   // shapeNames.Length * vertexCount * 3
        public int[] boneIdx;
        public Sub[] subs;
    }

    [Serializable]
    class Child : MeshData
    {
        public string name;         // "strings" (T1 drawstrings, pinned by height) or "drape" (per-vertex cloth[])
        public float maxDistance;   // drape: how far a freedom-1 vertex may swing from its skinned place (m)
        public float solver;        // drape, optional: solver steps per second
        public bool inertiaSet;     // drape, optional: velocityScale and accelerationScale say how much of the player's motion the cloth feels
        public float velocityScale, accelerationScale;
    }

    [Serializable]
    class Garment : MeshData
    {
        public string prefab, part, sex;
        public string[] boneNames;
        public Child child;   // optional cloth-simulated piece (drawstrings, a helmet's nape drape)
        public Child[] cloths; // more cloth pieces, each its own renderer (a cape next to a coat's skirt)
        public MeshData jute; // optional jute strand cards (tools/jute_cards.py): static child, alpha-cut material
        public Spring[] springs; // optional jute swing bones (tools/pack_unity.py jute_springs), moved by the DLL
    }

    [Serializable]
    class Spring
    {
        public string name, parent;   // "VCJ_<item>_<n>", the body bone it hangs from
        public float[] pos, up, fwd;  // prefab (= bind world) space: the card roots' mean, down the cards, out
        public float len;             // the cards' mean length: the child "<name>_tip" sits there
    }

    [Serializable]
    class Skeleton
    {
        public string[] names;
        public int[] parents;
        public float[] pos, rot, scl;
    }

    [MenuItem("Visible Clothing/Build")]
    public static void Build()
    {
        Root = Arg("-vcRoot", "Assets/VC");
        BundleName = Arg("-vcBundle", "visibleclothing.unity3d");
        Directory.CreateDirectory(Root + "/Gen");
        ImportTextures();
        var skel = new Dictionary<string, Skeleton>();
        foreach (var sex in new[] { "male", "female" })
            skel[sex] = JsonUtility.FromJson<Skeleton>(File.ReadAllText($"{Root}/Data/skeleton_{sex}.json"));

        var prefabs = new List<string>();
        foreach (var file in Directory.GetFiles(Root + "/Data", "*.json"))
        {
            string fn = Path.GetFileName(file);
            if (fn.StartsWith("skeleton_") || fn.StartsWith("_"))
                continue;
            var g = JsonUtility.FromJson<Garment>(File.ReadAllText(file));
            prefabs.Add(MakePrefab(g, skel[g.sex.ToLowerInvariant()]));
        }
        AssetDatabase.SaveAssets();

        foreach (var p in prefabs)
            AssetImporter.GetAtPath(p).SetAssetBundleNameAndVariant(BundleName, "");
        var outDir = Path.GetFullPath(Path.Combine(Application.dataPath, "..", "BundleOut"));
        Directory.CreateDirectory(outDir);
        // only this bundle (the project may hold the base mod and several clothing packs)
        var build = new AssetBundleBuild { assetBundleName = BundleName, assetNames = prefabs.ToArray() };
        BuildPipeline.BuildAssetBundles(outDir, new[] { build },
            BuildAssetBundleOptions.ChunkBasedCompression | BuildAssetBundleOptions.StrictMode, BuildTarget.StandaloneWindows64);
        Debug.Log($"[VC] built {prefabs.Count} prefabs -> {outDir}/{BundleName}");
    }

    static void ImportTextures()
    {
        AssetDatabase.Refresh();
        // max size per texture from tools/pack_unity.py (outfits 4K, head / hands / feet 2K, RMOE half); no hint: 2048, RMOE 1024
        var sizes = new Dictionary<string, int>();
        var hint = Root + "/Data/_textures.json";
        if (File.Exists(hint))
            foreach (Match m in Regex.Matches(File.ReadAllText(hint), @"""([^""]+)""\s*:\s*(\d+)"))
                sizes[m.Groups[1].Value] = int.Parse(m.Groups[2].Value);
        if (!Directory.Exists(Root + "/Textures"))
            return;
        foreach (var path in Directory.GetFiles(Root + "/Textures", "*.png"))
        {
            var ti = (TextureImporter)AssetImporter.GetAtPath(path.Replace('\\', '/'));
            string fn = Path.GetFileNameWithoutExtension(path);
            bool normal = fn.EndsWith("_n"), rmoe = fn.EndsWith("_rmoe"), glass = fn.EndsWith("_glass");
            if (fn.EndsWith("_zones") || fn.EndsWith("_tone"))
            {
                ImportDyeMap(ti, fn.EndsWith("_tone"), sizes.TryGetValue(fn, out int ds) ? ds : 1024);
                continue;
            }
            bool jute = fn.EndsWith("_jute");   // strand atlas (tools/jute_texture.py): alpha = strand coverage, cut at 0.5
            // hats, gloves and socks are small on screen: 1K is plenty; roughness/metal/occlusion is low frequency
            int max = sizes.TryGetValue(fn, out int sz) ? sz : (rmoe ? 1024 : 2048);
            var type = normal ? TextureImporterType.NormalMap : TextureImporterType.Default;
            if (ti.textureType == type && ti.maxTextureSize == max && ti.anisoLevel == 8 && ti.alphaIsTransparency == (glass || jute)
                && ti.mipMapsPreserveCoverage == jute
                && ti.textureCompression == TextureImporterCompression.CompressedHQ && ti.sRGBTexture == !(normal || rmoe))
                continue;
            ti.textureType = type;
            ti.sRGBTexture = !(normal || rmoe);
            ti.alphaSource = rmoe || glass || jute ? TextureImporterAlphaSource.FromInput : TextureImporterAlphaSource.None;
            ti.alphaIsTransparency = glass || jute;   // see-through parts (prep_textures.py <Item>_glass.png): alpha = opacity
            // thin strands must not thin out and vanish in the smaller mips: keep the cut-out area per mip level
            ti.mipMapsPreserveCoverage = jute;
            ti.alphaTestReferenceValue = 0.5f;
            ti.mipmapEnabled = true;
            ti.anisoLevel = 8;                       // fabric seen at grazing angles stays sharp
            ti.maxTextureSize = max;
            ti.textureCompression = TextureImporterCompression.CompressedHQ;
            ti.SaveAndReimport();
        }
    }

    /// <summary>
    /// Dye maps (tools/dye_maps.py): which dye slot a spot belongs to (four channels) and how bright its cloth is by itself
    /// (one channel). Numbers, not colors: linear, and only read by the painter (VCDye.shader).
    /// </summary>
    static void ImportDyeMap(TextureImporter ti, bool tone, int max)
    {
        var type = tone ? TextureImporterType.SingleChannel : TextureImporterType.Default;
        if (ti.textureType == type && ti.maxTextureSize == max && !ti.sRGBTexture && ti.textureCompression == TextureImporterCompression.CompressedHQ)
            return;
        ti.textureType = type;
        if (tone)
        {
            var st = new TextureImporterSettings();
            ti.ReadTextureSettings(st);
            st.singleChannelComponent = TextureImporterSingleChannelComponent.Red;
            ti.SetTextureSettings(st);
        }
        ti.sRGBTexture = false;
        ti.alphaSource = tone ? TextureImporterAlphaSource.None : TextureImporterAlphaSource.FromInput;
        ti.alphaIsTransparency = false;
        ti.mipmapEnabled = true;
        ti.maxTextureSize = max;
        ti.textureCompression = TextureImporterCompression.CompressedHQ;
        ti.SaveAndReimport();
    }

    /// <summary>The dye maps ride where Standard has unused slots; the DLL's GearDyes.Register reads them back.</summary>
    static void SetDyeMaps(Material mat, string texName)
    {
        mat.SetTexture("_DetailAlbedoMap", AssetDatabase.LoadAssetAtPath<Texture2D>($"{Root}/Textures/{texName}_zones.png"));
        mat.SetTexture("_ParallaxMap", AssetDatabase.LoadAssetAtPath<Texture2D>($"{Root}/Textures/{texName}_tone.png"));
        mat.DisableKeyword("_DETAIL_MULX2");
        mat.DisableKeyword("_PARALLAXMAP");
    }

    /// <summary>
    /// The painter for dyed gear: a material with VCDye.shader, in its own small bundle for the mod's Resources folder. The dye
    /// maps of the mod's own clothing (tools/dye_maps.py clothing) lie next to it, so the big clothing bundle stays as it is.
    /// </summary>
    public static void BuildDyePainter()
    {
        const string path = "Assets/VCDye/VCDye.mat";
        AssetDatabase.Refresh();
        var shader = AssetDatabase.LoadAssetAtPath<Shader>("Assets/VCDye/VCDye.shader");
        var mat = AssetDatabase.LoadAssetAtPath<Material>(path);
        if (mat == null)
            AssetDatabase.CreateAsset(mat = new Material(shader), path);
        mat.shader = shader;
        EditorUtility.SetDirty(mat);
        AssetDatabase.SaveAssets();
        var maps = Directory.Exists("Assets/VCDye/Clothing") ? Directory.GetFiles("Assets/VCDye/Clothing", "*.png") : new string[0];
        maps = maps.Select(f => f.Replace('\\', '/')).OrderBy(f => f, StringComparer.Ordinal).ToArray();
        foreach (string f in maps)
            ImportDyeMap((TextureImporter)AssetImporter.GetAtPath(f), f.EndsWith("_tone.png"), 1024);
        OneBundle("vc_dye.unity3d", new[] { path }.Concat(maps).ToArray());
    }

    /// <summary>A folder of camo tiles (-vcRoot, copied there by tools/build_camos.py) as one bundle (-vcBundle).</summary>
    public static void BuildCamos()
    {
        Root = Arg("-vcRoot", "Assets/VC/Packs/Camos");
        AssetDatabase.Refresh();
        var files = Directory.GetFiles(Root, "*.png").Select(f => f.Replace('\\', '/')).OrderBy(f => f, StringComparer.Ordinal).ToArray();
        foreach (string f in files)
        {
            var ti = (TextureImporter)AssetImporter.GetAtPath(f);
            ti.sRGBTexture = true;
            ti.alphaSource = TextureImporterAlphaSource.None;
            ti.wrapMode = TextureWrapMode.Repeat;
            ti.filterMode = FilterMode.Trilinear;
            ti.mipmapEnabled = true;
            ti.anisoLevel = 4;
            ti.maxTextureSize = 1024;
            ti.textureCompression = TextureImporterCompression.CompressedHQ;
            ti.SaveAndReimport();
        }
        OneBundle(Arg("-vcBundle", "camos.unity3d"), files);
    }

    static void OneBundle(string name, params string[] assets)
    {
        var outDir = Path.GetFullPath(Path.Combine(Application.dataPath, "..", "BundleOut"));
        Directory.CreateDirectory(outDir);
        var build = new AssetBundleBuild { assetBundleName = name, assetNames = assets };
        var done = BuildPipeline.BuildAssetBundles(outDir, new[] { build },
            BuildAssetBundleOptions.ChunkBasedCompression | BuildAssetBundleOptions.StrictMode, BuildTarget.StandaloneWindows64);
        if (done == null)
            throw new Exception("bundle " + name + " failed");
        Debug.Log($"[VC] built {assets.Length} assets -> {outDir}/{name}");
    }

    /// <summary>
    /// Unity Standard material named "VC_*". It is only the fallback: at runtime the mod DLL copies a vanilla
    /// Game/Character (or Game/CharacterCloth) material and plugs these textures in (_MainTex -> _Albedo,
    /// _BumpMap -> _Normal, _DetailMask -> _RMOE). _DetailMask is unused by Standard without detail maps.
    /// </summary>
    /// <summary>
    /// See-through parts (a helmet visor): texture "<Item>_glass" (RGBA, alpha = opacity) gets a Standard material in
    /// Transparent mode named "VCGlass_*". The DLL only converts "VC_*" materials to the game's opaque character
    /// shader, so this one stays Standard: glossy, specular highlights kept, drawn after the opaque gear.
    /// </summary>
    static Material GetGlassMaterial(string texName)
    {
        var path = $"{Root}/Gen/VCGlass_{texName}.mat";
        var mat = AssetDatabase.LoadAssetAtPath<Material>(path);
        if (mat == null)
        {
            mat = new Material(Shader.Find("Standard"));
            AssetDatabase.CreateAsset(mat, path);
        }
        mat.SetTexture("_MainTex", AssetDatabase.LoadAssetAtPath<Texture2D>($"{Root}/Textures/{texName}.png"));
        mat.SetColor("_Color", Color.white);
        mat.SetTexture("_BumpMap", null);
        mat.DisableKeyword("_NORMALMAP");
        mat.SetTexture("_MetallicGlossMap", null);
        mat.DisableKeyword("_METALLICGLOSSMAP");
        mat.SetFloat("_Mode", 3f);   // Transparent: alpha fades the albedo, reflections stay
        mat.SetOverrideTag("RenderType", "Transparent");
        mat.SetInt("_SrcBlend", (int)UnityEngine.Rendering.BlendMode.One);
        mat.SetInt("_DstBlend", (int)UnityEngine.Rendering.BlendMode.OneMinusSrcAlpha);
        mat.SetInt("_ZWrite", 0);
        mat.DisableKeyword("_ALPHATEST_ON");
        mat.DisableKeyword("_ALPHABLEND_ON");
        mat.EnableKeyword("_ALPHAPREMULTIPLY_ON");
        mat.renderQueue = (int)UnityEngine.Rendering.RenderQueue.Transparent;
        mat.SetFloat("_Glossiness", 0.92f);
        mat.SetFloat("_Metallic", 0f);
        mat.SetShaderPassEnabled("ShadowCaster", false);   // no stippled visor shadow on the face
        EditorUtility.SetDirty(mat);
        return mat;
    }

    /// <summary>
    /// Jute strand cards (tools/jute_cards.py): texture "<Item>_jute" (RGBA strand atlas) gets a Standard material in
    /// Cutout mode named "VCJute_*" (left Standard by the DLL, like the glass): alpha-tested at 0.5, matte, casting
    /// shadows with the strands' outline. The cards are built two-sided (pack_unity.py), so the default back-face
    /// culling stays.
    /// </summary>
    static Material GetJuteMaterial(string texName)
    {
        var path = $"{Root}/Gen/VCJute_{texName}.mat";
        var mat = AssetDatabase.LoadAssetAtPath<Material>(path);
        if (mat == null)
        {
            mat = new Material(Shader.Find("Standard"));
            AssetDatabase.CreateAsset(mat, path);
        }
        mat.SetTexture("_MainTex", AssetDatabase.LoadAssetAtPath<Texture2D>($"{Root}/Textures/{texName}.png"));
        // RMOE (tools/pack_unity.py jute_rmoe) for the game's shader, which the DLL swaps in (Standard is a fallback)
        mat.SetTexture("_DetailMask", AssetDatabase.LoadAssetAtPath<Texture2D>($"{Root}/Textures/{texName}_rmoe.png"));
        SetDyeMaps(mat, texName);
        mat.SetColor("_Color", Color.white);
        mat.SetTexture("_BumpMap", null);
        mat.DisableKeyword("_NORMALMAP");
        mat.SetTexture("_MetallicGlossMap", null);
        mat.DisableKeyword("_METALLICGLOSSMAP");
        mat.SetFloat("_Mode", 1f);   // Cutout
        mat.SetOverrideTag("RenderType", "TransparentCutout");
        mat.SetInt("_SrcBlend", (int)UnityEngine.Rendering.BlendMode.One);
        mat.SetInt("_DstBlend", (int)UnityEngine.Rendering.BlendMode.Zero);
        mat.SetInt("_ZWrite", 1);
        mat.EnableKeyword("_ALPHATEST_ON");
        mat.DisableKeyword("_ALPHABLEND_ON");
        mat.DisableKeyword("_ALPHAPREMULTIPLY_ON");
        mat.SetFloat("_Cutoff", 0.5f);
        mat.renderQueue = (int)UnityEngine.Rendering.RenderQueue.AlphaTest;
        mat.SetFloat("_Glossiness", 0.08f);   // dry fiber
        mat.SetFloat("_Metallic", 0f);
        mat.SetShaderPassEnabled("ShadowCaster", true);
        EditorUtility.SetDirty(mat);
        return mat;
    }

    static Material GetMaterial(string texName, string variant = "")
    {
        if (texName.EndsWith("_glass"))
            return GetGlassMaterial(texName);
        if (texName.EndsWith("_jute"))
            return GetJuteMaterial(texName);
        var path = $"{Root}/Gen/VC_{texName}{variant}.mat";
        var mat = AssetDatabase.LoadAssetAtPath<Material>(path);
        if (mat == null)
        {
            mat = new Material(Shader.Find("Standard"));
            AssetDatabase.CreateAsset(mat, path);
        }
        mat.SetTexture("_MainTex", AssetDatabase.LoadAssetAtPath<Texture2D>($"{Root}/Textures/{texName}.png"));
        var nrm = AssetDatabase.LoadAssetAtPath<Texture2D>($"{Root}/Textures/{texName}_n.png");
        mat.SetTexture("_BumpMap", nrm);
        mat.SetFloat("_BumpScale", 1f);
        if (nrm) mat.EnableKeyword("_NORMALMAP"); else mat.DisableKeyword("_NORMALMAP");
        mat.SetTexture("_DetailMask", AssetDatabase.LoadAssetAtPath<Texture2D>($"{Root}/Textures/{texName}_rmoe.png"));
        SetDyeMaps(mat, texName);
        mat.SetTexture("_MetallicGlossMap", null);
        mat.DisableKeyword("_METALLICGLOSSMAP");
        // opaque: the garment geometry itself carries the shape (holes, straps, cuffs)
        mat.SetFloat("_Mode", 0f);
        mat.SetOverrideTag("RenderType", "Opaque");
        mat.DisableKeyword("_ALPHATEST_ON");
        mat.renderQueue = -1;
        mat.SetFloat("_Glossiness", 0.2f);
        mat.SetFloat("_Metallic", 0f);
        EditorUtility.SetDirty(mat);
        return mat;
    }

    static SkinnedMeshRenderer AddSkinned(GameObject go, MeshData g, string meshName, Transform[] smrBones, Transform rootBone,
        string matVariant = "")
    {
        int n = g.verts.Length / 3;
        var mesh = new Mesh { name = meshName };
        if (n > 65000) mesh.indexFormat = UnityEngine.Rendering.IndexFormat.UInt32;
        var v = new Vector3[n]; var nr = new Vector3[n]; var uv = new Vector2[n]; var bw = new BoneWeight[n];
        for (int i = 0; i < n; i++)
        {
            v[i] = new Vector3(g.verts[i * 3], g.verts[i * 3 + 1], g.verts[i * 3 + 2]);
            nr[i] = new Vector3(g.normals[i * 3], g.normals[i * 3 + 1], g.normals[i * 3 + 2]);
            uv[i] = new Vector2(g.uv[i * 2], g.uv[i * 2 + 1]);
            int o = i * 4;
            bw[i] = new BoneWeight
            {
                boneIndex0 = g.boneIdx[o], weight0 = g.boneW[o],
                boneIndex1 = g.boneIdx[o + 1], weight1 = g.boneW[o + 1],
                boneIndex2 = g.boneIdx[o + 2], weight2 = g.boneW[o + 2],
                boneIndex3 = g.boneIdx[o + 3], weight3 = g.boneW[o + 3],
            };
        }
        mesh.vertices = v; mesh.normals = nr; mesh.uv = uv; mesh.boneWeights = bw;
        if (g.clip != null && g.clip.Length == n)
            mesh.colors = g.clip.Select(c => new Color(c, 0f, 0f, 1f)).ToArray();
        mesh.subMeshCount = g.subs.Length;
        for (int i = 0; i < g.subs.Length; i++) mesh.SetTriangles(g.subs[i].tris, i);
        mesh.RecalculateTangents();
        mesh.RecalculateBounds();
        if (g.shapeNames != null && g.shapeDeltas != null && g.shapeDeltas.Length == g.shapeNames.Length * n * 3)
            for (int s = 0; s < g.shapeNames.Length; s++)
            {
                var dv = new Vector3[n];
                for (int i = 0; i < n; i++)
                {
                    int o = (s * n + i) * 3;
                    dv[i] = new Vector3(g.shapeDeltas[o], g.shapeDeltas[o + 1], g.shapeDeltas[o + 2]);
                }
                mesh.AddBlendShapeFrame(g.shapeNames[s], 100f, dv, null, null);
            }
        // bind pose = current pose of the freshly built skeleton (it is the vanilla bind pose)
        mesh.bindposes = smrBones.Select(b => b.worldToLocalMatrix * go.transform.localToWorldMatrix).ToArray();
        AssetDatabase.CreateAsset(mesh, $"{Root}/Gen/{meshName}.asset");

        var smr = go.AddComponent<SkinnedMeshRenderer>();
        smr.sharedMesh = mesh;
        smr.bones = smrBones;
        smr.rootBone = rootBone;
        smr.sharedMaterials = g.subs.Select(x => GetMaterial(x.texture, matVariant)).ToArray();
        smr.updateWhenOffscreen = true;
        return smr;
    }

    /// <summary>Drawstrings: pinned where they leave the waistband, free to swing toward the tips. A drape (a canvas
    /// flap: stiffer, heavier) takes each vertex's freedom from the fitting file instead.</summary>
    static void AddCloth(GameObject go, Mesh mesh, Child c)
    {
        bool drape = c.cloth != null && c.cloth.Length == mesh.vertexCount && c.maxDistance > 0f;
        if (c.name != "strings" && !drape)
            throw new Exception($"{go.name}: drape without usable per-vertex freedom ({c.cloth?.Length ?? 0} values for " +
                                $"{mesh.vertexCount} vertices, maxDistance {c.maxDistance})");
        var cloth = go.AddComponent<Cloth>();
        cloth.stretchingStiffness = 0.95f;
        cloth.bendingStiffness = 0.25f;
        cloth.damping = 0.25f;
        cloth.useGravity = true;
        cloth.friction = 0.5f;
        cloth.worldVelocityScale = 0.6f;
        cloth.worldAccelerationScale = 0.9f;
        cloth.useTethers = true;
        cloth.sleepThreshold = 0.001f;
        if (drape)
        {
            cloth.stretchingStiffness = 1f;
            cloth.bendingStiffness = 0.6f;
            cloth.damping = 0.35f;
            cloth.friction = 0.4f;
            cloth.worldVelocityScale = 0.5f;
            cloth.worldAccelerationScale = 0.8f;
            if (c.solver > 0f)
                cloth.clothSolverFrequency = c.solver;
            if (c.inertiaSet)
            {
                cloth.worldVelocityScale = c.velocityScale;
                cloth.worldAccelerationScale = c.accelerationScale;
            }
        }

        // cloth particles = mesh vertices welded by position, in first-seen order
        var uniq = new List<Vector3>();
        var seen = new Dictionary<Vector3, int>();
        var verts = mesh.vertices;
        var free = new List<float>();
        for (int i = 0; i < verts.Length; i++)
            if (!seen.ContainsKey(verts[i])) { seen[verts[i]] = uniq.Count; uniq.Add(verts[i]); free.Add(drape ? c.cloth[i] : 0f); }
        var co = cloth.coefficients;
        if (drape)
        {
            if (co.Length != uniq.Count)
                throw new Exception($"{go.name}: {co.Length} cloth particles vs {uniq.Count} distinct vertex positions");
            // particle i = distinct mesh position i in first-seen order (what the drawstrings rely on too). Unity's
            // cloth.vertices come in another space (skinned, world), so check the order by shape instead: if it holds,
            // the distance between particles i and j is a fixed multiple of the distance between positions i and j
            // (any rotation, translation or uniform scale keeps that ratio). A wrong order would scramble the pins.
            var at = cloth.vertices;
            if (at == null || at.Length != co.Length)
                throw new Exception($"{go.name}: cloth.vertices gives {at?.Length ?? 0} positions for {co.Length} particles");
            double sr = 0, sr2 = 0; int pairs = 0;
            for (int i = 0; i < co.Length; i++)
            {
                int j = (i * 7919 + 13) % co.Length;
                float du = (uniq[i] - uniq[j]).magnitude;
                if (du < 1e-3f) continue;
                double r = (at[i] - at[j]).magnitude / du;
                sr += r; sr2 += r * r; pairs++;
            }
            double mean = sr / Math.Max(1, pairs), sd = Math.Sqrt(Math.Max(0, sr2 / Math.Max(1, pairs) - mean * mean));
            if (pairs < 10 || mean < 1e-6 || sd / mean > 1e-3)
                throw new Exception($"{go.name}: cloth particle order doesn't follow the mesh (distance ratio {mean:0.####} " +
                                    $"+- {sd:0.####} over {pairs} pairs): the per-vertex freedom would land on wrong particles");
            for (int i = 0; i < co.Length; i++)
            {
                co[i].maxDistance = Mathf.Clamp01(free[i]) * c.maxDistance;
                // no sinking under the skinned surface: the flap was fitted clear of the outfit and the head
                co[i].collisionSphereDistance = 0.002f;
            }
            Debug.Log($"[VC] cloth {go.name}: particle order checked by shape (distance ratio {mean:0.####} +- {sd:0.######}, " +
                      $"{pairs} pairs)");
            cloth.coefficients = co;
            Debug.Log($"[VC] cloth {go.name}: drape, {co.Length} particles, {co.Count(x => x.maxDistance <= 0f)} pinned, " +
                      $"max {c.maxDistance:0.###} m");
            return;
        }
        var pos = cloth.vertices != null && cloth.vertices.Length == co.Length ? cloth.vertices : uniq.ToArray();
        if (pos.Length != co.Length)
            Debug.LogWarning($"[VC] cloth {go.name}: {co.Length} coefficients vs {pos.Length} positions; mapping by index");
        float top = pos.Max(p => p.y);
        for (int i = 0; i < co.Length; i++)
        {
            float y = i < pos.Length ? pos[i].y : top;
            float t = Mathf.Clamp01((top - y - 0.012f) / 0.10f);   // first ~1 cm under the knot stays put
            co[i].maxDistance = t * t * 0.07f;
            co[i].collisionSphereDistance = 0.005f;
        }
        cloth.coefficients = co;
        Debug.Log($"[VC] cloth {go.name}: {co.Length} particles, {co.Count(c => c.maxDistance == 0)} pinned");
    }

    static string MakePrefab(Garment g, Skeleton s)
    {
        var root = new GameObject(g.prefab);
        // skeleton: Origin and below, in the vanilla bind pose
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
        foreach (var b in bones) byName[b.name] = b;
        // jute swing bones: extra bones under the body bones. The game copies them into the character's skeleton
        // (SDCSUtils.MatchRigs: the GearBoneMap below lists them, they are in the jute's bones) and the DLL swings them.
        if (g.springs != null)
            foreach (var sp in g.springs)
            {
                if (!byName.TryGetValue(sp.parent, out var par))
                    throw new Exception($"{g.prefab}: swing bone {sp.name}: parent {sp.parent} not in skeleton");
                var t = new GameObject(sp.name).transform;
                t.SetParent(par, false);
                t.position = new Vector3(sp.pos[0], sp.pos[1], sp.pos[2]);
                t.rotation = Quaternion.LookRotation(new Vector3(sp.fwd[0], sp.fwd[1], sp.fwd[2]),
                                                     new Vector3(sp.up[0], sp.up[1], sp.up[2]));
                var tip = new GameObject(sp.name + "_tip").transform;
                tip.SetParent(t, false);
                tip.position = t.position + t.up * sp.len;
                byName[sp.name] = t;
            }

        var partGo = new GameObject(g.part);
        partGo.transform.SetParent(root.transform, false);
        partGo.transform.SetSiblingIndex(0);
        var smrBones = g.boneNames.Select(b =>
        {
            if (!byName.TryGetValue(b, out var t)) throw new Exception($"{g.prefab}: bone {b} not in skeleton");
            return t;
        }).ToArray();
        AddSkinned(partGo, g, g.prefab, smrBones, byName["Hips"]);

        // GearBoneMap: the game's own component (the stub in Assets/Scripts resolves to Assembly-CSharp's class at
        // runtime). Lists the bones this part is skinned to, which silences "No GearBoneMap found" and is what
        // SDCSUtils.CollectRequiredNamesForSlot reads.
        var map = root.AddComponent<GearBoneMap>();
        map.parts.Add(new GearBoneMap.PartBones { partName = g.part, bones = smrBones.Concat(new[] { byName["Hips"] }).Distinct().ToList() });

        foreach (Child c in new[] { g.child }.Concat(g.cloths ?? new Child[0]))
        {
            if (c == null || c.verts == null || c.verts.Length == 0)
                continue;
            // Stitch() instantiates the part with its children and remaps every child SMR's bones, and wires
            // any Cloth it finds to the rig's capsule colliders, the same way vanilla gear cloth works.
            var cg = new GameObject(g.part + "_" + c.name);
            cg.transform.SetParent(partGo.transform, false);
            var csmr = AddSkinned(cg, c, g.prefab + "_" + c.name, smrBones, byName["Hips"], "_cloth");
            AddCloth(cg, csmr.sharedMesh, c);
        }

        if (g.jute != null && g.jute.verts != null && g.jute.verts.Length > 0)
        {
            // jute strand cards: a plain skinned child (no Cloth). Its own renderer, so in first person the DLL's
            // fallback (StitchPatch) strips the cards tied on near the neck by their vertex colors.
            var jg = new GameObject(g.part + "_jute");
            jg.transform.SetParent(partGo.transform, false);
            AddSkinned(jg, g.jute, g.prefab + "_jute", smrBones, byName["Hips"]);
        }

        var path = $"{Root}/Gen/{g.prefab}.prefab";
        PrefabUtility.SaveAsPrefabAsset(root, path);
        UnityEngine.Object.DestroyImmediate(root);
        return path;
    }
}
