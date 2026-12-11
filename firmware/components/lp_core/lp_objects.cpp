#include "lp_objects.h"

#include <cstdlib>

#include <algorithm>

namespace lp {

namespace {

const uint32_t ONE = 65536;
const uint64_t DEN = 255ull * ONE;

uint32_t rate(uint32_t dt, uint32_t fade_ms) {
  if (!fade_ms) return ONE;
  uint64_t r = ((uint64_t) dt * ONE + fade_ms - 1) / fade_ms;
  return r > ONE ? ONE : (uint32_t) r;
}

void approach(uint32_t &v, uint32_t target, uint32_t r) {
  if (v < target) v = std::min(target, v + r);
  else if (v > target) v = v > target + r ? v - r : target;
}

int64_t isqrt(int64_t v) {
  if (v <= 0) return 0;
  int64_t r = v, x = (r + 1) / 2;
  while (x < r) { r = x; x = (r + v / r) / 2; }
  return r;
}

int64_t rnd(int64_t q8) { return (q8 + 128) >> 8; }

// a Range is drawn from the object's stream, anything else is evaluated now (q8)
int64_t draw(const Param &p, Rng &r, const Values &v) {
  if (p.kind == 2) return p.lo + (int64_t) r.range(0, (uint32_t) ((int64_t) p.hi - p.lo));
  return eval_param(p, v);
}

// the same, a Range drawn from a bag of its quarters (no long streaks of short or long ones)
int64_t draw(const Param &p, Rng &r, Bag4 &b, const Values &v) {
  if (p.kind == 2) return p.lo + (int64_t) b.range(r, 0, (uint32_t) ((int64_t) p.hi - p.lo));
  return eval_param(p, v);
}

int32_t ms_of(int64_t q8) { return q8 <= 0 ? 0 : (int32_t) std::min<int64_t>(q8 >> 8, 1 << 30); }

bool in_group(const Obj &o, uint8_t g) { return o.group == g || o.group2 == g; }

// Live instances (or, with `fresh_only`, those spawned in this step) of group g over all its objects.
int group_count(const Scene &s, const std::vector<ObjRT> &rt, uint8_t g, bool fresh_only) {
  int n = 0;
  for (size_t i = 0; i < s.objs.size(); i++) {
    if (!in_group(s.objs[i], g)) continue;
    if (!fresh_only) n += (int) objs_alive(rt[i]);
    else for (const ObjInst &in : rt[i].inst) n += in.alive && in.fresh;
  }
  return n;
}

// Room in every group of the object (the object's own groups: o.group, o.group2).
bool group_ok(const Scene &s, const std::vector<ObjRT> &rt, const Values &v, const Obj &o) {
  for (uint8_t g : {o.group, o.group2})
    if (g != NO_IDX && (int64_t) group_count(s, rt, g, false) * 256 >= eval_param(s.groups[g].max, v)) return false;
  return true;
}

// A group of the object is below its minimum and has not spawned anything in this step: spawn without the pause.
bool group_forced(const Scene &s, const std::vector<ObjRT> &rt, const Values &v, const Obj &o) {
  for (uint8_t g : {o.group, o.group2}) {
    if (g == NO_IDX) continue;
    int64_t mn = eval_param(s.groups[g].min, v);
    if (mn > 0 && (int64_t) group_count(s, rt, g, false) * 256 < mn && !group_count(s, rt, g, true)) return true;
  }
  return false;
}

bool bbox_out(int64_t x, int64_t y, int sw, int sh, int cw, int ch) {
  int64_t xl = x >> 8, xh = ((x + 255) >> 8) + sw - 1, yl = y >> 8, yh = ((y + 255) >> 8) + sh - 1;
  return xh < 0 || xl >= cw || yh < 0 || yl >= ch;
}

void pick_variant(const Obj &o, ObjRT &r, ObjInst &in) {
  in.spr = o.spr;
  for (int c = 0; c < 4; c++) in.tint[c] = 255;
  if (o.variants.empty()) return;
  const Variant &v = o.variants[r.var.pick(r.rng, (uint32_t) o.variants.size())];
  if (v.kind == 0) in.spr = v.spr;
  else for (int c = 0; c < 4; c++) in.tint[c] = v.rgba[c];
}

void spawn(const Scene &s, const Obj &o, ObjRT &r, ObjInst &in, const Values &v, uint32_t mask) {
  in = ObjInst();
  in.alive = true;
  in.fresh = true;
  in.vis = in.mvis = cond_ok(s.conds, o.cond, mask) ? ONE : 0;
  pick_variant(o, r, in);
  in.speed = (int32_t) draw(o.speed, r.rng, r.b_speed, v);
  size_t n = o.pts.size();
  if (o.behav == B_PASS) {
    in.rev = o.dir_any && r.dir.flip(r.rng);
    const Pt2 &a = o.pts[in.rev ? n - 1 : 0], &b = o.pts[in.rev ? 0 : n - 1];
    in.x = a.x;
    in.y = a.y;
    in.mirror = o.flip && b.x < a.x;
    in.mirror_y = o.flip_y && b.y < a.y;
  } else {
    in.x = o.pts[0].x;
    in.y = o.pts[0].y;
    if (o.behav == B_HOVER) {
      in.hstate = 1;
      in.timer = ms_of(draw(o.dwell, r.rng, r.b_dwell, v));
    }
  }
  in.snx = (int32_t) rnd(in.x);
  in.sny = (int32_t) rnd(in.y);
}

bool move_to(ObjInst &in, int64_t tx, int64_t ty, int64_t step) {
  int64_t dx = tx - in.x, dy = ty - in.y, d = isqrt(dx * dx + dy * dy);
  if (step >= d) { in.x = tx; in.y = ty; return true; }
  in.x += dx * step / d;
  in.y += dy * step / d;
  return false;
}

void move_pass(const Obj &o, ObjInst &in, int64_t adv) {
  int n = (int) o.pts.size();
  in.seg_t += adv;
  int64_t len;
  const Pt2 *a, *b;
  for (;;) {
    a = &o.pts[in.rev ? n - 1 - in.seg : in.seg];
    b = &o.pts[in.rev ? n - 2 - in.seg : in.seg + 1];
    int64_t dx = (int64_t) b->x - a->x, dy = (int64_t) b->y - a->y;
    len = isqrt(dx * dx + dy * dy);
    if (in.seg_t >= len && in.seg < n - 2) { in.seg_t -= len; in.seg++; continue; }
    break;
  }
  in.ended = in.seg == n - 2 && in.seg_t >= len;
  if (!len) { in.x = b->x; in.y = b->y; return; }
  in.x = a->x + ((int64_t) b->x - a->x) * in.seg_t / len;  // past the end it goes on straight
  in.y = a->y + ((int64_t) b->y - a->y) * in.seg_t / len;
}

void move_hover(const Scene &s, const Obj &o, ObjRT &r, ObjInst &in, const Values &v, int64_t adv, uint32_t dt) {
  const Sprite &sp = s.sprites[in.spr];
  size_t n = o.pts.size();
  if (in.hstate == 0 || in.hstate == 2) {
    int64_t tx = in.hstate == 0 ? o.pts[in.tgt].x : in.ex, ty = in.hstate == 0 ? o.pts[in.tgt].y : in.ey;
    if (move_to(in, tx, ty, adv)) {
      if (in.hstate == 0) { in.hstate = 1; in.timer = ms_of(draw(o.dwell, r.rng, r.b_dwell, v)); }
      else { in.hstate = 3; in.timer = ms_of(draw(o.away, r.rng, r.b_away, v)); }
    }
  } else if (in.hstate == 1) {
    in.timer -= (int32_t) dt;
    if (in.timer > 0) return;
    int64_t chance = std::max<int64_t>(0, std::min<int64_t>(256, draw(o.leave, r.rng, v)));
    if (r.leave.roll(r.rng, (uint32_t) chance << 8)) {
      const Layer &ly = s.layers[o.layer];  // it leaves through the nearest edge of its sheet
      int64_t cw = (int64_t) ly.sw * 256, ch = (int64_t) ly.sh * 256, dl = in.x, dr = cw - in.x, dtp = in.y, db = ch - in.y;
      int64_t m = std::min(std::min(dl, dr), std::min(dtp, db));
      in.ex = in.x;
      in.ey = in.y;
      if (m == dl) in.ex = -(int64_t) (sp.w + 2) * 256;
      else if (m == dr) in.ex = cw + 2 * 256;
      else if (m == dtp) in.ey = -(int64_t) (sp.h + 2) * 256;
      else in.ey = ch + 2 * 256;
      in.hstate = 2;
    } else {
      if (n > 1) in.tgt = (uint8_t) r.spot.pick(r.rng, (uint32_t) n, in.tgt);
      in.hstate = 0;
    }
  } else {
    in.timer -= (int32_t) dt;
    if (in.timer <= 0) {
      in.tgt = (uint8_t) r.spot.pick(r.rng, (uint32_t) n);
      in.hstate = 0;
    }
  }
}

void step_follower(const Scene &s, const Obj &o, ObjRT &r, const ObjRT &m, const Values &v, uint32_t mask,
                   uint32_t dt) {
  for (size_t k = 0; k < r.inst.size(); k++) {
    ObjInst &in = r.inst[k];
    const ObjInst &p = m.inst[k];
    if (!p.alive) { in.alive = false; continue; }
    if (!in.alive) {
      in = ObjInst();
      in.alive = true;
      in.vis = cond_ok(s.conds, o.cond, mask) ? ONE : 0;
      pick_variant(o, r, in);
    }
    in.age_ms = p.age_ms;
    if (o.follow_mode == FOLLOW_ATTACH) {
      // a mirrored parent mirrors the offset (parent width - dx - child width) and the child's sprite; the offset is
      // in the parent's sheet, the child sits in its own layer's sheet (the difference of the two layer offsets)
      in.mirror = p.mirror;
      in.mirror_y = p.mirror_y;
      int64_t pw = (int64_t) s.sprites[p.spr].w * 256, cw = (int64_t) s.sprites[in.spr].w * 256;
      int64_t ph = (int64_t) s.sprites[p.spr].h * 256, chh = (int64_t) s.sprites[in.spr].h * 256;
      int32_t pox, poy, cox, coy;
      layer_offset(s.layers[s.objs[o.follow].layer], v, pox, poy);
      layer_offset(s.layers[o.layer], v, cox, coy);
      in.x = p.x + (p.mirror ? pw - o.dx - cw : o.dx) + ((int64_t) pox - cox);
      in.y = p.y + (p.mirror_y ? ph - o.dy - chh : o.dy) + ((int64_t) poy - coy);
    }
    else { in.x = o.pts[0].x; in.y = o.pts[0].y; }
    approach(in.vis, cond_ok(s.conds, o.cond, mask) ? ONE : 0, rate(dt, o.fade_ms));
    in.mvis = (uint32_t) ((uint64_t) in.vis * p.mvis / ONE);
  }
}

void step_obj(const Scene &s, const Obj &o, std::vector<ObjRT> &rt, size_t oi, const Values &v, uint32_t mask,
              uint32_t dt) {
  ObjRT &r = rt[oi];
  bool cond = cond_ok(s.conds, o.cond, mask);
  for (ObjInst &in : r.inst) {
    if (!in.alive) {
      if (o.behav != B_PASS) continue;
      in.wait = (int32_t) std::max<int64_t>(0, (int64_t) in.wait - dt);  // clamped: a long block must not wrap
      bool moves = o.speed.kind == 2 ? o.speed.hi > 0 : eval_param(o.speed, v) > 0;  // speed 0: no spawn
      // the cheap tests first: a pausing instance (nearly every dead one) must not count its groups every step
      if (cond && moves && (in.wait <= 0 || group_forced(s, rt, v, o)) && group_ok(s, rt, v, o))
        spawn(s, o, r, in, v, mask);
      continue;
    }
    in.age_ms += dt;
    approach(in.vis, cond ? ONE : 0, rate(dt, o.fade_ms));
    in.mvis = in.vis;
    if (o.behav == B_STILL) continue;
    int64_t sp = o.speed.kind == 2 || o.speed_spawn ? in.speed : eval_param(o.speed, v);
    if (o.behav == B_PASS && sp < 16) sp = 16;  // a crossing never stalls: at least 1/16 px/s, it leaves
    int64_t tot = (sp > 0 ? sp * dt : 0) + in.carry, adv = tot / 1000;  // the remainder carries over
    in.carry = (int32_t) (tot % 1000);
    if (o.behav == B_PASS) move_pass(o, in, adv);
    else move_hover(s, o, r, in, v, adv, dt);
    if (o.motion == MOTION_TRAIL) {
      int32_t sx = (int32_t) rnd(in.x), sy = (int32_t) rnd(in.y);
      if (sx != in.snx || sy != in.sny) {
        in.has_trail = true;
        in.tx = in.snx;
        in.ty = in.sny;
        in.trail_age = 0;
        int64_t step_ms = sp > 0 ? 1000 * 256 / sp : 200;
        in.trail_ms = (uint32_t) std::max<int64_t>(1, std::min<int64_t>(200, step_ms * 6 / 10));
        in.snx = sx;
        in.sny = sy;
      } else if (in.has_trail) {
        in.trail_age += dt;
        if (in.trail_age >= in.trail_ms) in.has_trail = false;
      }
    }
    if (o.behav == B_PASS) {
      const Sprite &spr = s.sprites[in.spr];
      const Layer &ly = s.layers[o.layer];  // it lives until it has left its layer's sheet
      bool out = bbox_out(in.x, in.y, spr.w, spr.h, ly.sw, ly.sh);
      if (!out) in.seen = true;
      if (out && (in.seen || in.ended) && !in.has_trail) {
        in.alive = false;
        in.wait = ms_of(draw(o.pause, r.rng, r.b_pause, v));
      }
    }
  }
}

// One blended contribution to a canvas pixel: A = sum of weight * alpha (scale 255 * 65536), S = the same
// times colour (0..255).
void blend_px(uint16_t *d, uint64_t A, const uint64_t *S, uint8_t mode) {
  if (A > DEN) A = DEN;
  for (int c = 0; c < 3; c++) {
    uint64_t dc = d[c], v;
    if (mode == BLEND_LIGHT) v = std::min<uint64_t>(65535, dc + (S[c] * 256 + DEN / 2) / DEN);
    else if (mode == BLEND_SHADE) v = (dc * (DEN * 255 - A * 255 + S[c]) + DEN * 255 / 2) / (DEN * 255);
    else v = (S[c] * 256 + dc * (DEN - A) + 127ull * ONE) / DEN;
    d[c] = (uint16_t) std::min<uint64_t>(v, 65535);
  }
}

// The sprite phase laid over the canvas at (px, py) q8: whole pixels (snap) or bilinear, the premultiplied
// sprite resampled so a solid interior stays solid; weights (1-|dx|)(1-|dy|).
void blend_clip(uint16_t *d, uint64_t A, const uint64_t *S, uint8_t mode, uint32_t cover) {
  if (cover >= 65536) { blend_px(d, A, S, mode); return; }
  uint64_t s2[3] = {S[0] * cover >> 16, S[1] * cover >> 16, S[2] * cover >> 16};
  blend_px(d, A * cover >> 16, s2, mode);
}

void draw_sprite(uint16_t *canvas, int cw, int ch, const Sprite &sp, int phase, const uint8_t *tint, bool mirror,
                 bool mirror_y, int64_t px, int64_t py, bool snap, uint32_t alpha, uint8_t blend, const SheetClip &clip) {
  int64_t x0 = snap ? rnd(px) : px >> 8, y0 = snap ? rnd(py) : py >> 8;
  int fx = snap ? 0 : (int) (px & 255), fy = snap ? 0 : (int) (py & 255);
  const uint8_t *img = sp.rgba.data() + (size_t) phase * sp.w * sp.h * 4;
  for (int64_t Y = y0; Y <= y0 + sp.h - (fy ? 0 : 1); Y++) {
    if (Y < 0 || Y >= ch) continue;
    for (int64_t X = x0; X <= x0 + sp.w - (fx ? 0 : 1); X++) {
      if (X < 0 || X >= cw) continue;
      uint64_t A = 0, S[3] = {0, 0, 0};
      for (int ty = 0; ty < 2; ty++) {
        int64_t sy = Y - y0 - ty;
        uint32_t wy = ty ? fy : 256 - fy;
        if (!wy || sy < 0 || sy >= sp.h) continue;
        for (int tx = 0; tx < 2; tx++) {
          int64_t sx = X - x0 - tx;
          uint32_t wx = tx ? fx : 256 - fx;
          if (!wx || sx < 0 || sx >= sp.w) continue;
          const uint8_t *p = img + ((size_t) (mirror_y ? sp.h - 1 - sy : sy) * sp.w + (mirror ? sp.w - 1 - sx : sx)) * 4;
          uint64_t w = (uint64_t) wx * wy * alpha / ONE;
          uint64_t pa = (uint64_t) p[3] * tint[3] / 255;
          A += w * pa;
          for (int c = 0; c < 3; c++) S[c] += w * pa * ((uint32_t) p[c] * tint[c] / 255);
        }
      }
      if (!A) continue;
      uint32_t cv = clip.cover(X, Y);
      if (cv) blend_clip(canvas + ((size_t) Y * cw + X) * 3, A, S, blend, cv);
    }
  }
}

// round(a / b) for b > 0
int64_t rdiv(int64_t a, int64_t b) {
  int64_t n = 2 * a + b, d = 2 * b;
  return n >= 0 ? n / d : -((-n + d - 1) / d);
}

// Liang-Barsky: clip the integer segment (x, y) - (x1, y1) to [lo_x, hi_x] x [lo_y, hi_y], the new ends rounded to
// whole pixels. False when nothing of it is inside.
bool clip_segment(int64_t &x, int64_t &y, int64_t &x1, int64_t &y1, int64_t lo_x, int64_t lo_y, int64_t hi_x,
                  int64_t hi_y) {
  const int64_t dx = x1 - x, dy = y1 - y;
  int64_t n0 = 0, d0 = 1, n1 = 1, d1 = 1;  // t0 = n0 / d0, t1 = n1 / d1, denominators positive
  const int64_t p[4] = {-dx, dx, -dy, dy}, q[4] = {x - lo_x, hi_x - x, y - lo_y, hi_y - y};
  for (int i = 0; i < 4; i++) {
    if (!p[i]) {
      if (q[i] < 0) return false;
      continue;
    }
    int64_t n = p[i] < 0 ? -q[i] : q[i], d = p[i] < 0 ? -p[i] : p[i];
    if (p[i] < 0) {
      if (n * d0 > n0 * d) { n0 = n; d0 = d; }  // t0 = max(t0, t)
    } else if (n * d1 < n1 * d) { n1 = n; d1 = d; }  // t1 = min(t1, t)
  }
  if (n0 * d1 > n1 * d0) return false;
  const int64_t ax = x + rdiv(dx * n0, d0), ay = y + rdiv(dy * n0, d0);
  x1 = x + rdiv(dx * n1, d1);
  y1 = y + rdiv(dy * n1, d1);
  x = ax;
  y = ay;
  return true;
}

// An anchor in canvas coordinates (q8): a fixed point of the line's sheet through its layer's offset (lx, ly), or the
// object's position through its own layer's offset plus the anchor's offset.
bool anchor_pos(const Scene &s, const std::vector<ObjRT> &rt, const Values &v, const Anchor &a, int32_t lx, int32_t ly,
                int64_t &x, int64_t &y, uint32_t &vis) {
  if (a.kind == 0) { x = (int64_t) a.x + lx; y = (int64_t) a.y + ly; return true; }
  int32_t ox, oy;
  layer_offset(s.layers[s.objs[a.obj].layer], v, ox, oy);
  for (const ObjInst &in : rt[a.obj].inst)
    if (in.alive && in.mvis) { x = in.x + a.x + ox; y = in.y + a.y + oy; vis = std::min(vis, in.mvis); return true; }
  return false;
}

void draw_line(const Scene &s, const std::vector<ObjRT> &rt, const Values &v, const Line &l, int32_t lx, int32_t ly,
               uint32_t lvis, uint16_t *canvas, const SheetClip &clip) {
  int64_t ax, ay, bx, by;
  uint32_t vis = ONE;
  if (!anchor_pos(s, rt, v, l.a, lx, ly, ax, ay, vis) || !anchor_pos(s, rt, v, l.b, lx, ly, bx, by, vis)) return;
  uint64_t A = (uint64_t) l.rgba[3] * ((uint64_t) vis * lvis / ONE);
  if (!A) return;
  uint64_t S[3] = {A * l.rgba[0], A * l.rgba[1], A * l.rgba[2]};
  int64_t x = rnd(ax), y = rnd(ay), x1 = rnd(bx), y1 = rnd(by);
  // an end far outside (a wide sheet, an object far out on its path) must not make the line millions of steps long:
  // such a segment is clipped to the window (one pixel around the canvas), which keeps its slope
  const int64_t sx0 = -(int64_t) s.cw() - LINE_SLACK, sx1 = 2 * (int64_t) s.cw() + LINE_SLACK;
  const int64_t sy0 = -(int64_t) s.ch() - LINE_SLACK, sy1 = 2 * (int64_t) s.ch() + LINE_SLACK;
  auto inband = [&](int64_t px, int64_t py) { return px >= sx0 && px <= sx1 && py >= sy0 && py <= sy1; };
  if (!inband(x, y) || !inband(x1, y1)) {
    if (!clip_segment(x, y, x1, y1, -1, -1, s.cw(), s.ch())) return;
  }
  int64_t dx = std::abs(x1 - x), dy = -std::abs(y1 - y), sx = x < x1 ? 1 : -1, sy = y < y1 ? 1 : -1, err = dx + dy;
  const int cw = s.cw(), ch = s.ch();
  for (;;) {
    if (x >= 0 && x < cw && y >= 0 && y < ch) {
      uint32_t cv = clip.cover(x, y);
      if (cv) blend_clip(canvas + ((size_t) y * cw + x) * 3, A, S, BLEND_NORMAL, cv);
    }
    if (x == x1 && y == y1) break;
    int64_t e2 = 2 * err;
    if (e2 >= dy) { err += dy; x += sx; }
    if (e2 <= dx) { err += dx; y += sy; }
  }
}

}  // namespace

void obj_blend_px(uint16_t *d, uint64_t A, const uint64_t *S, uint8_t mode) { blend_px(d, A, S, mode); }
void obj_blend_px_clip(uint16_t *d, uint64_t A, const uint64_t *S, uint8_t mode, uint32_t cover) {
  blend_clip(d, A, S, mode, cover);
}

SheetClip sheet_clip(const Scene &s, const Layer &l, int32_t lx, int32_t ly) {
  SheetClip c;
  c.x0 = lx;
  c.y0 = ly;
  c.x1 = (int64_t) lx + (int64_t) l.sw * 256;
  c.y1 = (int64_t) ly + (int64_t) l.sh * 256;
  c.full = c.x0 <= 0 && c.y0 <= 0 && c.x1 >= (int64_t) s.cw() * 256 && c.y1 >= (int64_t) s.ch() * 256;
  return c;
}

unsigned objs_alive(const ObjRT &r) {
  unsigned n = 0;
  for (const ObjInst &in : r.inst) n += in.alive;
  return n;
}

void objs_alloc(const Scene &s, std::vector<ObjRT> &rt) {
  rt.assign(s.objs.size(), ObjRT());
  for (size_t i = 0; i < s.objs.size(); i++) rt[i].inst.assign(s.objs[i].max_alive, ObjInst());
}

size_t objs_bytes(const Scene &s) {
  size_t b = s.objs.size() * sizeof(ObjRT);
  for (const Obj &o : s.objs) b += o.max_alive * sizeof(ObjInst);
  return b;
}

void objs_init(const Scene &s, uint32_t seed, const Values &v, uint32_t mask, std::vector<ObjRT> &rt) {
  for (size_t i = 0; i < s.objs.size(); i++) {
    const Obj &o = s.objs[i];
    ObjRT &r = rt[i];
    std::vector<ObjInst> pool = std::move(r.inst);   // keep the pool (no allocation), reset everything else
    r = ObjRT();
    r.inst = std::move(pool);
    r.rng = stream(seed, (uint32_t) i, 0x0B1E0000u);
    r.leave.acc = (int32_t) (r.rng.next() & 0xFFFF) - 32768;   // not every scene's first leave late
    for (ObjInst &in : r.inst) in = ObjInst();
    if (o.follow_mode != FOLLOW_NONE) continue;
    for (ObjInst &in : r.inst) {
      if (o.behav == B_PASS) in.wait = ms_of(draw(o.pause, r.rng, r.b_pause, v));
      else if ((o.behav == B_STILL || o.behav == B_HOVER) && group_ok(s, rt, v, o)) spawn(s, o, r, in, v, mask);
    }
  }
  objs_step(s, v, mask, rt, 0);   // followers pick up their parents
}

void objs_step(const Scene &s, const Values &v, uint32_t mask, std::vector<ObjRT> &rt, uint32_t dt_ms) {
  for (ObjRT &r : rt)
    for (ObjInst &in : r.inst) in.fresh = false;
  for (size_t i = 0; i < s.objs.size(); i++) {
    const Obj &o = s.objs[i];
    if (o.behav == B_NONE) continue;  // unknown behaviour kind (also for a follower): never spawns
    if (o.follow_mode != FOLLOW_NONE) step_follower(s, o, rt[i], rt[o.follow], v, mask, dt_ms);
    else if (o.behav != B_NONE) step_obj(s, o, rt, i, v, mask, dt_ms);
  }
}

void objs_draw_layer(const Scene &s, const std::vector<ObjRT> &rt, const Values &v, int layer, uint32_t lvis,
                     uint16_t *canvas) {
  const int cw = s.cw(), ch = s.ch();
  int32_t lx, ly;
  layer_offset(s.layers[layer], v, lx, ly);
  const SheetClip clip = sheet_clip(s, s.layers[layer], lx, ly);
  for (const Line &l : s.lines)
    if (l.layer == layer) draw_line(s, rt, v, l, lx, ly, lvis, canvas, clip);
  for (size_t i = 0; i < s.objs.size(); i++) {
    const Obj &o = s.objs[i];
    if (o.layer != layer) continue;
    for (const ObjInst &in : rt[i].inst) {
      uint32_t alpha = (uint32_t) ((uint64_t) in.mvis * lvis / ONE);
      if (!in.alive || !alpha) continue;
      const Sprite &sp = s.sprites[in.spr];
      int ph = sp.nph > 1 && sp.phase_ms ? (int) ((in.age_ms / sp.phase_ms) % sp.nph) : 0;
      bool snap = o.motion != MOTION_SMOOTH;
      if (in.has_trail) {
        uint32_t ta = (uint32_t) ((uint64_t) alpha * (in.trail_ms - in.trail_age) / (3ull * in.trail_ms));
        draw_sprite(canvas, cw, ch, sp, ph, in.tint, in.mirror, in.mirror_y, (int64_t) in.tx * 256 + lx,
                    (int64_t) in.ty * 256 + ly, true, ta, o.blend, clip);
      }
      draw_sprite(canvas, cw, ch, sp, ph, in.tint, in.mirror, in.mirror_y, in.x + lx, in.y + ly, snap, alpha, o.blend,
                  clip);
    }
  }
}

}  // namespace lp
