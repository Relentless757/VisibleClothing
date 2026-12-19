// Screen-space ambient occlusion for the armor preview, in the spirit of Torch's GTAO: each pixel looks into the
// hemisphere around its normal (the deferred G-buffer's, the same normals the game's AO reads) and darkens where the
// depth buffer has geometry in that hemisphere. A surface whose normal points into the body looks into the body and
// turns black: that is how wrong jute normals showed up in the game.
Shader "Hidden/VCPreview/AO"
{
    Properties { _MainTex ("", 2D) = "white" {} }
    CGINCLUDE
    #include "UnityCG.cginc"
    sampler2D _MainTex;
    sampler2D _CameraDepthTexture;
    sampler2D _CameraGBufferTexture2;   // world normal * 0.5 + 0.5
    sampler2D _AOTex;
    float4 _AOTex_TexelSize;
    float4x4 _Proj;          // the camera's projection (OpenGL convention: view space looks down -z)
    float4x4 _WorldToView;
    float _Radius, _Intensity, _AOOnly;

    struct v2f { float4 pos : SV_POSITION; float2 uv : TEXCOORD0; };
    v2f vert(appdata_img v)
    {
        v2f o;
        o.pos = UnityObjectToClipPos(v.vertex);
        o.uv = v.texcoord;
        return o;
    }

    float EyeDepth(float2 uv) { return LinearEyeDepth(SAMPLE_DEPTH_TEXTURE(_CameraDepthTexture, uv)); }

    float3 ViewPos(float2 uv, float d)
    {
        float2 ndc = uv * 2 - 1;
        return float3(ndc.x * d / _Proj._m00, ndc.y * d / _Proj._m11, -d);
    }

    // interleaved gradient noise: a different rotation of the sample set per pixel, smoothed by the blur pass
    float Noise(float2 px) { return frac(52.9829189 * frac(dot(px, float2(0.06711056, 0.00583715)))); }

    float4 fragAO(v2f i) : SV_Target
    {
        float d = EyeDepth(i.uv);
        if (d > _ProjectionParams.z * 0.98)
            return 1;   // sky
        float3 P = ViewPos(i.uv, d);
        float3 nW = tex2D(_CameraGBufferTexture2, i.uv).xyz * 2 - 1;
        float3 N = normalize(mul((float3x3)_WorldToView, nW));
        float rot = Noise(i.uv * _ScreenParams.xy) * 6.2831853;
        const int K = 16;
        float occ = 0;
        for (int k = 0; k < K; k++)
        {
            float t = (k + 0.5) / K;
            float z = 1 - 2 * t;
            float r = sqrt(saturate(1 - z * z));
            float phi = k * 2.39996323 + rot;
            float3 s = float3(r * cos(phi), r * sin(phi), z);
            s = dot(s, N) < 0 ? -s : s;          // the hemisphere around the normal
            float reach = lerp(0.1, 1.0, t * t) * _Radius;
            float3 S = P + s * reach;
            float4 c = mul(_Proj, float4(S, 1));
            float2 suv = c.xy / c.w * 0.5 + 0.5;
            float sd = EyeDepth(suv);
            float range = saturate(_Radius / max(abs(d - sd), 1e-4));
            occ += (sd < -S.z - 0.01) ? range : 0;   // the scene is in front of the sample point
        }
        return 1 - occ / K;
    }

    float4 fragComposite(v2f i) : SV_Target
    {
        // 4x4 blur, weighted by depth so the AO doesn't bleed across silhouettes
        float d0 = EyeDepth(i.uv);
        float ao = 0, wsum = 0;
        for (int x = -2; x < 2; x++)
            for (int y = -2; y < 2; y++)
            {
                float2 uv = i.uv + (float2(x, y) + 0.5) * _AOTex_TexelSize.xy;
                float w = saturate(1 - abs(EyeDepth(uv) - d0) / (0.02 * d0 + 0.01));
                ao += tex2D(_AOTex, uv).r * w;
                wsum += w;
            }
        ao = wsum > 0 ? ao / wsum : 1;
        ao = saturate(1 - (1 - ao) * _Intensity);
        float4 col = tex2D(_MainTex, i.uv);
        return _AOOnly > 0.5 ? float4(ao, ao, ao, 1) : float4(col.rgb * ao, col.a);
    }
    ENDCG

    SubShader
    {
        ZTest Always Cull Off ZWrite Off
        Pass
        {
            CGPROGRAM
            #pragma vertex vert
            #pragma fragment fragAO
            #pragma target 3.0
            ENDCG
        }
        Pass
        {
            CGPROGRAM
            #pragma vertex vert
            #pragma fragment fragComposite
            #pragma target 3.0
            ENDCG
        }
    }
}
