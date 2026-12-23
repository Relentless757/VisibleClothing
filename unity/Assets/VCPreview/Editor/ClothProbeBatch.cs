using System;
using System.IO;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;

namespace VCPreview
{
    /// <summary>Unity.exe -batchmode -projectPath unity -executeMethod VCPreview.ClothProbeBatch.Run -vcPrefab Assets/....prefab
    /// -vcMotion in.bin -vcOut out.bin [-vcCaps bone:radius:height:axis:x:y:z;...]   (no -quit: it plays, then exits by itself)</summary>
    public static class ClothProbeBatch
    {
        static string Arg(string name)
        {
            string[] a = Environment.GetCommandLineArgs();
            int i = Array.IndexOf(a, name);
            return i >= 0 && i + 1 < a.Length ? a[i + 1] : null;
        }

        public static void Run()
        {
            EditorSceneManager.NewScene(NewSceneSetup.EmptyScene, NewSceneMode.Single);
            // keep the statics and the update hook through entering play mode
            EditorSettings.enterPlayModeOptionsEnabled = true;
            EditorSettings.enterPlayModeOptions = EnterPlayModeOptions.DisableDomainReload | EnterPlayModeOptions.DisableSceneReload;
            var go = new GameObject("ClothProbe");
            var p = go.AddComponent<ClothProbe>();
            p.prefab = AssetDatabase.LoadAssetAtPath<GameObject>(Arg("-vcPrefab"));
            if (p.prefab == null)
                throw new Exception("no prefab at " + Arg("-vcPrefab"));
            p.motion = Arg("-vcMotion");
            p.output = Arg("-vcOut");
            p.colliders = Arg("-vcCaps") ?? "";
            p.tune = Arg("-vcTune") ?? "";
            // the renderer has to be seen for its cloth to run
            var cam = new GameObject("cam").AddComponent<Camera>();
            cam.transform.SetParent(go.transform, false);
            cam.transform.localPosition = new Vector3(0, 1.2f, -4f);
            ClothProbe.Done = false;
            ClothProbe.Failed = null;
            double t0 = EditorApplication.timeSinceStartup;
            EditorApplication.update += () =>
            {
                if (ClothProbe.Done || ClothProbe.Failed != null || EditorApplication.timeSinceStartup - t0 > 120)
                {
                    Debug.Log(ClothProbe.Done ? "[VC] cloth probe done" : "[VC] cloth probe FAILED: " + (ClothProbe.Failed ?? "timed out"));
                    EditorSettings.enterPlayModeOptionsEnabled = false;
                    EditorApplication.Exit(ClothProbe.Done ? 0 : 1);
                }
            };
            EditorApplication.EnterPlaymode();
        }
    }
}
