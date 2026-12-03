#version 460 core

#include <flutter/runtime_effect.glsl>

uniform vec2 uResolution;
uniform float uTime;
uniform float uEnergy;
uniform float uState;       // 0=idle, 1=listening, 2=thinking, 3=speaking, 4=locked
uniform float uReduceMotion; // 0.0 or 1.0
uniform vec4 uInkColor;     // primary ink (porcelain in dark, obsidian in light)
uniform vec4 uBgColor;      // canvas bg
uniform vec4 uAccentColor;  // faint accent blue edge (#2997FF / #0066CC)

out vec4 fragColor;

float hash21(vec2 p) {
    p = fract(p * vec2(123.34, 456.21));
    p += dot(p, p + 45.32);
    return fract(p.x * p.y);
}

float noise(vec2 p) {
    vec2 i = floor(p);
    vec2 f = fract(p);
    vec2 u = f * f * (3.0 - 2.0 * f);
    float a = hash21(i);
    float b = hash21(i + vec2(1.0, 0.0));
    float c = hash21(i + vec2(0.0, 1.0));
    float d = hash21(i + vec2(1.0, 1.0));
    return mix(mix(a, b, u.x), mix(c, d, u.x), u.y);
}

float fbm(vec2 p) {
    float v = 0.0;
    float a = 0.5;
    mat2 rot = mat2(0.80, -0.60, 0.60, 0.80);
    for (int i = 0; i < 4; i++) {
        v += a * noise(p);
        p = rot * p * 2.02;
        a *= 0.5;
    }
    return v;
}

void main() {
    vec2 fragCoord = FlutterFragCoord().xy;
    vec2 uv = (fragCoord - 0.5 * uResolution) / min(uResolution.x, uResolution.y);
    float r = length(uv);
    float angle = atan(uv.y, uv.x);

    float motionScale = uReduceMotion > 0.5 ? 0.08 : 1.0;
    float t = uTime * motionScale;

    // State weights (smooth blend by integer state)
    float isIdle = max(0.0, 1.0 - abs(uState - 0.0));
    float isListening = max(0.0, 1.0 - abs(uState - 1.0));
    float isThinking = max(0.0, 1.0 - abs(uState - 2.0));
    float isSpeaking = max(0.0, 1.0 - abs(uState - 3.0));
    float isLocked = max(0.0, 1.0 - abs(uState - 4.0));

    // Breathing & audio-reactive radius modulation
    float breath = sin(t * 1.745) * 0.018 * (1.0 - isLocked);
    float audioPush = (isListening * 0.09 + isSpeaking * 0.11) * clamp(uEnergy, 0.0, 1.0);

    // Organic monochrome aurora blob boundary
    float swirlAngle = angle + t * (0.35 + isThinking * 1.35);
    vec2 flowUv = vec2(cos(swirlAngle), sin(swirlAngle)) * (1.3 + r * 1.2) + vec2(t * 0.22, -t * 0.17);
    float blobField = fbm(flowUv);
    float warpAmp = (0.025 + isListening * 0.035 * uEnergy + isSpeaking * 0.045 * uEnergy + isThinking * 0.03) * (1.0 - isLocked * 0.8);
    float radius = 0.28 + breath + audioPush + (blobField - 0.5) * warpAmp;

    // Soft monochrome interior aurora density
    float innerField = fbm(uv * 3.1 + vec2(t * 0.30, t * 0.21));
    float dist = r - radius;

    // Core dark/light lens + crisp rim + faint accent-blue aurora edge
    float bodyMask = 1.0 - smoothstep(-0.012, 0.014, dist);
    float rimWidth = 0.014 + 0.008 * uEnergy;
    float rimMask = exp(-abs(dist) / rimWidth);
    float outerBloom = exp(-max(dist, 0.0) / (0.09 + 0.07 * uEnergy)) * (0.14 + 0.24 * uEnergy);

    // Thinking orbiting highlight arc along the rim
    float orbitPhase = fract((angle - t * 2.6) / 6.2831853);
    float orbitArc = smoothstep(0.62, 0.96, orbitPhase) * isThinking * exp(-abs(dist - 0.025) / 0.012);

    // Subtle monochrome aurora mist inside the lens
    float innerAurora = smoothstep(0.30, 0.82, innerField) * bodyMask * (0.12 + 0.22 * uEnergy + 0.08 * isThinking);

    // Compose monochrome color with faint accent-blue rim hint
    vec3 ink = uInkColor.rgb;
    vec3 bg = uBgColor.rgb;
    vec3 accent = uAccentColor.rgb;

    // Core stays anchored to background with gentle aurora luminance
    vec3 col = bg;
    col = mix(col, ink, innerAurora * (1.0 - isLocked * 0.55));
    col = mix(col, mix(ink, accent, 0.26), rimMask * (0.55 + 0.35 * uEnergy) * (1.0 - isLocked * 0.5));
    col += mix(ink, accent, 0.35) * outerBloom * (1.0 - isLocked * 0.7);
    col += mix(ink, accent, 0.42) * orbitArc * 0.75;

    // Alpha fades cleanly to zero near outer edges so orb sits seamlessly on any surface
    float alpha = clamp(bodyMask + rimMask * 0.85 + outerBloom * 1.4 + orbitArc, 0.0, 1.0);
    // Keep crisp silhouette when locked
    alpha *= mix(1.0, 0.65, isLocked);

    fragColor = vec4(col * alpha, alpha);
}
