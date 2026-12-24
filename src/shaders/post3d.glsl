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

// The centre of the depth texel a point falls in. A depth belongs to that
// exact spot: rebuilding its position from anywhere else in the texel puts the
// point off its surface.
vec2 texel_center(vec2 uv) { return (floor(uv / texel.xy) + 0.5) * texel.xy; }

void main() {
    vec2 o = texel.xy;
    // This image is half size, so its pixel centres land exactly on the corner
    // between four depth texels, where rounding picks a different one from row
    // to row (black stripes across floors). Half a texel back is never on an edge.
    vec2 c = texel_center(v_uv - 0.5 * o);
    float d = depth_at(c);
    if (d >= 0.99999) { frag_color = vec4(1.0); return; } // sky
    vec3 p = world_at(c, d);
    // The flatter-looking neighbour on each axis, so a silhouette edge doesn't give a wild normal.
    float dxp = depth_at(c + vec2(o.x, 0.0)), dxn = depth_at(c - vec2(o.x, 0.0));
    float dyp = depth_at(c + vec2(0.0, o.y)), dyn = depth_at(c - vec2(0.0, o.y));
    vec3 ddx = abs(dxp - d) < abs(dxn - d) ? world_at(c + vec2(o.x, 0.0), dxp) - p : p - world_at(c - vec2(o.x, 0.0), dxn);
    vec3 ddy = abs(dyp - d) < abs(dyn - d) ? world_at(c + vec2(0.0, o.y), dyp) - p : p - world_at(c - vec2(0.0, o.y), dyn);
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
        vec2 uv = texel_center(c + off);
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
    vec4 extra; // x = ambient occlusion on (0/1), y = smooth edges (0/1), zw = size of one window pixel in uv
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

vec3 tonemap(vec3 c) {
    c *= grade.x;
    if (grade.y > 1.5) return aces(c);
    if (grade.y > 0.5) return c / (1.0 + c);
    return clamp(c, 0.0, 1.0);
}

// The finished picture at one place: bloom, occlusion, tonemap, gamma.
vec4 graded(vec2 uv) {
    vec4 scene = textureLod(sampler2D(scene_tex, post_smp), uv, 0.0);
    vec3 c = pow(max(scene.rgb, vec3(0.0)), vec3(2.2));
    if (grade.w > 0.5) c += textureLod(sampler2D(bloom_tex, post_smp), uv, 0.0).rgb * grade.z;
    if (extra.x > 0.5) c *= textureLod(sampler2D(ssao_tex, post_smp), uv, 0.0).r;
    return vec4(pow(tonemap(c), vec3(1.0 / 2.2)), scene.a);
}

// How bright a place looks on screen. Edges are judged after the tonemap (a
// lamp against a wall is a huge step in the HDR image and a small one on
// screen), without bloom and occlusion, which have no hard edges of their own.
float luma(vec2 uv) {
    vec3 c = pow(max(textureLod(sampler2D(scene_tex, post_smp), uv, 0.0).rgb, vec3(0.0)), vec3(2.2));
    return dot(pow(tonemap(c), vec3(1.0 / 2.2)), vec3(0.299, 0.587, 0.114));
}

// FXAA (after Timothy Lottes' FXAA 3.11, quality path): finds the edge a pixel
// sits on, walks along it both ways to its ends, and from how far along it is
// works out how much of the pixel the other side covers. That turns a
// staircase into a smooth slope, and leaves pixels that aren't on an edge alone.
vec4 smoothed(vec2 uv) {
    vec2 px = extra.zw;
    float m = luma(uv);
    float n = luma(uv + vec2(0.0, -px.y)), s = luma(uv + vec2(0.0, px.y));
    float w = luma(uv + vec2(-px.x, 0.0)), e = luma(uv + vec2(px.x, 0.0));
    float hi = max(m, max(max(n, s), max(w, e))), lo = min(m, min(min(n, s), min(w, e)));
    float range = hi - lo;
    if (range < max(0.0312, hi * 0.125)) return graded(uv);

    float nw = luma(uv - px), se = luma(uv + px);
    float ne = luma(uv + vec2(px.x, -px.y)), sw = luma(uv + vec2(-px.x, px.y));
    float across_h = abs(nw + sw - 2.0 * w) + 2.0 * abs(n + s - 2.0 * m) + abs(ne + se - 2.0 * e);
    float across_v = abs(nw + ne - 2.0 * n) + 2.0 * abs(w + e - 2.0 * m) + abs(sw + se - 2.0 * s);
    bool horizontal = across_h >= across_v;

    float l1 = horizontal ? n : w, l2 = horizontal ? s : e;
    float g1 = abs(l1 - m), g2 = abs(l2 - m);
    vec2 side = horizontal ? vec2(0.0, px.y) : vec2(px.x, 0.0); // towards the other side of the edge
    float edge_luma = 0.5 * (l2 + m);
    if (g1 >= g2) {
        side = -side;
        edge_luma = 0.5 * (l1 + m);
    }
    float enough = 0.25 * max(g1, g2);

    vec2 along = horizontal ? vec2(px.x, 0.0) : vec2(0.0, px.y);
    vec2 on_edge = uv + 0.5 * side;
    float walk_a = 1.0, walk_b = 1.0, end_a = 0.0, end_b = 0.0;
    bool done_a = false, done_b = false;
    for (int i = 0; i < 10; ++i) {
        if (!done_a) {
            end_a = luma(on_edge - along * walk_a) - edge_luma;
            done_a = abs(end_a) >= enough;
        }
        if (!done_b) {
            end_b = luma(on_edge + along * walk_b) - edge_luma;
            done_b = abs(end_b) >= enough;
        }
        if (done_a && done_b) break;
        float stride = i < 4 ? 1.0 : (i < 7 ? 2.0 : 4.0);
        if (!done_a) walk_a += stride;
        if (!done_b) walk_b += stride;
    }
    bool a_nearer = walk_a < walk_b;
    float nearest = min(walk_a, walk_b);
    float cover = 0.5 - nearest / (walk_a + walk_b);
    // Only when this pixel is on the side that the near end of the edge gives way to.
    if (((a_nearer ? end_a : end_b) < 0.0) == (m < edge_luma)) cover = 0.0;

    // Specks and lines thinner than a pixel have no edge to follow: soften those a little.
    float around = (2.0 * (n + s + w + e) + nw + ne + sw + se) / 12.0;
    float speck = smoothstep(0.0, 1.0, clamp(abs(around - m) / range, 0.0, 1.0));
    cover = max(cover, speck * speck * 0.5);

    // Blended from two finished pixels, not one shifted read of the HDR image,
    // where a bright lamp would swamp the mix and keep its jagged outline.
    return mix(graded(uv), graded(uv + side), cover);
}

void main() {
    frag_color = extra.y > 0.5 ? smoothed(v_uv) : graded(v_uv);
}
@end

@program bloom_prefilter post_vs bloom_prefilter_fs
@program bloom_down post_vs bloom_down_fs
@program bloom_up post_vs bloom_up_fs
@program ssao post_vs ssao_fs
@program ssao_blur post_vs ssao_blur_fs
@program post_composite post_vs post_composite_fs
