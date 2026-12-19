using UnityEngine;

namespace VCPreview
{
    /// <summary>Screen-space AO on the preview camera (deferred), to see what a mod like Torch's GTAO does to the
    /// armor. Runs after the opaque and alpha-cut geometry (the jute), before glass.</summary>
    [ExecuteAlways]
    [RequireComponent(typeof(Camera))]
    public class PreviewAO : MonoBehaviour
    {
        public Shader shader;
        [Tooltip("How far each pixel looks for things that block its sky (m)")]
        public float radius = 0.35f;
        [Range(0f, 2f)] public float intensity = 1f;
        [Tooltip("Show the AO alone (white = open, black = blocked)")]
        public bool aoOnly;

        Material mat;
        Camera cam;

        void OnEnable()
        {
            cam = GetComponent<Camera>();
            cam.depthTextureMode |= DepthTextureMode.Depth;
        }

        void OnDisable()
        {
            if (mat != null)
                DestroyImmediate(mat);
            mat = null;
        }

        [ImageEffectOpaque]
        void OnRenderImage(RenderTexture src, RenderTexture dst)
        {
            if (shader == null)
                shader = Shader.Find("Hidden/VCPreview/AO");
            if (shader == null || !shader.isSupported || cam == null || cam.actualRenderingPath != RenderingPath.DeferredShading)
            {
                Graphics.Blit(src, dst);
                return;
            }
            if (mat == null)
                mat = new Material(shader) { hideFlags = HideFlags.HideAndDontSave };
            mat.SetMatrix("_Proj", cam.projectionMatrix);
            mat.SetMatrix("_WorldToView", cam.worldToCameraMatrix);
            mat.SetFloat("_Radius", radius);
            mat.SetFloat("_Intensity", intensity);
            mat.SetFloat("_AOOnly", aoOnly ? 1f : 0f);
            var ao = RenderTexture.GetTemporary(src.width, src.height, 0, RenderTextureFormat.R8);
            Graphics.Blit(src, ao, mat, 0);
            mat.SetTexture("_AOTex", ao);
            Graphics.Blit(src, dst, mat, 1);
            RenderTexture.ReleaseTemporary(ao);
        }
    }
}
