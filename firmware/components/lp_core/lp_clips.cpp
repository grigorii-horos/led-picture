#include "lp_clips.h"

namespace lp {

namespace {

// Unpack clip i into the buffer: frame 0 as is, frame k = frame k-1 + delta (bytewise, mod 256).
bool unpack(const Scene &s, ClipSet &c, size_t i) {
  const Clip &cl = s.clips[i];
  if (!inflate_bytes(cl.z.data(), cl.z.size(), c.buf.data(), cl.usize)) return false;
  const size_t fb = (size_t) s.cw() * s.ch() * 4;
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
    const bool want = !r.playing && (cl.mode == CLIP_LOOP || (cl.mode == CLIP_ONCE && r.pending) ||
                                     (cl.mode == CLIP_EVERY && !r.wait));
    // one buffer: a clip that finds it taken waits for the next step
    if (want && c.owner < 0 && unpack(s, c, i)) {
      r.playing = true;
      r.pending = false;
      r.t = 0;
      if (cl.mode == CLIP_EVERY) r.wait = r.b_every.range(r.rng, cl.every_lo, cl.every_hi);
    }
  }
}

void clips_draw_layer(const Scene &s, const ClipSet &c, int layer, uint32_t lvis, uint16_t *canvas) {
  if (c.owner < 0) return;
  const Clip &cl = s.clips[c.owner];
  if (cl.layer != layer || !c.rt[c.owner].playing) return;
  const size_t n = (size_t) s.cw() * s.ch();
  uint32_t k = c.rt[c.owner].t / cl.frame_ms;
  if (k >= cl.nframes) k = cl.nframes - 1;
  const uint8_t *px = c.buf.data() + k * n * 4;
  for (size_t i = 0; i < n; i++, px += 4, canvas += 3) {
    uint32_t a = (uint32_t) ((uint64_t) px[3] * lvis >> 16);  // 0..255
    if (!a) continue;
    for (int ch = 0; ch < 3; ch++)
      canvas[ch] = (uint16_t) (((uint32_t) (px[ch] << 8) * a + (uint32_t) canvas[ch] * (255 - a) + 127) / 255);
  }
}

}  // namespace lp
