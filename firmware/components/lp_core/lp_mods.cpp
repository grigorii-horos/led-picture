#include "lp_mods.h"

#include <algorithm>

#include "lp_rng.h"

namespace lp {

namespace {

const uint32_t ONE = 65536;

// sin over one turn, 256 steps, q15 (generated: round(32767 * sin(2 pi i / 256)))
const int16_t SIN[256] = {
    0, 804, 1608, 2410, 3212, 4011, 4808, 5602, 6393, 7179, 7962, 8739, 9512, 10278, 11039, 11793,
    12539, 13279, 14010, 14732, 15446, 16151, 16846, 17530, 18204, 18868, 19519, 20159, 20787, 21403, 22005, 22594,
    23170, 23731, 24279, 24811, 25329, 25832, 26319, 26790, 27245, 27683, 28105, 28510, 28898, 29268, 29621, 29956,
    30273, 30571, 30852, 31113, 31356, 31580, 31785, 31971, 32137, 32285, 32412, 32521, 32609, 32678, 32728, 32757,
    32767, 32757, 32728, 32678, 32609, 32521, 32412, 32285, 32137, 31971, 31785, 31580, 31356, 31113, 30852, 30571,
    30273, 29956, 29621, 29268, 28898, 28510, 28105, 27683, 27245, 26790, 26319, 25832, 25329, 24811, 24279, 23731,
    23170, 22594, 22005, 21403, 20787, 20159, 19519, 18868, 18204, 17530, 16846, 16151, 15446, 14732, 14010, 13279,
    12539, 11793, 11039, 10278, 9512, 8739, 7962, 7179, 6393, 5602, 4808, 4011, 3212, 2410, 1608, 804,
    0, -804, -1608, -2410, -3212, -4011, -4808, -5602, -6393, -7179, -7962, -8739, -9512, -10278, -11039, -11793,
    -12539, -13279, -14010, -14732, -15446, -16151, -16846, -17530, -18204, -18868, -19519, -20159, -20787, -21403, -22005, -22594,
    -23170, -23731, -24279, -24811, -25329, -25832, -26319, -26790, -27245, -27683, -28105, -28510, -28898, -29268, -29621, -29956,
    -30273, -30571, -30852, -31113, -31356, -31580, -31785, -31971, -32137, -32285, -32412, -32521, -32609, -32678, -32728, -32757,
    -32767, -32757, -32728, -32678, -32609, -32521, -32412, -32285, -32137, -31971, -31785, -31580, -31356, -31113, -30852, -30571,
    -30273, -29956, -29621, -29268, -28898, -28510, -28105, -27683, -27245, -26790, -26319, -25832, -25329, -24811, -24279, -23731,
    -23170, -22594, -22005, -21403, -20787, -20159, -19519, -18868, -18204, -17530, -16846, -16151, -15446, -14732, -14010, -13279,
    -12539, -11793, -11039, -10278, -9512, -8739, -7962, -7179, -6393, -5602, -4808, -4011, -3212, -2410, -1608, -804,
};

// phase: 2^32 = one turn; linear interpolation between table entries; result q15
int32_t sin_q15(uint32_t ph) {
  uint32_t i = ph >> 24, f = (ph >> 16) & 255;
  int32_t a = SIN[i], b = SIN[(i + 1) & 255];
  return a + ((b - a) * (int32_t) f) / 256;
}

bool per_pixel(const Mod &m) { return m.kind == MOD_FLICKER || m.kind == MOD_BLINK || m.kind == MOD_SWAY; }

int32_t draw(Rng &r, const Param &p) {
  int64_t span = (int64_t) p.hi - p.lo;
  return span <= 0 ? p.lo : (int32_t) (p.lo + (int64_t) (r.next() % (uint64_t) (span + 1)));
}

// parameter `slot` of pixel i (a Range param was drawn once at init)
int32_t val(const Mod &m, const ModRT &rt, int slot, size_t i) {
  if (m.p[slot].kind == 2) return rt.rv[slot][per_pixel(m) ? i : 0];
  return rt.cur[slot];
}

int32_t clampi(int64_t v, int32_t lo, int32_t hi) { return (int32_t) (v < lo ? lo : v > hi ? hi : v); }

// blink phase length in ms: base (q8 ms) stretched by 1 +- jitter (q8, 0..256)
int32_t blink_len(int32_t base_q8, int32_t jit_q8, Rng &r) {
  int32_t j = clampi(jit_q8, 0, 256);
  int32_t u = (int32_t) (r.next() % 513) - 256;          // -256..256
  int64_t mult = 256 + (int64_t) j * u / 256;            // 0..512
  int64_t ms = (int64_t) (base_q8 > 0 ? base_q8 : 0) * mult / 65536;
  return ms < 1 ? 1 : (int32_t) ms;
}

// flicker position 0..256: three sines (the others at per-pixel random multiples of the first speed)
int32_t flicker_w(const PixelState &s) {
  int32_t v = (sin_q15(s.ph1) + sin_q15(s.ph2) + sin_q15(s.ph3)) / 3;    // -32768..32767
  return ((v + 32768) + 128) >> 8;                       // 0..256
}

}  // namespace

void mods_eval(const Scene &s, const Values &vals, std::vector<ModRT> &rt) {
  for (size_t i = 0; i < s.mods.size() && i < rt.size(); i++)
    for (int k = 0; k < 3; k++) rt[i].cur[k] = eval_param(s.mods[i].p[k], vals);
}

// All storage is sized here, at load; mods_init only refills it.
void mods_alloc(const Scene &s, std::vector<ModRT> &rt) {
  rt.assign(s.mods.size(), ModRT());
  for (size_t mi = 0; mi < s.mods.size(); mi++) {
    const Mod &m = s.mods[mi];
    const int cw = s.layers[m.layer].sw, ch = s.layers[m.layer].sh;  // the target is in the layer's sheet
    ModRT &r = rt[mi];
    const size_t n = m.px.size();
    r.rowstart.assign((size_t) ch + 1, 0);
    for (size_t i = 0; i < n; i++) r.rowstart[m.px[i] / cw + 1]++;
    for (int y = 0; y < ch; y++) r.rowstart[y + 1] += r.rowstart[y];
    r.xmin = cw; r.xmax = -1; r.ymin = ch; r.ymax = -1;
    for (size_t i = 0; i < n; i++) {
      int x = (int) (m.px[i] % cw), y = (int) (m.px[i] / cw);
      r.xmin = std::min(r.xmin, x); r.xmax = std::max(r.xmax, x);
      r.ymin = std::min(r.ymin, y); r.ymax = std::max(r.ymax, y);
    }
    if (per_pixel(m)) r.ps.assign(n, PixelState());
    for (int k = 0; k < 3; k++)
      if (m.p[k].kind == 2) r.rv[k].assign(per_pixel(m) ? n : 1, 0);
    if (m.kind == MOD_GLOW) r.gsrc.assign(n * 3, 0);
    if (m.kind == MOD_SWAY && m.axis == 1) r.lift.assign(n * 4, 0);
  }
}

size_t mods_bytes(const Scene &s) {
  size_t b = s.mods.size() * sizeof(ModRT);
  for (const Mod &m : s.mods) {
    const size_t n = m.px.size();
    b += ((size_t) s.layers[m.layer].sh + 1) * sizeof(uint32_t);
    if (per_pixel(m)) b += n * sizeof(PixelState);
    for (int k = 0; k < 3; k++)
      if (m.p[k].kind == 2) b += (per_pixel(m) ? n : 1) * sizeof(int32_t);
    if (m.kind == MOD_GLOW) b += n * 3 * sizeof(uint16_t);
    if (m.kind == MOD_SWAY && m.axis == 1) b += n * 4 * sizeof(uint64_t);
  }
  return b;
}

// Draw every pixel's phase, rhythm and Range values from the scene seed (no allocation).
void mods_init(const Scene &s, uint32_t seed, const Values &vals, std::vector<ModRT> &rt) {
  mods_eval(s, vals, rt);
  for (size_t mi = 0; mi < s.mods.size(); mi++) {
    const Mod &m = s.mods[mi];
    ModRT &r = rt[mi];
    const size_t n = m.px.size();
    r.wacc = 0;
    if (per_pixel(m)) {
      for (size_t i = 0; i < n; i++) {
        Rng g = stream(seed, (uint32_t) mi, m.px[i]);
        PixelState &p = r.ps[i];
        p.ph1 = g.next();
        p.ph2 = g.next();
        p.ph3 = g.next();
        p.ratio3 = 358 + g.next() % 205;                 // 1.4 .. 2.2
        p.ratio = 115 + g.next() % 104;                  // 0.45 .. 0.85
        p.rate1 = 154 + g.next() % 205;                  // 0.6 .. 1.4: no two pixels share a rhythm
        for (int k = 0; k < 3; k++)
          if (m.p[k].kind == 2) r.rv[k][i] = draw(g, m.p[k]);
        p.on = 1;
        p.rem = 0;
        if (m.kind == MOD_BLINK) {
          int64_t on = std::max<int64_t>(1, val(m, r, 0, i)), off = std::max<int64_t>(1, val(m, r, 1, i));
          p.on = (g.next() % (uint64_t) (on + off)) < (uint64_t) on ? 1 : 0;
          p.rem = 1 + (int32_t) (g.next() % (uint32_t) blink_len(p.on ? val(m, r, 0, i) : val(m, r, 1, i), 0, g));
        }
        p.rng = g.s;
      }
    } else {
      Rng g = stream(seed, (uint32_t) mi, 0xFFFF0000u);
      for (int k = 0; k < 3; k++)
        if (m.p[k].kind == 2) r.rv[k][0] = draw(g, m.p[k]);
    }
  }
}

void mods_step(const Scene &s, std::vector<ModRT> &rt, uint32_t dt) {
  for (size_t mi = 0; mi < s.mods.size() && mi < rt.size(); mi++) {
    const Mod &m = s.mods[mi];
    ModRT &r = rt[mi];
    if (m.kind == MOD_FLICKER || m.kind == MOD_SWAY) {
      int slot = 1;
      for (size_t i = 0; i < r.ps.size(); i++) {
        int64_t per = std::max<int64_t>(256, val(m, r, slot, i));   // q8 ms, at least 1 ms
        PixelState &p = r.ps[i];
        uint64_t inc = ((uint64_t) dt << 40) / (uint64_t) per * p.rate1 >> 8;   // 2^32 per period
        p.ph1 += (uint32_t) inc;
        p.ph2 += (uint32_t) ((inc * p.ratio) >> 8);
        p.ph3 += (uint32_t) ((inc * p.ratio3) >> 8);
      }
    } else if (m.kind == MOD_BLINK) {
      for (size_t i = 0; i < r.ps.size(); i++) {
        PixelState &p = r.ps[i];
        Rng g{p.rng};
        int64_t left = p.rem - (int64_t) dt;
        for (int guard = 0; left <= 0 && guard < 64; guard++) {
          p.on ^= 1;
          left += blink_len(val(m, r, p.on ? 0 : 1, i), val(m, r, 2, i), g);
        }
        if (left <= 0) left = 1;
        p.rem = (int32_t) left;
        p.rng = g.s;
      }
    } else if (m.kind == MOD_WAVE) {
      int64_t len = ((m.dir < 2 ? r.xmax - r.xmin : r.ymax - r.ymin) + 1) * 256;
      int64_t width = std::max<int64_t>(256, val(m, r, 1, 0));
      int64_t period = (len + width) * 1000;
      r.wacc = (r.wacc + (int64_t) dt * val(m, r, 0, 0)) % period;
      if (r.wacc < 0) r.wacc += period;
    }
  }
}

void mod_apply_row(const Mod &m, const ModRT &r, int cw, int y, uint32_t vis, uint64_t *A, uint64_t *S,
                   uint64_t *tmp, int c0, int c1) {
  size_t b = r.rowstart[y], e = r.rowstart[y + 1];
  if (b == e) return;
  if (c0 > 0 || c1 < cw) {  // only the targeted pixels of columns [c0, c1) (sorted by x within the row)
    const uint32_t row = (uint32_t) y * cw;
    b = (size_t) (std::lower_bound(m.px.begin() + b, m.px.begin() + e, row + (uint32_t) c0) - m.px.begin());
    e = (size_t) (std::lower_bound(m.px.begin() + b, m.px.begin() + e, row + (uint32_t) c1) - m.px.begin());
    if (b == e) return;
  }
  if (m.kind == MOD_SWAY) {
    size_t cnt = 0;                      // lift the pixels out of the row, then drop them at x + offset
    for (size_t i = b; i < e; i++, cnt++) {
      int x = (int) (m.px[i] % cw) - c0;
      tmp[cnt * 4] = A[x];
      tmp[cnt * 4 + 1] = S[x * 3];
      tmp[cnt * 4 + 2] = S[x * 3 + 1];
      tmp[cnt * 4 + 3] = S[x * 3 + 2];
      A[x] = S[x * 3] = S[x * 3 + 1] = S[x * 3 + 2] = 0;
    }
    cnt = 0;
    for (size_t i = b; i < e; i++, cnt++) {
      int x = (int) (m.px[i] % cw) - c0;
      int64_t off = (int64_t) val(m, r, 0, i) * sin_q15(r.ps[i].ph1) >> 15;   // q8 px
      int64_t pos = (int64_t) x * 256 + off;
      int64_t x0 = pos >> 8;
      uint32_t f = (uint32_t) (pos & 255);
      for (int t = 0; t < 2; t++) {
        int64_t xx = x0 + t;
        uint32_t w = t ? f : 256 - f;
        if (xx < 0 || xx >= c1 - c0 || !w) continue;
        A[xx] += tmp[cnt * 4] * w >> 8;
        for (int c = 0; c < 3; c++) S[xx * 3 + c] += tmp[cnt * 4 + 1 + c] * w >> 8;
      }
    }
    return;
  }
  for (size_t i = b; i < e; i++) {
    int x = (int) (m.px[i] % cw) - c0;
    uint64_t &a = A[x];
    uint64_t *s = S + x * 3;
    if (m.kind == MOD_FLICKER) {
      int32_t w = flicker_w(r.ps[i]);
      if (m.mode == 0) {
        int32_t st = clampi(val(m, r, 0, i), 0, 256);
        uint32_t f = ONE - (uint32_t) st * (uint32_t) w;
        for (int c = 0; c < 3; c++) s[c] = s[c] * f >> 16;
      } else {
        int32_t pos = m.ncol > 1 ? w * (m.ncol - 1) : 0;          // q8 along the colour list
        int idx = pos >> 8, fr = pos & 255;
        if (idx >= m.ncol - 1) { idx = m.ncol - 1; fr = 0; }
        const uint8_t *c0 = m.col + 4 * idx, *c1 = m.col + 4 * (fr ? idx + 1 : idx);
        uint32_t ch[4];
        for (int c = 0; c < 4; c++) ch[c] = (c0[c] * (256 - fr) + c1[c] * fr + 128) >> 8;
        a = (uint64_t) ch[3] * vis;
        for (int c = 0; c < 3; c++) s[c] = a * ch[c];
      }
    } else if (m.kind == MOD_BLINK) {
      if (!r.ps[i].on) a = s[0] = s[1] = s[2] = 0;
    } else if (m.kind == MOD_WAVE) {
      int64_t width = std::max<int64_t>(256, val(m, r, 1, 0));
      int px = (int) (m.px[i] % cw), py = (int) (m.px[i] / cw);
      int64_t u = (m.dir == 0 ? px - r.xmin : m.dir == 1 ? r.xmax - px : m.dir == 2 ? py - r.ymin : r.ymax - py) * 256;
      int64_t crest = r.wacc / 1000 - width / 2;
      int64_t d = u > crest ? u - crest : crest - u;
      int64_t hw = width / 2;
      int64_t I = 256 - d * 256 / hw;
      if (I <= 0) continue;
      if (m.mode == 0) {
        int32_t st = clampi(val(m, r, 2, 0), -256, 4096);          // strength -1 .. 16
        uint64_t f = (uint64_t) ((int64_t) ONE + (int64_t) st * I);  // q16, >= 0
        for (int c = 0; c < 3; c++) s[c] = s[c] * f >> 16;
      } else {
        uint64_t at = (uint64_t) m.col[3] * vis;
        a = (a * (256 - I) + at * I) / 256;
        for (int c = 0; c < 3; c++) s[c] = (s[c] * (256 - I) + at * m.col[c] * I) / 256;
      }
    }
  }
}

void mod_sway_y(const Mod &m, ModRT &r, int sw, int lo, int hi, uint64_t *A, uint64_t *S, int c0, int c1) {
  const size_t b = r.rowstart[lo], e = r.rowstart[hi];
  const int bw = c1 - c0;
  uint64_t *t = r.lift.data();
  for (size_t i = b; i < e; i++) {  // lift the pixels out of the rows, then drop them at y + offset
    const int x = (int) (m.px[i] % sw) - c0, y = (int) (m.px[i] / sw);
    if (x < 0 || x >= bw) continue;
    const size_t at = (size_t) (y - lo) * bw + x;
    uint64_t *q = t + (i - b) * 4;
    q[0] = A[at];
    for (int c = 0; c < 3; c++) q[1 + c] = S[at * 3 + c];
    A[at] = S[at * 3] = S[at * 3 + 1] = S[at * 3 + 2] = 0;
  }
  for (size_t i = b; i < e; i++) {
    const int x = (int) (m.px[i] % sw) - c0, y = (int) (m.px[i] / sw);
    if (x < 0 || x >= bw) continue;
    int64_t off = (int64_t) val(m, r, 0, i) * sin_q15(r.ps[i].ph1) >> 15;   // q8 px
    int64_t pos = (int64_t) y * 256 + off, y0 = pos >> 8;
    uint32_t f = (uint32_t) (pos & 255);
    const uint64_t *q = t + (i - b) * 4;
    for (int k = 0; k < 2; k++) {
      int64_t yy = y0 + k;
      uint32_t w = k ? f : 256 - f;
      if (yy < lo || yy >= hi || !w) continue;
      const size_t at = (size_t) (yy - lo) * bw + x;
      A[at] += q[0] * w >> 8;
      for (int c = 0; c < 3; c++) S[at * 3 + c] += q[1 + c] * w >> 8;
    }
  }
}

void glow_apply(const Mod &m, ModRT &r, uint16_t *canvas, int cw, int ch, int sw, int ix, int iy) {
  int32_t st = clampi(val(m, r, 0, 0), 0, 256);
  if (!st) return;
  const size_t n = m.px.size();
  for (size_t i = 0; i < n; i++) {  // a source off the canvas gives no light
    int64_t x = (int64_t) (m.px[i] % sw) + ix, y = (int64_t) (m.px[i] / sw) + iy;
    bool in = x >= 0 && y >= 0 && x < cw && y < ch;
    for (int c = 0; c < 3; c++) r.gsrc[i * 3 + c] = in ? canvas[((size_t) y * cw + x) * 3 + c] : 0;
  }
  const int rad = m.radius;
  for (size_t i = 0; i < n; i++) {
    const uint16_t *src = &r.gsrc[i * 3];
    if (!(src[0] | src[1] | src[2])) continue;
    int sx = (int) (m.px[i] % sw) + ix, sy = (int) (m.px[i] / sw) + iy;
    for (int dy = -rad; dy <= rad; dy++)
      for (int dx = -rad; dx <= rad; dx++) {
        int d = std::max(dy < 0 ? -dy : dy, dx < 0 ? -dx : dx);
        int x = sx + dx, y = sy + dy;
        if (!d || x < 0 || y < 0 || x >= cw || y >= ch) continue;
        uint32_t w = (uint32_t) st * (uint32_t) (rad + 1 - d) / (uint32_t) rad;   // q8
        uint16_t *dst = canvas + ((size_t) y * cw + x) * 3;
        for (int c = 0; c < 3; c++) dst[c] = (uint16_t) std::min<uint32_t>(65535, dst[c] + ((uint32_t) src[c] * w >> 8));
      }
  }
}

}  // namespace lp
