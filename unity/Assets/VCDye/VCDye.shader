// Paints a dyed copy of a gear texture (src/GearDyes.cs draws with it into a render texture; tools/dye_maps.py makes the maps).
//   _MainTex  the piece's own colors
//   _Zones    where each of the four dyes goes (R, G, B, A = dye 1 to 4)
//   _Tone     how bright the cloth is there by itself, printed pattern included (square root). Divided out, only wear,
//             folds and weave are left of the old color
//   _DyeN     color of dye N, alpha 1 = this dye is set
//   _CamoN    its camo pattern (a seamless tile), _CamoScale.x to .w its repeats per meter, 0 = plain color
// Pass 0 fills the whole texture with the plain (or a camo's average) colors. Pass 1 draws the piece's own mesh laid out by
// its UVs and takes the camo from where each spot sits on the body, so the pattern runs on across UV seams.
Shader "Hidden/VisibleClothing/Dye"
{
    Properties
    {
        _MainTex ("Colors", 2D) = "white" {}
        _Zones ("Zones", 2D) = "black" {}
        _Tone ("Tone", 2D) = "gray" {}
        _Dye0 ("Dye 1", Color) = (1,1,1,0)
        _Dye1 ("Dye 2", Color) = (1,1,1,0)
        _Dye2 ("Dye 3", Color) = (1,1,1,0)
        _Dye3 ("Dye 4", Color) = (1,1,1,0)
        _Camo0 ("Camo 1", 2D) = "white" {}
        _Camo1 ("Camo 2", 2D) = "white" {}
        _Camo2 ("Camo 3", 2D) = "white" {}
        _Camo3 ("Camo 4", 2D) = "white" {}
        _CamoScale ("Camo repeats per meter", Vector) = (0,0,0,0)
        _Shift ("Shift", Vector) = (0,0,0,0)
    }
    CGINCLUDE
    #include "UnityCG.cginc"
    sampler2D _MainTex, _Zones, _Tone, _Camo0, _Camo1, _Camo2, _Camo3;
    float4 _Dye0, _Dye1, _Dye2, _Dye3, _CamoScale, _Shift;

    // The game's cloth is painted about half as bright as real cloth: its noon sun turns everything above 0.35 white. Never Enough's
    // colors come out that dark on vanilla armor too. BRIGHT is measured against that in the noon sun (six outfits, three colors), so
    // a color looks the same on all armor. Highlights level off below 0.6, or the folds drown in white.
    static const float BRIGHT = 0.45, KNEE = 0.3;
    float3 ascloth(float3 c)
    {
        c *= BRIGHT;
        float l = dot(c, float3(0.2126, 0.7152, 0.0722));
        return l <= KNEE ? c : c * ((KNEE + KNEE * (1.0 - exp((KNEE - l) / KNEE))) / l);
    }

    // one spot: c0 to c3 = what each dye shows here
    float4 mixdyes(float2 uv, float3 c0, float3 c1, float3 c2, float3 c3)
    {
        float4 a = tex2D(_MainTex, uv);
        float4 z = tex2D(_Zones, uv) * float4(_Dye0.a, _Dye1.a, _Dye2.a, _Dye3.a);
        float t = tex2D(_Tone, uv).r;
        float d = min(dot(a.rgb, float3(0.2126, 0.7152, 0.0722)) / max(t * t, 0.0015), 2.6);
        float s = z.x + z.y + z.z + z.w;
        float3 dyed = (z.x * c0 + z.y * c1 + z.z * c2 + z.w * c3) * (d / max(1.0, s));
        return float4(a.rgb * (1.0 - saturate(s)) + ascloth(dyed), a.a);
    }
    ENDCG
    SubShader
    {
        Cull Off ZWrite Off ZTest Always
        Pass
        {
            CGPROGRAM
            #pragma vertex vert_img
            #pragma fragment frag
            #pragma target 3.0
            float4 frag(v2f_img i) : SV_Target
            {
                return mixdyes(i.uv, _Dye0.rgb, _Dye1.rgb, _Dye2.rgb, _Dye3.rgb);
            }
            ENDCG
        }
        Pass
        {
            CGPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            #pragma target 3.0
            struct v2f
            {
                float4 pos : SV_POSITION;
                float2 uv : TEXCOORD0;
                float3 p : TEXCOORD1;
                float3 n : TEXCOORD2;
            };
            v2f vert(appdata_base v)
            {
                v2f o;
                o.uv = v.texcoord.xy;
                float2 q = o.uv * 2.0 - 1.0 + _Shift.xy;
                #if UNITY_UV_STARTS_AT_TOP
                q.y = -q.y;
                #endif
                o.pos = float4(q, 0.5, 1.0);
                o.p = v.vertex.xyz;
                o.n = v.normal;
                return o;
            }
            // the pattern as seen from the front or back, the sides and above, blended by which way the cloth faces
            float3 camo(sampler2D tile, float repeats, float3 plain, float3 p, float3 w)
            {
                float3 q = p * repeats;
                float3 x = ddx(q), y = ddy(q);
                float3 c = tex2Dgrad(tile, q.xy, x.xy, y.xy).rgb * w.z
                         + tex2Dgrad(tile, q.zy + 0.37, x.zy, y.zy).rgb * w.x
                         + tex2Dgrad(tile, q.xz + 0.61, x.xz, y.xz).rgb * w.y;
                return repeats > 0.0 ? c : plain;
            }
            float4 frag(v2f i) : SV_Target
            {
                float3 w = pow(abs(normalize(i.n)), 8.0);
                w.y *= 0.35;      // shoulders and hat tops keep the pattern of the front longer
                w /= w.x + w.y + w.z;
                return mixdyes(i.uv, camo(_Camo0, _CamoScale.x, _Dye0.rgb, i.p, w), camo(_Camo1, _CamoScale.y, _Dye1.rgb, i.p, w),
                                     camo(_Camo2, _CamoScale.z, _Dye2.rgb, i.p, w), camo(_Camo3, _CamoScale.w, _Dye3.rgb, i.p, w));
            }
            ENDCG
        }
    }
    Fallback Off
}
