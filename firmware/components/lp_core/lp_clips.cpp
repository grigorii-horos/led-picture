#include "lp_clips.h"

#include <algorithm>

namespace lp {

namespace {

// Unpack clip i into the buffer: frame 0 as is, frame k = frame k-1 + delta (bytewise, mod 256).
bool unpack(const Scene &s, ClipSet &c, size_t i) {
  const Clip &cl = s.clips[i];
  if (!inflate_bytes(cl.z.data(), cl.z.size(), c.buf.data(), cl.usize)) return false;
  const size_t fb = (size_t) s.layers[cl.layer].sw * s.layers[cl.layer].sh * 4;
  for (size_t k = 1; k < cl.nframes; k++)
    for (size_t b = 0; b < fb; b++) c.buf[k * fb + b] = (uint8_t) (c.buf[k * fb + b] + c.buf[(k - 1) * fb + b]);
  c.owner = (int) i;
  c.used = cl.usize;
  return true;
}

void stop(ClipSet &c, size_t i) {
  c.rt[i].playing = false;
  c.rt[i].t = 0;
  if (c.owner == (int) i) { c.owner = -1; c.used = 0; }
}

}  // namespace

void clips_alloc(const Scene &s, ClipSet &c) {
  c.rt.assign(s.clips.size(), ClipRT());
  c.buf.assign(s.max_clip_bytes, 0);
  c.owner = -1;
  c.used = 0;
}

size_t clips_bytes(const Scene &s) { return s.clips.size() * sizeof(ClipRT) + s.max_clip_bytes; }

void clips_init(const Scene &s, uint32_t seed, ClipSet &c) {
  c.owner = -1;
  c.used = 0;
  for (size_t i = 0; i < s.clips.size() && i < c.rt.size(); i++) {
    ClipRT &r = c.rt[i];
    r = ClipRT();
    r.rng = stream(seed, (uint32_t) i, 0xC11C0000u);
    r.wait = r.b_every.range(r.rng, s.clips[i].every_lo, s.clips[i].every_hi);
  }
}

void clips_step(const Scene &s, uint32_t mask, ClipSet &c, uint32_t dt) {
  for (size_t i = 0; i < s.clips.size() && i < c.rt.size(); i++) {
    const Clip &cl = s.clips[i];
    ClipRT &r = c.rt[i];
    const bool on = cond_ok(s.conds, cl.cond, mask);
    const bool rose = on && !r.was_on;
    r.was_on = on;
    if (!on) {
      r.pending = false;
      if (r.playing) stop(c, i);
      continue;
    }
    if (rose && cl.mode == CLIP_ONCE) r.pending = true;
    if (cl.mode == CLIP_EVERY && !r.playing && r.wait) r.wait = r.wait > dt ? r.wait - dt : 0;
    if (r.playing) {
      r.t += dt;
      if (r.t >= (uint32_t) cl.nframes * cl.frame_ms) {
        if (cl.mode == CLIP_LOOP) r.t %= (uint32_t) cl.nframes * cl.frame_ms;
        else stop(c, i);
      }
    }
    const bool want = !r.playing && !r.broken && (cl.mode == CLIP_LOOP || (cl.mode == CLIP_ONCE && r.pending) ||
                                     (cl.mode == CLIP_EVERY && !r.wait));
    // one buffer: a clip that finds it taken waits for the next step
    if (want && c.owner < 0 && !(r.broken = !unpack(s, c, i))) {
      r.playing = true;
      r.pending = false;
      r.t = 0;
      if (cl.mode == CLIP_EVERY) r.wait = r.b_every.range(r.rng, cl.every_lo, cl.every_hi);
    }
  }
}

void clips_draw_layer(const Scene &s, const ClipSet &c, const Values &v, int layer, uint32_t lvis, uint16_t *canvas) {
  if (c.owner < 0) return;
  const Clip &cl = s.clips[c.owner];
  if (cl.layer != layer || !c.rt[c.owner].playing) return;
  const Layer &ly = s.layers[layer];
  const int sw = ly.sw, sh = ly.sh, cw = s.cw(), chh = s.ch();
  uint32_t k = c.rt[c.owner].t / cl.frame_ms;
  if (k >= cl.nframes) k = cl.nframes - 1;
  const uint8_t *img = c.buf.data() + (size_t) k * sw * sh * 4;
  int32_t ox, oy;
  layer_offset(ly, v, ox, oy);
  // canvas (x, y) shows frame position (x - ox, y - oy); a whole-pixel offset copies, a fractional one is bilinear
  const int64_t sx0 = -(int64_t) ox, sy0 = -(int64_t) oy;
  const int64_t ix = sx0 >> 8, iy = sy0 >> 8;
  const uint32_t fx = (uint32_t) (sx0 & 255), fy = (uint32_t) (sy0 & 255);
  for (int y = 0; y < chh; y++)
    for (int x = 0; x < cw; x++) {
      uint16_t *d = canvas + ((size_t) y * cw + x) * 3;
      uint32_t a;
      uint64_t cp[3];
      if (!fx && !fy) {
        const int64_t X = x + ix, Y = y + iy;
        if (X < 0 || Y < 0 || X >= sw || Y >= sh) continue;
        const uint8_t *px = img + ((size_t) Y * sw + X) * 4;
        a = (uint32_t) ((uint64_t) px[3] * lvis >> 16);  // 0..255
        if (!a) continue;
        for (int ch = 0; ch < 3; ch++)
          d[ch] = (uint16_t) (((uint32_t) (px[ch] << 8) * a + (uint32_t) d[ch] * (255 - a) + 127) / 255);
        continue;
      }
      uint64_t A = 0, C[3] = {0, 0, 0};
      for (int ty = 0; ty < 2; ty++)
        for (int tx = 0; tx < 2; tx++) {
          const int64_t X = x + ix + tx, Y = y + iy + ty;
          const uint64_t w = (uint64_t) (ty ? fy : 256 - fy) * (tx ? fx : 256 - fx);
          if (!w || X < 0 || Y < 0 || X >= sw || Y >= sh) continue;
          const uint8_t *px = img + ((size_t) Y * sw + X) * 4;
          A += w * px[3];
          for (int ch = 0; ch < 3; ch++) C[ch] += w * px[3] * px[ch];
        }
      a = (uint32_t) ((A * lvis + (1ull << 31)) >> 32);  // 0..255
      if (!a) continue;
      for (int ch = 0; ch < 3; ch++) cp[ch] = (C[ch] * lvis) >> 32;  // premultiplied colour, 0..255 * 255
      for (int ch = 0; ch < 3; ch++)
        d[ch] = (uint16_t) std::min<uint64_t>(65535, (cp[ch] * 256 + (uint64_t) d[ch] * (255 - a) + 127) / 255);
    }
}

}  // namespace lp
