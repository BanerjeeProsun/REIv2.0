#version 460 core
#include <flutter/runtime_effect.glsl>
uniform vec2 uResolution;
uniform float uTime;
uniform float uEnergy;
uniform float uState;
uniform float uReduceMotion;
uniform vec4 uInkColor;
uniform vec4 uBgColor;
uniform vec4 uAccentColor;
out vec4 fragColor;

// A polished glass shell surrounding a folded, edge-lit silver membrane.
void main() {
    vec2 p = (FlutterFragCoord().xy - .5 * uResolution) / min(uResolution.x, uResolution.y);
    float t = uReduceMotion > .5 ? 0. : uTime;
    float liveWeight = float(uState == 1. || uState == 3.);
    float energy = liveWeight * uEnergy;
    float radius = .343 + .005 * sin(t * .85) + .016 * energy;
    vec2 q = p / radius;
    float r = length(q);
    float z = sqrt(max(0., 1. - r*r));
    float pixel = 1. / (min(uResolution.x, uResolution.y) * radius);
    float mask = 1. - smoothstep(1.-pixel, 1.+pixel, r);
    float rim = pow(1.-z, 2.8);
    float tilt = -.38 + .09 * sin(t * .33);
    vec2 v = mat2(cos(tilt), -sin(tilt), sin(tilt), cos(tilt)) * q;
    float phase = t * (.33 + .38 * float(uState == 2.));
    float listen = float(uState == 1.);
    float think = float(uState == 2.);
    float speak = float(uState == 3.);
    v = mat2(cos(think*t*.85),-sin(think*t*.85),sin(think*t*.85),cos(think*t*.85))*v;
    float fold = v.y - .32 * sin(v.x*3.6 + phase) * z - .20*v.x*v.x;
    fold += speak * (.025 + .11*energy)*sin(17.*r - 6.*t)*z;
    fold += listen * (.015 + .08*energy)*sin(10.*r + 3.*t)*r;
    float veil = .5 + .5 * cos(clamp(fold * 5., -3.14, 3.14));
    float threads = pow(.5 + .5*cos(fold*94. + z*5.), 5.);
    float filament = exp(-abs(fold+.035)*55.) * (.52+.48*z);
    float key = clamp(dot(vec3(q,z), normalize(vec3(-.65,-.85,.33))),0.,1.);
    float highlight = exp(-abs(r-.977)*80.) * (.25+.75*key);
    vec3 silver = mix(uInkColor.rgb, vec3(.67,.76,.85), .32);
    vec3 body = mix(uBgColor.rgb, silver, .13 + .12*key + rim*.48);
    body += silver * (veil*(.08+.23*threads) + filament*.6 + highlight*.65) * (.42+.58*z);
    float arc = pow(max(0., cos(atan(q.y,q.x)-t*2.)),8.);
    float inward = .89 - .12*fract(t*.45);
    body += silver * (think * arc * exp(-75.*abs(r-.90)) +
        listen * (.12+energy*.65)*exp(-52.*abs(r-inward)) +
        speak * energy*.32*pow(.5+.5*cos(23.*r-7.*t),8.)*z);
    body = mix(body, mix(vec3(.74,.84,.92), uAccentColor.rgb, .16), energy * filament * .45);
    float halo = .105 * exp(-max(r-1.,0.)*13.);
    float alpha = mask + (1.-mask)*halo;
    vec3 rgb = mix(silver, body, mask);
    fragColor = vec4(rgb * alpha, alpha);
}
