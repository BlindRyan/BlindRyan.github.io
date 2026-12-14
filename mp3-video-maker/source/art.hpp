// art.hpp - song analysis and original generated pictures, each with a description.
// Portable C++ (no Windows calls) so it can be tested anywhere.
#pragma once
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <string>
#include <vector>
#include <algorithm>

namespace art {

// ---------------- analysis ----------------

struct Analysis {
    bool valid = false;
    double seconds = 0;
    double bpm = 0;          // estimated tempo
    double loudDb = -60;     // average loudness of non-silent parts, dBFS
    double brightness = 0;   // zero-crossing rate, rough measure of treble
    std::vector<float> env;  // 64 points of loudness, 0..1, start to end
    std::string tempoWord, energyWord, toneWord, mood;
    int moodId = 0;          // 0 calm, 1 mellow, 2 moderate, 3 upbeat, 4 intense
};

static double ToDb(double x) { return 20.0 * std::log10(std::max(x, 1e-9)); }

// x: mono samples -1..1, sr: sample rate (about 11 kHz is plenty)
inline Analysis Analyze(const std::vector<float>& x, int sr) {
    Analysis a;
    if (x.size() < (size_t)sr * 2) return a;
    a.seconds = (double)x.size() / sr;
    const int hop = std::max(1, sr / 43);           // about 23 ms
    const int win = hop * 2;
    size_t nf = (x.size() - win) / hop;
    std::vector<double> rms(nf), le(nf);
    double zc = 0; size_t zn = 0;
    for (size_t f = 0; f < nf; f++) {
        double s = 0; const float* p = &x[f * hop];
        for (int i = 0; i < win; i++) s += (double)p[i] * p[i];
        rms[f] = std::sqrt(s / win);
        le[f] = std::log(rms[f] + 1e-4);
    }
    // loudness: frames above -45 dB
    double sum = 0; size_t cnt = 0;
    for (double r : rms) if (ToDb(r) > -45) { sum += r * r; cnt++; }
    a.loudDb = cnt ? ToDb(std::sqrt(sum / cnt)) : -60;
    for (size_t i = 1; i < x.size(); i++)
        if (std::fabs(x[i]) > 0.01f || std::fabs(x[i - 1]) > 0.01f) { zn++; if ((x[i] >= 0) != (x[i - 1] >= 0)) zc++; }
    a.brightness = zn ? zc / (double)zn * sr : 0;   // crossings per second
    // envelope, 64 points
    a.env.assign(64, 0.f);
    double mx = 1e-9;
    for (int k = 0; k < 64; k++) {
        size_t b = nf * k / 64, e = std::max(b + 1, nf * (k + 1) / 64);
        double s = 0; for (size_t f = b; f < e && f < nf; f++) s += rms[f] * rms[f];
        a.env[k] = (float)std::sqrt(s / (e - b)); mx = std::max(mx, (double)a.env[k]);
    }
    for (auto& v : a.env) v = (float)(v / mx);
    // tempo: autocorrelation of onset strength
    std::vector<double> on(nf, 0);
    for (size_t f = 1; f < nf; f++) on[f] = std::max(0.0, le[f] - le[f - 1]);
    double m = 0; for (double v : on) m += v; m /= nf;
    for (auto& v : on) v -= m;
    double fps = (double)sr / hop, best = -1e18; int bestLag = 0;
    int lagMin = (int)(fps * 60 / 180), lagMax = (int)(fps * 60 / 60);
    std::vector<double> ac(lagMax + 2, 0);
    for (int L = lagMin - 1; L <= lagMax + 1; L++) {
        double s = 0; for (size_t f = L; f < nf; f++) s += on[f] * on[f - L];
        ac[L] = s / (nf - L);
    }
    for (int L = lagMin; L <= lagMax; L++) {
        double bpm = 60 * fps / L;
        // gentle preference for 80-150 BPM, where most songs sit
        double w = 1.0 - 0.25 * std::pow(std::log2(bpm / 115.0), 2);
        // a beat period rarely falls on a whole number of frames, so include the neighbours
        double s = (ac[L] + .5 * (ac[L - 1] + ac[L + 1])) * w;
        if (s > best) { best = s; bestLag = L; }
    }
    a.bpm = bestLag ? 60 * fps / bestLag : 0;

    int t = a.bpm < 90 ? 0 : (a.bpm <= 130 ? 1 : 2);
    int e = a.loudDb < -20 ? 0 : (a.loudDb <= -14 ? 1 : 2);
    a.tempoWord = t == 0 ? "slow" : (t == 1 ? "medium tempo" : "fast");
    a.energyWord = e == 0 ? "quiet and gentle" : (e == 1 ? "moderately loud" : "loud and full");
    a.toneWord = a.brightness > 2500 ? "bright, with lots of treble" : (a.brightness > 1200 ? "balanced" : "warm and dark");
    static const int moodTable[3][3] = { {0, 0, 1}, {1, 2, 3}, {4, 4, 3} }; // [energy][tempo]
    a.moodId = moodTable[e][t];
    static const char* moods[] = {"calm", "mellow", "steady", "upbeat", "intense"};
    a.mood = moods[a.moodId];
    a.valid = true;
    return a;
}

inline std::string Summary(const Analysis& a) {
    if (!a.valid) return "The song couldn't be analyzed.";
    char b[400];
    snprintf(b, sizeof b, "about %d beats per minute (%s), %s, %s. Overall feel: %s.",
             (int)(a.bpm + 0.5), a.tempoWord.c_str(), a.energyWord.c_str(), a.toneWord.c_str(), a.mood.c_str());
    return b;
}

// ---------------- palettes ----------------

struct Col { const char* name; uint8_t r, g, b; };
struct Palette { Col dark, a, b, light; };

static const Palette kPal[] = {
    {{"deep navy blue",10,18,48},   {"ocean blue",30,90,170},  {"teal",30,160,160},        {"pale aqua",170,235,230}},
    {{"dark indigo",24,16,56},      {"violet",110,70,190},     {"soft pink",230,150,190},  {"pale lavender",215,200,245}},
    {{"deep plum",46,16,44},        {"dusty rose",190,90,120}, {"amber",235,160,60},       {"warm cream",250,230,190}},
    {{"dark forest green",12,36,26},{"sage green",110,160,110},{"golden yellow",235,200,80},{"soft cream",245,240,210}},
    {{"deep purple",40,10,60},      {"hot pink",235,50,140},   {"orange",250,140,30},      {"bright yellow",255,225,70}},
    {{"dark teal",6,40,48},         {"turquoise",20,190,180},  {"lime green",160,230,60},  {"sunny yellow",255,230,90}},
    {{"near black",12,10,12},       {"deep red",170,20,24},    {"fiery orange",245,100,20},{"golden yellow",255,200,60}},
    {{"charcoal grey",24,24,28},    {"electric blue",30,110,255},{"bright cyan",60,220,255},{"white",240,245,255}},
};
static const std::vector<int> kMoodPal[] = { {0, 1}, {2, 3, 1}, {0, 3, 5, 2}, {4, 5}, {6, 7, 4} };

// ---------------- tiny renderer (BGRX, top-down) ----------------

struct RGBf { float r, g, b; };
static RGBf C(const Col& c) { return {(float)c.r, (float)c.g, (float)c.b}; }
static RGBf Mix(RGBf a, RGBf b, float t) { return {a.r + (b.r - a.r) * t, a.g + (b.g - a.g) * t, a.b + (b.b - a.b) * t}; }
static RGBf Scale(RGBf a, float s) { return {a.r * s, a.g * s, a.b * s}; }

struct Canvas {
    int W, H; std::vector<RGBf> px;
    Canvas(int w, int h) : W(w), H(h), px((size_t)w * h, RGBf{0, 0, 0}) {}
    RGBf& at(int x, int y) { return px[(size_t)y * W + x]; }
    void blend(int x, int y, RGBf c, float a) {
        if (x < 0 || y < 0 || x >= W || y >= H || a <= 0) return;
        a = std::min(a, 1.f); RGBf& p = at(x, y); p = Mix(p, c, a);
    }
    void add(int x, int y, RGBf c, float a) {
        if (x < 0 || y < 0 || x >= W || y >= H || a <= 0) return;
        RGBf& p = at(x, y); p.r += c.r * a; p.g += c.g * a; p.b += c.b * a;
    }
    void gradientV(RGBf top, RGBf bottom) {
        for (int y = 0; y < H; y++) { RGBf c = Mix(top, bottom, (float)y / (H - 1)); for (int x = 0; x < W; x++) at(x, y) = c; }
    }
    // soft light spot, additive
    void glow(float cx, float cy, float rad, RGBf c, float strength) {
        int x0 = std::max(0, (int)(cx - rad)), x1 = std::min(W - 1, (int)(cx + rad));
        int y0 = std::max(0, (int)(cy - rad)), y1 = std::min(H - 1, (int)(cy + rad));
        for (int y = y0; y <= y1; y++) for (int x = x0; x <= x1; x++) {
            float d = std::hypot(x - cx, y - cy) / rad; if (d >= 1) continue;
            float f = (1 - d) * (1 - d); add(x, y, c, f * strength);
        }
    }
    void disc(float cx, float cy, float r, RGBf c, float alpha = 1, float soft = 1.2f) {
        int x0 = std::max(0, (int)(cx - r - soft)), x1 = std::min(W - 1, (int)(cx + r + soft) + 1);
        int y0 = std::max(0, (int)(cy - r - soft)), y1 = std::min(H - 1, (int)(cy + r + soft) + 1);
        for (int y = y0; y <= y1; y++) for (int x = x0; x <= x1; x++) {
            float d = std::hypot(x + .5f - cx, y + .5f - cy);
            float cov = std::clamp((r - d) / soft + .5f, 0.f, 1.f);
            if (cov > 0) blend(x, y, c, cov * alpha);
        }
    }
    void ellipse(float cx, float cy, float rx, float ry, RGBf c, float alpha = 1) {
        int x0 = std::max(0, (int)(cx - rx - 2)), x1 = std::min(W - 1, (int)(cx + rx + 2));
        int y0 = std::max(0, (int)(cy - ry - 2)), y1 = std::min(H - 1, (int)(cy + ry + 2));
        for (int y = y0; y <= y1; y++) for (int x = x0; x <= x1; x++) {
            float dx = (x + .5f - cx) / rx, dy = (y + .5f - cy) / ry;
            float d = std::sqrt(dx * dx + dy * dy);
            float edge = (1 - d) * std::min(rx, ry);
            float cov = std::clamp(edge + .5f, 0.f, 1.f);
            if (cov > 0) blend(x, y, c, cov * alpha);
        }
    }
    void rect(float x0f, float y0f, float x1f, float y1f, RGBf c, float alpha = 1) {
        int x0 = std::max(0, (int)std::floor(x0f)), x1 = std::min(W - 1, (int)std::ceil(x1f));
        int y0 = std::max(0, (int)std::floor(y0f)), y1 = std::min(H - 1, (int)std::ceil(y1f));
        for (int y = y0; y <= y1; y++) for (int x = x0; x <= x1; x++) {
            float cx = std::clamp(std::min(x + 1.f, x1f) - std::max((float)x, x0f), 0.f, 1.f);
            float cy = std::clamp(std::min(y + 1.f, y1f) - std::max((float)y, y0f), 0.f, 1.f);
            if (cx * cy > 0) blend(x, y, c, cx * cy * alpha);
        }
    }
    // fill below a height line (y = h[x]) down to the bottom
    void fillBelow(const std::vector<float>& h, RGBf c, float alpha = 1) {
        for (int x = 0; x < W; x++) for (int y = std::max(0, (int)h[x] - 1); y < H; y++) {
            float cov = std::clamp(y + 1.f - h[x], 0.f, 1.f); blend(x, y, c, cov * alpha);
        }
    }
    void toBGRX(uint8_t* out) const {
        for (size_t i = 0; i < px.size(); i++) {
            out[i * 4 + 0] = (uint8_t)std::clamp(px[i].b + .5f, 0.f, 255.f);
            out[i * 4 + 1] = (uint8_t)std::clamp(px[i].g + .5f, 0.f, 255.f);
            out[i * 4 + 2] = (uint8_t)std::clamp(px[i].r + .5f, 0.f, 255.f);
            out[i * 4 + 3] = 255;
        }
    }
};

struct Rng {
    uint32_t s; explicit Rng(uint32_t seed) : s(seed * 2654435761u + 12345u) { if (!s) s = 1; }
    uint32_t next() { s ^= s << 13; s ^= s >> 17; s ^= s << 5; return s; }
    float f() { return (next() & 0xFFFFFF) / 16777216.f; }
    float r(float a, float b) { return a + (b - a) * f(); }
};

// ---------------- designs ----------------

static const int kDesigns = 10;

static std::string WhereLoudest(const Analysis& a) {
    int n = (int)a.env.size(); if (!n) return "in the middle";
    int k = (int)(std::max_element(a.env.begin(), a.env.end()) - a.env.begin());
    return k < n / 3 ? "on the left, near the start of the song" : (k < 2 * n / 3 ? "in the middle" : "on the right, near the end of the song");
}
static std::string ShapeWords(const Analysis& a) {
    int n = (int)a.env.size(); if (!n) return "";
    auto avg = [&](int b, int e) { float s = 0; for (int i = b; i < e; i++) s += a.env[i]; return s / (e - b); };
    float st = avg(0, n / 6), mid = avg(n / 3, 2 * n / 3), en = avg(n - n / 6, n);
    std::string s = st < mid * 0.6f ? "starts small" : "starts full";
    s += mid > std::max(st, en) * 1.25f ? ", swells in the middle" : ", stays fairly even";
    s += en < mid * 0.5f ? " and tapers off at the end" : " and stays full to the end";
    return s;
}

// Renders design `idx` (0..kDesigns-1). out may be null: then only name and alt are filled.
inline void Render(int idx, const Analysis& an, uint32_t variation, int W, int H, uint8_t* out,
                   std::string& name, std::string& alt) {
    Rng rng(variation * 977u + (uint32_t)idx * 7919u + (uint32_t)(an.bpm * 10));
    const auto& pals = kMoodPal[an.valid ? an.moodId : 2];
    const Palette& P = kPal[pals[(idx + variation) % pals.size()]];
    RGBf dark = C(P.dark), ca = C(P.a), cb = C(P.b), cl = C(P.light);
    std::vector<float> env = an.env; if (env.empty()) env.assign(64, .6f);
    Canvas cv(out ? W : 1, out ? H : 1);
    const bool draw = out != nullptr;
    char b[1200];
    float sx = W / 1920.f;   // scale factor for sizes

    switch (idx) {
    case 0: { // sound wave
        name = "Sound wave";
        snprintf(b, sizeof b, "Your song's sound wave drawn as a glowing band across the middle of the picture, "
                 "shading from %s on the left to %s on the right, on a %s background. The band is widest where the song is loudest, "
                 "%s. Reading left to right, it %s.",
                 P.a.name, P.b.name, P.dark.name, WhereLoudest(an).c_str(), ShapeWords(an).c_str());
        if (draw) {
            cv.gradientV(Scale(dark, 1.3f), Scale(dark, .6f));
            float cy = H / 2.f, maxh = H * .30f;
            for (int x = 0; x < W; x++) {
                float pos = (float)x / (W - 1) * (env.size() - 1);
                int i = (int)pos; float fr = pos - i;
                float e = env[i] + (env[std::min(i + 1, (int)env.size() - 1)] - env[i]) * fr;
                // fine ripple so it reads as a waveform
                float rip = .75f + .25f * std::fabs(std::sin(x * .09f) * std::sin(x * .023f + 1));
                float h = std::max(2.f, e * rip * maxh);
                RGBf c = Mix(ca, cb, (float)x / (W - 1));
                for (int y = (int)(cy - h); y <= (int)(cy + h); y++) {
                    float t = std::fabs(y - cy) / h;
                    cv.blend(x, y, Mix(cl, c, std::min(1.f, t * 1.4f)), std::clamp(h - std::fabs(y - cy) + .5f, 0.f, 1.f));
                }
            }
            cv.glow(W / 2.f, cy, W * .55f, Mix(ca, cb, .5f), .25f);
        }
        break;
    }
    case 1: { // equalizer bars
        name = "Equalizer bars";
        snprintf(b, sizeof b, "A row of 48 rounded bars rising from the bottom like a music equalizer, on a %s background. "
                 "Their heights follow your song's loudness from start to finish, so the tallest bars are %s. "
                 "Each bar shades from %s at the bottom to %s at the top, with a faint reflection on the floor beneath them.",
                 P.dark.name, WhereLoudest(an).c_str(), P.a.name, P.b.name);
        if (draw) {
            cv.gradientV(Scale(dark, .7f), Scale(dark, 1.4f));
            int n = 48; float gap = W * .004f, bw = (W * .9f - gap * (n - 1)) / n, x0 = W * .05f, floorY = H * .78f;
            for (int i = 0; i < n; i++) {
                float e = env[i * env.size() / n]; float h = (.12f + .88f * e) * H * .6f;
                float bx = x0 + i * (bw + gap);
                for (int y = (int)(floorY - h); y < (int)floorY; y++) {
                    float t = (floorY - y) / (H * .6f);
                    cv.rect(bx, (float)y, bx + bw, (float)y + 1, Mix(ca, cb, std::min(1.f, t)));
                }
                cv.disc(bx + bw / 2, floorY - h, bw / 2, Mix(ca, cb, std::min(1.f, h / (H * .6f))));
                for (int y = (int)floorY + 4; y < (int)(floorY + h * .35f) && y < H; y++) {
                    float t = (y - floorY) / (h * .35f);
                    cv.rect(bx, (float)y, bx + bw, (float)y + 1, ca, .25f * (1 - t));
                }
            }
        }
        break;
    }
    case 2: { // sunset mountains
        name = "Sun over mountains";
        float sunX = rng.r(.25f, .75f);
        const char* where = sunX < .4f ? "left of center" : (sunX > .6f ? "right of center" : "in the center");
        snprintf(b, sizeof b, "A sun low in the sky over three layers of mountains. The sky fades from %s at the top to %s near the horizon. "
                 "A large, glowing %s sun sits %s, just above the peaks with its lower edge dipping behind them. The far mountains are hazy %s and the nearest ones are almost black.",
                 P.dark.name, P.b.name, P.light.name, where, P.a.name);
        if (draw) {
            float hor = H * .62f;
            for (int y = 0; y < H; y++) {
                float t = std::min(1.f, (float)y / hor);
                RGBf c = t < .6f ? Mix(dark, ca, t / .6f) : Mix(ca, cb, (t - .6f) / .4f);
                for (int x = 0; x < W; x++) cv.at(x, y) = c;
            }
            float sx0 = W * sunX, sy0 = hor - H * .13f;
            cv.glow(sx0, sy0, H * .7f, cb, .5f);
            cv.disc(sx0, sy0, H * .14f, cl);
            RGBf layers[3] = {Mix(ca, cb, .35f), Mix(dark, ca, .45f), Scale(dark, .35f)};
            for (int L = 0; L < 3; L++) {
                std::vector<float> h(W);
                float base = hor + L * H * .09f - H * .05f, amp = H * (.13f - L * .02f);
                float p1 = rng.r(0, 6), p2 = rng.r(0, 6), p3 = rng.r(0, 6);
                for (int x = 0; x < W; x++) {
                    float u = (float)x / W;
                    h[x] = base - amp * (.55f * std::fabs(std::sin(u * 3.1f + p1)) + .3f * std::fabs(std::sin(u * 7.3f + p2)) + .15f * std::sin(u * 17.f + p3));
                }
                cv.fillBelow(h, layers[L]);
            }
        }
        break;
    }
    case 3: { // night sky
        name = "Starry night";
        int stars = 250 + (int)an.bpm * 2;
        snprintf(b, sizeof b, "A clear night sky full of small white stars, about %d of them, fading from %s at the top to %s near the bottom. "
                 "A glowing %s crescent moon hangs in the upper right, and a dark, gently rolling hill runs along the bottom edge.",
                 (stars / 50) * 50, P.dark.name, P.a.name, P.light.name);
        if (draw) {
            cv.gradientV(Scale(dark, .8f), Mix(dark, ca, .55f));
            for (int i = 0; i < stars; i++) {
                float x = rng.r(0, W), y = rng.r(0, H * .8f), r = rng.r(.6f, 2.4f) * sx;
                cv.disc(x, y, r, RGBf{255, 255, 250}, rng.r(.5f, 1));
                if (r > 2.f * sx) cv.glow(x, y, r * 6, cl, .15f);
            }
            float mx = W * .78f, my = H * .22f, mr = H * .09f;
            cv.glow(mx - mr * .3f, my, mr * 3, cl, .18f);
            float ox = mx + mr * .45f, oy = my - mr * .15f, orr = mr * .9f;
            for (int y = (int)(my - mr - 2); y <= (int)(my + mr + 2); y++) for (int x = (int)(mx - mr - 2); x <= (int)(mx + mr + 2); x++) {
                float in = std::clamp(mr - std::hypot(x + .5f - mx, y + .5f - my) + .5f, 0.f, 1.f);
                float out2 = std::clamp(std::hypot(x + .5f - ox, y + .5f - oy) - orr + .5f, 0.f, 1.f);
                if (in * out2 > 0) cv.blend(x, y, cl, in * out2);
            }
            std::vector<float> h(W);
            for (int x = 0; x < W; x++) { float u = (float)x / W; h[x] = H * (.88f - .05f * std::sin(u * 3.3f + 1) - .02f * std::sin(u * 9.f)); }
            cv.fillBelow(h, Scale(dark, .3f));
        }
        break;
    }
    case 4: { // vinyl record
        name = "Vinyl record";
        snprintf(b, sizeof b, "A shiny black vinyl record seen from above, filling most of the picture's height and sitting in the center, "
                 "with fine grooves and a soft white sheen across it. Its round center label is %s with a thin %s ring and a small hole in the middle. "
                 "The background is %s with a %s glow behind the record.",
                 P.a.name, P.light.name, P.dark.name, P.b.name);
        if (draw) {
            cv.gradientV(Scale(dark, 1.2f), Scale(dark, .7f));
            float cx = W / 2.f, cy = H / 2.f, R = H * .44f;
            cv.glow(cx, cy, R * 1.6f, cb, .35f);
            for (int y = (int)(cy - R - 2); y <= (int)(cy + R + 2); y++) for (int x = (int)(cx - R - 2); x <= (int)(cx + R + 2); x++) {
                float dx = x + .5f - cx, dy = y + .5f - cy, d = std::hypot(dx, dy);
                float cov = std::clamp(R - d + .5f, 0.f, 1.f); if (cov <= 0) continue;
                float groove = .5f + .5f * std::sin(d * .9f / sx);
                float ang = std::atan2(dy, dx);
                float sheen = std::pow(std::fabs(std::cos(ang - .8f)), 18.f) * 70.f * (d > R * .38f ? 1 : 0);
                float v = 14 + groove * 8 + sheen;
                cv.blend(x, y, RGBf{v, v, v * 1.05f}, cov);
            }
            cv.disc(cx, cy, R * .34f, cl);
            cv.disc(cx, cy, R * .32f, ca);
            cv.disc(cx, cy, R * .03f, Scale(dark, .8f));
        }
        break;
    }
    case 5: { // ripples
        int rings = std::clamp((int)(an.bpm / 10), 6, 18);
        name = "Ripples";
        snprintf(b, sizeof b, "%d smooth rings ripple outward from the center of the picture like circles on water, "
                 "alternating %s and %s and fading as they spread toward the edges. A bright %s glow sits at the very center, on a %s background.",
                 rings, P.a.name, P.b.name, P.light.name, P.dark.name);
        if (draw) {
            float cx = W / 2.f, cy = H / 2.f, maxR = std::hypot(cx, cy);
            for (int y = 0; y < H; y++) for (int x = 0; x < W; x++) {
                float d = std::hypot(x - cx, y - cy) / maxR;
                float ph = d * rings;
                int k = (int)ph; float fr = ph - k;
                float band = std::pow(std::sin(fr * 3.14159f), 6.f);
                RGBf c = (k % 2) ? cb : ca;
                cv.at(x, y) = Mix(dark, c, band * (1 - d) * .95f);
            }
            cv.glow(cx, cy, H * .35f, cl, .8f);
        }
        break;
    }
    case 6: { // bokeh lights
        int n = 40;
        name = "Soft stage lights";
        snprintf(b, sizeof b, "About %d soft, blurry circles of light in %s, %s and %s, scattered over a %s background, "
                 "like out-of-focus stage lights seen through a camera. Some circles are large and faint, others small and bright.",
                 n, P.a.name, P.b.name, P.light.name, P.dark.name);
        if (draw) {
            cv.gradientV(Scale(dark, 1.1f), Scale(dark, .6f));
            RGBf cols[3] = {ca, cb, cl};
            for (int i = 0; i < n; i++) {
                float r = rng.r(.03f, .13f) * H; float x = rng.r(0, W), y = rng.r(0, H);
                RGBf c = cols[rng.next() % 3];
                cv.disc(x, y, r, c, rng.r(.18f, .45f) * (r < .06f * H ? 1.6f : 1.f), r * .25f);
            }
        }
        break;
    }
    case 7: { // guitar
        name = "Electric guitar";
        snprintf(b, sizeof b, "A simple drawing of an electric guitar standing upright on the right side of the picture, with a glossy %s body, "
                 "a dark neck with a headstock at the top, two silver pickups and six thin strings. A soft spotlight in %s shines on it from behind, "
                 "against a %s background. The left side of the picture is left open.",
                 P.a.name, P.b.name, P.dark.name);
        if (draw) {
            cv.gradientV(Scale(dark, 1.1f), Scale(dark, .55f));
            float gx = W * .72f;
            cv.glow(gx, H * .55f, H * .75f, cb, .55f);
            float lowR = H * .17f, upR = H * .13f;
            float lowY = H * .74f, upY = H * .53f;
            RGBf body = ca, edge = Scale(ca, .55f);
            // body outline then fill
            cv.ellipse(gx, lowY, lowR * 1.1f + 5 * sx, lowR + 5 * sx, edge);
            cv.ellipse(gx, upY, upR * 1.05f + 5 * sx, upR + 5 * sx, edge);
            cv.ellipse(gx, lowY, lowR * 1.1f, lowR, body);
            cv.ellipse(gx, upY, upR * 1.05f, upR, body);
            cv.rect(gx - upR * .8f, upY, gx + upR * .8f, lowY, body);
            cv.ellipse(gx - lowR * .4f, lowY - lowR * .3f, lowR * .35f, lowR * .2f, RGBf{255, 255, 255}, .18f); // gloss
            // neck and headstock
            float nw = H * .028f, neckTop = H * .08f;
            cv.rect(gx - nw, neckTop, gx + nw, upY + upR * .2f, RGBf{60, 38, 24});
            cv.rect(gx - nw * 1.6f, neckTop - H * .07f, gx + nw * 1.6f, neckTop + 2, RGBf{40, 26, 18});
            for (int i = 0; i < 6; i++) {
                float py = neckTop - H * .062f + i * H * .011f;
                cv.disc(gx + (i < 3 ? -1 : 1) * nw * 1.9f, py + (i % 3) * H * .007f, 4 * sx, RGBf{200, 200, 205});
            }
            for (int f = 1; f < 14; f++) { float fy = neckTop + f * (upY - neckTop) / 15.f; cv.rect(gx - nw, fy, gx + nw, fy + 2 * sx, RGBf{190, 190, 195}); }
            // pickups, bridge, knobs
            cv.rect(gx - nw * 1.9f, upY + upR * .35f, gx + nw * 1.9f, upY + upR * .62f, RGBf{30, 30, 32});
            cv.rect(gx - nw * 1.9f, lowY - lowR * .45f, gx + nw * 1.9f, lowY - lowR * .2f, RGBf{30, 30, 32});
            for (int p = 0; p < 6; p++) {
                cv.disc(gx - nw * 1.5f + p * nw * .6f, upY + upR * .485f, 3.5f * sx, RGBf{200, 200, 205});
                cv.disc(gx - nw * 1.5f + p * nw * .6f, lowY - lowR * .325f, 3.5f * sx, RGBf{200, 200, 205});
            }
            cv.rect(gx - nw * 1.6f, lowY + lowR * .15f, gx + nw * 1.6f, lowY + lowR * .27f, RGBf{170, 170, 175});
            cv.disc(gx + lowR * .62f, lowY + lowR * .35f, H * .018f, RGBf{25, 25, 25});
            cv.disc(gx + lowR * .40f, lowY + lowR * .58f, H * .018f, RGBf{25, 25, 25});
            for (int s = 0; s < 6; s++) { float x = gx - nw * .75f + s * nw * .3f; cv.rect(x, neckTop, x + 1.6f * sx, lowY + lowR * .21f, RGBf{225, 225, 230}, .9f); }
        }
        break;
    }
    case 8: { // spotlights
        int beams = std::clamp((int)(an.bpm / 30), 3, 6);
        name = "Stage spotlights";
        snprintf(b, sizeof b, "%d beams of %s and %s light fan down from the top of the picture onto an empty stage, through a light haze, "
                 "on a %s background. Where the beams meet the stage floor they make bright pools of %s light.",
                 beams, P.a.name, P.b.name, P.dark.name, P.light.name);
        if (draw) {
            cv.gradientV(Scale(dark, .6f), Scale(dark, 1.2f));
            float floorY = H * .8f;
            for (int i = 0; i < beams; i++) {
                float sxp = W * (i + .5f) / beams, tx = W * .5f + (sxp - W * .5f) * .45f + rng.r(-60, 60) * sx;
                RGBf c = (i % 2) ? cb : ca;
                for (int y = 0; y < (int)floorY; y++) {
                    float t = (float)y / floorY, cxb = sxp + (tx - sxp) * t, half = (20 + 200 * t) * sx;
                    for (int x = std::max(0, (int)(cxb - half * 1.5f)); x < std::min(W, (int)(cxb + half * 1.5f)); x++) {
                        float d = std::fabs(x - cxb) / half; if (d > 1.5f) continue;
                        float f = std::exp(-d * d * 2.f) * (.25f + .35f * t);
                        cv.add(x, y, c, f);
                    }
                }
                cv.glow(tx, floorY, 260 * sx, cl, .5f);
            }
            std::vector<float> h(W, floorY);
            cv.fillBelow(h, Scale(dark, .5f), .85f);
            for (int i = 0; i < beams; i++) { float sxp = W * (i + .5f) / beams; cv.disc(sxp, 6 * sx, 18 * sx, cl); }
        }
        break;
    }
    default: { // waves
        name = "Flowing waves";
        snprintf(b, sizeof b, "Five smooth, layered waves flow across the lower part of the picture from left to right, "
                 "shading from %s in the back to %s in the front, under a sky that fades from %s at the top to a glow of %s just above the waves. "
                 "The waves are gentle curves, not realistic water.",
                 P.a.name, P.b.name, P.dark.name, P.light.name);
        if (draw) {
            for (int y = 0; y < H; y++) { RGBf c = Mix(dark, Mix(cb, cl, .6f), std::min(1.f, (float)y / (H * .5f)) * .85f); for (int x = 0; x < W; x++) cv.at(x, y) = c; }
            for (int L = 0; L < 5; L++) {
                std::vector<float> h(W);
                float base = H * (.45f + L * .1f), amp = H * (.05f + .01f * L);
                float p = rng.r(0, 6), fq = rng.r(2.f, 3.5f);
                for (int x = 0; x < W; x++) { float u = (float)x / W; h[x] = base + amp * std::sin(u * fq * 3.14159f + p) + amp * .4f * std::sin(u * 9.f + p * 2); }
                cv.fillBelow(h, Mix(ca, cb, L / 4.f), .92f);
            }
        }
        break;
    }
    }
    alt = b;
    if (draw) cv.toBGRX(out);
}

} // namespace art
