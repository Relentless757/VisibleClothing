// Jute strand cards in the armor preview: alpha-cut at 0.5, matte, drawn from both sides like the game's material
// (the mod DLL draws "VCJute_*" with Game/Character, _Cull 0). Back faces keep the vertex normal (no flip), so the
// lighting and the deferred normals that screen-space AO reads are the same from both sides, as in the game.
// _FlipNormals turns every jute normal around: a test of what screen-space AO does with normals that face the body
// (Ghillie 0.3.1's jute went black under Torch's GTAO that way).
Shader "VCPreview/Jute"
{
    Properties
    {
        _MainTex ("Albedo (alpha = strand)", 2D) = "white" {}
        _Color ("Color", Color) = (1, 1, 1, 1)
        _Cutoff ("Alpha cutoff", Range(0, 1)) = 0.5
        _Glossiness ("Smoothness", Range(0, 1)) = 0.08
        [Toggle] _FlipNormals ("Flip normals (AO test)", Float) = 0
    }
    SubShader
    {
        Tags { "Queue" = "AlphaTest" "RenderType" = "TransparentCutout" "IgnoreProjector" = "True" }
        Cull Off
        CGPROGRAM
        #pragma surface surf Standard fullforwardshadows alphatest:_Cutoff addshadow vertex:vert
        #pragma target 3.0
        sampler2D _MainTex;
        fixed4 _Color;
        half _Glossiness;
        float _FlipNormals;
        struct Input { float2 uv_MainTex; };
        void vert(inout appdata_full v)
        {
            if (_FlipNormals > 0.5)
                v.normal = -v.normal;
        }
        void surf(Input IN, inout SurfaceOutputStandard o)
        {
            fixed4 c = tex2D(_MainTex, IN.uv_MainTex) * _Color;
            o.Albedo = c.rgb;
            o.Alpha = c.a;
            o.Smoothness = _Glossiness;
            o.Metallic = 0;
        }
        ENDCG
    }
    Fallback "Legacy Shaders/Transparent/Cutout/VertexLit"
}
