// Post-processing for World::post: bloom (a chain of shrinking images that
// are blurred and added back up) and the final tonemap. The 3D scene is drawn
// into a half-float image first; colors in it are stored the way the other
// shaders already write them, gamma-encoded (pow 1/2.2) but not clamped, so
// the sky, billboards and lines needed no changes and anything brighter than
// white survives. Every pass here decodes to linear light, works, and (for
// the composite) encodes again.

@ctype mat4 thistle::three::mat4

@vs post_vs
layout(binding=0) uniform post_vs_params {
    vec4 flags; // x = 1 where texture row 0 is the top (D3D11, Metal), 0 on OpenGL
};

out vec2 v_uv;

void main() {
    vec2 p = vec2(float((gl_VertexIndex << 1) & 2), float(gl_VertexIndex & 2)) * 2.0 - 1.0;
    // The place this pixel was drawn to is where it is read from, whichever
    // way up the backend keeps its render targets.
    v_uv = vec2(p.x * 0.5 + 0.5, flags.x > 0.5 ? 0.5 - p.y * 0.5 : p.y * 0.5 + 0.5);
    gl_Position = vec4(p, 0.0, 1.0);
}
@end

@fs bloom_prefilter_fs
layout(binding=1) uniform bloom_prefilter_params {
    vec4 texel;  // xy = size of one source texel in uv
    vec4 bloom;  // x = threshold, y = soft knee (0..1)
};
layout(binding=0) uniform texture2D src_tex;
layout(binding=0) uniform sampler src_smp;

in vec2 v_uv;
out vec4 frag_color;

vec3 decode(vec3 c) { return pow(max(c, vec3(0.0)), vec3(2.2)); }

vec3 fetch(vec2 uv) {
    return decode(texture(sampler2D(src_tex, src_smp), uv).rgb);
}

void main() {
    vec2 o = texel.xy;
    vec3 c = (fetch(v_uv + vec2(-o.x, -o.y)) + fetch(v_uv + vec2(o.x, -o.y)) +
              fetch(v_uv + vec2(-o.x, o.y)) + fetch(v_uv + vec2(o.x, o.y))) * 0.25;
    // Soft threshold: light starts to glow gradually as it passes the knee,
    // so a pixel creeping past white doesn't make the glow pop on.
    float brightness = max(c.r, max(c.g, c.b));
    float knee = max(bloom.x * bloom.y, 1e-4);
    float soft = clamp(brightness - bloom.x + knee, 0.0, 2.0 * knee);
    soft = soft * soft / (4.0 * knee);
    float contribution = max(soft, brightness - bloom.x) / max(brightness, 1e-4);
    // A single blown-out pixel (a sun glint) would otherwise smear across the whole screen.
    frag_color = vec4(min(c * contribution, vec3(64.0)), 1.0);
}
@end

@fs bloom_down_fs
layout(binding=1) uniform bloom_down_params {
    vec4 texel; // xy = size of one source texel in uv
};
layout(binding=0) uniform texture2D src_tex;
layout(binding=0) uniform sampler src_smp;

in vec2 v_uv;
out vec4 frag_color;

void main() {
    vec2 o = texel.xy;
    vec3 sum = texture(sampler2D(src_tex, src_smp), v_uv).rgb * 4.0;
    sum += texture(sampler2D(src_tex, src_smp), v_uv + vec2(-o.x, -o.y)).rgb;
    sum += texture(sampler2D(src_tex, src_smp), v_uv + vec2(o.x, -o.y)).rgb;
    sum += texture(sampler2D(src_tex, src_smp), v_uv + vec2(-o.x, o.y)).rgb;
    sum += texture(sampler2D(src_tex, src_smp), v_uv + vec2(o.x, o.y)).rgb;
    frag_color = vec4(sum * 0.125, 1.0);
}
@end

// Drawn with additive blending onto the next bigger image in the chain.
@fs bloom_up_fs
layout(binding=1) uniform bloom_up_params {
    vec4 texel; // xy = size of one source texel in uv, already scaled by the radius
};
layout(binding=0) uniform texture2D src_tex;
layout(binding=0) uniform sampler src_smp;

in vec2 v_uv;
out vec4 frag_color;

vec3 fetch(vec2 uv) { return texture(sampler2D(src_tex, src_smp), uv).rgb; }

void main() {
    vec2 o = texel.xy;
    vec3 sum = fetch(v_uv + vec2(-2.0 * o.x, 0.0)) + fetch(v_uv + vec2(2.0 * o.x, 0.0)) +
               fetch(v_uv + vec2(0.0, -2.0 * o.y)) + fetch(v_uv + vec2(0.0, 2.0 * o.y));
    sum += 2.0 * (fetch(v_uv + vec2(-o.x, -o.y)) + fetch(v_uv + vec2(o.x, -o.y)) +
                  fetch(v_uv + vec2(-o.x, o.y)) + fetch(v_uv + vec2(o.x, o.y)));
    frag_color = vec4(sum / 12.0, 1.0);
}
@end

// Ambient occlusion from the depth image the scene was drawn with: every
// pixel looks at a ring of neighbours, and the ones that sit in front of its
// surface (inside `radius` world units) darken it. Positions are rebuilt in
// world space from depth, so the radius means the same near and far. The
// normal comes from the neighbouring depths, not from the scene, which is
// why this needs no extra geometry pass.
@fs ssao_fs
layout(binding=1) uniform ssao_params {
    mat4 inv_view_proj; // OpenGL-convention clip space, whatever the backend
    vec4 texel;         // xy = size of one depth texel in uv, z = 1 where texture row 0 is the top
    vec4 shape;         // x = radius in world units, y = intensity, z = pixel radius at distance 1, w = bias
};
@image_sample_type depth_tex unfilterable_float
layout(binding=0) uniform texture2D depth_tex;
@sampler_type depth_smp nonfiltering
layout(binding=0) uniform sampler depth_smp;

in vec2 v_uv;
out vec4 frag_color;

float depth_at(vec2 uv) { return texelFetch(sampler2D(depth_tex, depth_smp), ivec2(uv / texel.xy), 0).r; }

vec3 world_at(vec2 uv, float d) {
    vec2 ndc = vec2(uv.x * 2.0 - 1.0, texel.z > 0.5 ? 1.0 - uv.y * 2.0 : uv.y * 2.0 - 1.0);
    vec4 w = inv_view_proj * vec4(ndc, d * 2.0 - 1.0, 1.0);
    return w.xyz / w.w;
}

float hash(vec2 p) { return fract(sin(dot(p, vec2(12.9898, 78.233))) * 43758.5453); }

void main() {
    float d = depth_at(v_uv);
    if (d >= 0.99999) { frag_color = vec4(1.0); return; } // sky
    vec3 p = world_at(v_uv, d);
    vec2 o = texel.xy;
    // The flatter-looking neighbour on each axis, so a silhouette edge doesn't give a wild normal.
    float dxp = depth_at(v_uv + vec2(o.x, 0.0)), dxn = depth_at(v_uv - vec2(o.x, 0.0));
    float dyp = depth_at(v_uv + vec2(0.0, o.y)), dyn = depth_at(v_uv - vec2(0.0, o.y));
    vec3 ddx = abs(dxp - d) < abs(dxn - d) ? world_at(v_uv + vec2(o.x, 0.0), dxp) - p : p - world_at(v_uv - vec2(o.x, 0.0), dxn);
    vec3 ddy = abs(dyp - d) < abs(dyn - d) ? world_at(v_uv + vec2(0.0, o.y), dyp) - p : p - world_at(v_uv - vec2(0.0, o.y), dyn);
    vec3 n = normalize(cross(ddx, ddy));
    vec3 to_cam = normalize((inv_view_proj * vec4(0.0, 0.0, -1.0, 1.0)).xyz / (inv_view_proj * vec4(0.0, 0.0, -1.0, 1.0)).w - p);
    if (dot(n, to_cam) < 0.0) n = -n;

    float radius = shape.x;
    float dist = length(p - (inv_view_proj * vec4(0.0, 0.0, -1.0, 1.0)).xyz / (inv_view_proj * vec4(0.0, 0.0, -1.0, 1.0)).w);
    float px = clamp(shape.z * radius / max(dist, 0.01), 2.0, 64.0); // screen radius in pixels
    float angle0 = hash(gl_FragCoord.xy) * 6.2831853;
    float occ = 0.0;
    const int N = 12;
    for (int i = 0; i < N; ++i) {
        float t = (float(i) + 0.5) / float(N);
        float a = angle0 + float(i) * 2.399963; // golden angle
        vec2 off = vec2(cos(a), sin(a)) * (px * (0.2 + 0.8 * t)) * o;
        vec2 uv = v_uv + off;
        if (uv.x < 0.0 || uv.y < 0.0 || uv.x > 1.0 || uv.y > 1.0) continue;
        float sd = depth_at(uv);
        if (sd >= 0.99999) continue;
        vec3 v = world_at(uv, sd) - p;
        float len = length(v);
        float above = (dot(v, n) - 0.01 * dist) / max(len, 1e-4) - shape.w; // slack grows with distance: depth is coarser far away
        float range = 1.0 - clamp(len / radius, 0.0, 1.0); // far-off geometry doesn't count
        occ += clamp(above * 2.0, 0.0, 1.0) * range;
    }
    frag_color = vec4(vec3(clamp(1.0 - shape.y * occ / float(N) * 4.0, 0.0, 1.0)), 1.0);
}
@end

// Smooths the noise the random ring leaves, without crossing depth edges.
@fs ssao_blur_fs
layout(binding=1) uniform ssao_blur_params {
    vec4 texel; // xy = size of one texel in uv
};
@image_sample_type ao_tex unfilterable_float
layout(binding=0) uniform texture2D ao_tex;
@sampler_type ao_smp nonfiltering
layout(binding=0) uniform sampler ao_smp;

in vec2 v_uv;
out vec4 frag_color;

void main() {
    float sum = 0.0;
    for (int y = -2; y <= 1; ++y)
        for (int x = -2; x <= 1; ++x)
            sum += texelFetch(sampler2D(ao_tex, ao_smp), clamp(ivec2(v_uv / texel.xy) + ivec2(x, y), ivec2(0), ivec2(1.0 / texel.xy) - 1), 0).r;
    frag_color = vec4(vec3(sum / 16.0), 1.0);
}
@end

@fs post_composite_fs
layout(binding=1) uniform post_composite_params {
    vec4 grade; // x = exposure, y = tonemap (0 none, 1 Reinhard, 2 ACES), z = bloom intensity, w = bloom on (0/1)
    vec4 extra; // x = ambient occlusion on (0/1)
};
layout(binding=0) uniform texture2D scene_tex;
layout(binding=1) uniform texture2D bloom_tex;
layout(binding=2) uniform texture2D ssao_tex;
layout(binding=0) uniform sampler post_smp;

in vec2 v_uv;
out vec4 frag_color;

vec3 aces(vec3 x) {
    return clamp((x * (2.51 * x + 0.03)) / (x * (2.43 * x + 0.59) + 0.14), 0.0, 1.0);
}

void main() {
    vec4 scene = texture(sampler2D(scene_tex, post_smp), v_uv);
    vec3 c = pow(max(scene.rgb, vec3(0.0)), vec3(2.2));
    if (grade.w > 0.5) {
        c += texture(sampler2D(bloom_tex, post_smp), v_uv).rgb * grade.z;
    }
    if (extra.x > 0.5) c *= texture(sampler2D(ssao_tex, post_smp), v_uv).r;
    c *= grade.x;
    if (grade.y > 1.5) {
        c = aces(c);
    } else if (grade.y > 0.5) {
        c = c / (1.0 + c);
    } else {
        c = clamp(c, 0.0, 1.0);
    }
    frag_color = vec4(pow(c, vec3(1.0 / 2.2)), scene.a);
}
@end

@program bloom_prefilter post_vs bloom_prefilter_fs
@program bloom_down post_vs bloom_down_fs
@program bloom_up post_vs bloom_up_fs
@program ssao post_vs ssao_fs
@program ssao_blur post_vs ssao_blur_fs
@program post_composite post_vs post_composite_fs
