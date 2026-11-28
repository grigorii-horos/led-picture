#include "lp_particles.h"

#include <cstdlib>

#include <algorithm>

namespace lp {

namespace {

const uint32_t ONE = 65536;
const int KILL = 16;  // a particle this many cells outside the canvas is dropped
const uint32_t LONG_STEP_MS = 64;  // a step longer than this (warmup) spreads the spawns over itself
const uint32_t SEQ0 = 0xFFFFFFF0u;  // landing counter starts near the wrap: the signed-difference order is exercised at once

// sine over one turn of 256 steps, q15: a parabola per half turn (error under 6 %, wobble does not need more)
int32_t sin_q15(uint32_t ph) {
  int32_t t = (int32_t) (ph & 127), v = t * (128 - t) * 8;
  return (ph & 128) ? -v : v;
}

int64_t draw(const Param &p, Rng &r, const Values &v) {
  if (p.kind == 2) return p.lo + (int64_t) r.range(0, (uint32_t) (p.hi - p.lo));
  return eval_param(p, v);
}

int32_t ms_of(int64_t q8) { return q8 <= 0 ? 0 : (int32_t) std::min<int64_t>(q8 >> 8, 1 << 30); }

int cell(int64_t q8) { return (int) ((q8 + 128) >> 8); }
// the cell for landing: a position inside the canvas never rounds up to the cell past its last row / column
int in_cell(int64_t q8, int n) { return q8 >= 0 && q8 < (int64_t) n * 256 ? std::min(cell(q8), n - 1) : cell(q8); }

int32_t wobble(const Part &p, int32_t amp) {
  if (!amp) return 0;
  uint32_t ph = (uint32_t) (((uint64_t) p.age_ms * 256 / p.wper + p.wph) & 255);
  return (int32_t) ((int64_t) amp * sin_q15(ph) >> 15);
}

uint32_t rate(uint32_t dt, uint32_t ms) {
  if (!ms) return ONE;
  uint64_t r = ((uint64_t) dt * ONE + ms - 1) / ms;
  return r > ONE ? ONE : (uint32_t) r;
}

bool older(uint32_t a, uint32_t b) { return (int32_t) (a - b) < 0; }

// A lying particle takes a free slot of the surface; with none left the one that is nearly gone (or the oldest) is dropped.
void occ_set(SurfRT &sf, int cw, int x, int y, bool on) {
  size_t i = (size_t) y * cw + x;
  if (on) sf.occ[i >> 3] |= (uint8_t) (1u << (i & 7));
  else sf.occ[i >> 3] &= (uint8_t) ~(1u << (i & 7));
}

bool occupied(const SurfRT &sf, int cw, int x, int y) {
  size_t i = (size_t) y * cw + x;
  return sf.occ[i >> 3] >> (i & 7) & 1;
}

// the slot is about to be reused: free its cell
Lying *take_slot(SurfRT &sf, int cw) {
  Lying *best = nullptr;
  for (Lying &l : sf.pool)
    if (l.state == LY_FREE) return &l;
  for (Lying &l : sf.pool)
    if (l.state == LY_MELT && (!best || l.vis < best->vis)) best = &l;
  if (!best)
    for (Lying &l : sf.pool)
      if (!best || older(l.seq, best->seq)) best = &l;
  occ_set(sf, cw, best->x, best->y, false);
  return best;
}

void land(const Scene &s, const PSrc &S, size_t si, SrcRT &R, SurfRT &sf, const Surface &def, Part &p, int cx, int cy,
          const Values &v) {
  Lying *l = take_slot(sf, s.cw());
  *l = Lying();
  l->state = LY_LYING;
  l->src = (uint8_t) si;
  l->plane = p.plane;
  l->col = p.col;
  l->x = (int16_t) cx;
  l->y = (int16_t) cy;
  l->timer = ms_of(draw(S.lie_ms, R.rng, v));
  l->seq = ++sf.seq;
  l->vis = ONE;
  occ_set(sf, s.cw(), cx, cy, true);
  p.alive = false;
  R.landed++;
  unsigned n = 0;
  for (const Lying &o : sf.pool) n += o.state == LY_LYING;
  while (n > def.max_lying) {  // over the limit: the oldest starts to melt now
    Lying *old = nullptr;
    for (Lying &o : sf.pool)
      if (o.state == LY_LYING && (!old || older(o.seq, old->seq))) old = &o;
    old->state = LY_MELT;
    n--;
  }
  sf.peak = std::max<uint32_t>(sf.peak, std::min<uint32_t>(n, def.max_lying));
}

void kill(SrcRT &R, Part &p) {
  p.alive = false;
  R.died++;
}

// scatter: a random mask cell of the particle's column (its row is the lowest the particle may land at)
int16_t pick_target(const Scene &s, const Plane &P, Rng &rng, int32_t x) {
  if (!P.scatter || P.surface == NO_IDX) return 0;
  const Surface &def = s.surfs[P.surface];
  const int cw = s.cw(), ch = s.ch(), col = std::max(0, std::min<int>(cw - 1, x >> 8));
  int n = 0;
  for (int y = 0; y < ch; y++) n += def.at(col, y, cw, ch);
  if (!n) return 0;
  int k = (int) rng.range(0, (uint32_t) n - 1);
  for (int y = 0; y < ch; y++)
    if (def.at(col, y, cw, ch) && !k--) return (int16_t) y;
  return 0;
}

// q8 x in [0, w px): the column from the source's deck (each column once before a repeat), a random spot in it
uint32_t deck_x(SrcRT &R, uint32_t w) {
  uint32_t col = R.cols.pick(R.rng, w);
  return col * 256 + R.rng.range(0, 255);
}

// a new particle takes a free slot; null when the pool is full
Part *spawn(const Scene &s, const PSrc &S, SrcRT &R, const Values &v, int64_t px, int64_t py, bool at_parent) {
  Part *slot = nullptr;
  for (Part &p : R.p)
    if (!p.alive) { slot = &p; break; }
  if (!slot) return nullptr;
  Part q;
  q.alive = true;
  uint32_t r = R.rng.range(0, S.share_total - 1);
  size_t pl = 0;
  while (r >= S.planes[pl].share) r -= S.planes[pl++].share;
  const Plane &P = S.planes[pl];
  q.plane = (uint8_t) pl;
  q.col = (uint8_t) R.rng.range(0, S.ncol - 1u);
  int64_t vel = draw(S.velocity, R.rng, v);
  q.vy = (int32_t) (vel * P.speed >> 8);
  q.life = ms_of(draw(S.life, R.rng, v));
  q.wph = (uint8_t) (R.rng.next() & 255);
  q.wper = (uint16_t) R.rng.range(1500, 2500);
  if (at_parent) { q.x = (int32_t) px; q.y = (int32_t) py; }
  else if (S.area == AREA_RECT) {
    q.x = (int32_t) (S.rx * 256 + deck_x(R, (uint32_t) S.rw));
    q.y = (int32_t) (S.ry * 256 + R.rng.range(0, S.rh * 256u - 1));
  } else {
    q.x = (int32_t) deck_x(R, (uint32_t) s.cw());
    q.y = (int32_t) (R.rng.range(0, 255) + (vel >= 0 ? 0 : (s.ch() - 1) * 256));
  }
  q.tgt = pick_target(s, P, R.rng, q.x);
  q.fin = ms_of(draw(S.fade_in, R.rng, v));  // last draw: a scene without fade-in keeps its stream
  int col = std::max(0, std::min<int>(s.cw() - 1, q.x >> 8));
  R.hist[col]++;
  R.pspawn[pl]++;
  R.spawned++;
  *slot = q;
  return slot;
}

// One particle moves dt ms: age, life, drift, wobble, and a walk over the cells between its old and new position
// (a long step must not jump over a surface), landing, leaving the canvas.
void advance_part(const Scene &s, size_t si, PartRT &rt, const Values &v, Part &p, int32_t drift, int32_t wamp,
                  uint32_t dt) {
  const PSrc &S = s.psrcs[si];
  SrcRT &R = rt.src[si];
  const int cw = s.cw(), ch = s.ch();
  const Plane &P = S.planes[p.plane];
  int X0 = in_cell((int64_t) p.x + wobble(p, wamp), cw), Y0 = in_cell(p.y, ch);
  p.age_ms += dt;
  int64_t vx = (int64_t) drift * P.speed >> 8;
  if (!p.life && !p.vy && !vx) {  // no life limit and no way to move: it would pin its slot for ever
    p.idle += (int32_t) dt;
    if (p.idle >= 2000) { kill(R, p); return; }
  } else {
    p.idle = 0;
  }
  if (p.grace > 0) p.grace -= (int32_t) dt;
  if (p.life > 0 && (int64_t) p.age_ms >= p.life) { kill(R, p); return; }
  int64_t ty = (int64_t) p.vy * dt + p.carry_y, tx = vx * dt + p.carry_x;
  p.carry_y = (int32_t) (ty % 1000);
  p.carry_x = (int32_t) (tx % 1000);
  p.y += (int32_t) (ty / 1000);
  p.x += (int32_t) (tx / 1000);
  int X1 = in_cell((int64_t) p.x + wobble(p, wamp), cw), Y1 = in_cell(p.y, ch);
  if (P.surface != NO_IDX && p.vy > 0 && p.grace <= 0) {
    const Surface &def = s.surfs[P.surface];
    SurfRT &sf = rt.surf[P.surface];
    int n = std::max(std::abs(X1 - X0), std::abs(Y1 - Y0));
    bool landed = false;
    for (int i = 1; i <= n && !landed; i++) {
      int cx = X0 + (X1 - X0) * i / n, cy = Y0 + (Y1 - Y0) * i / n;
      if (!def.at(cx, cy, cw, ch) || (P.scatter && cy < p.tgt)) continue;
      if (occupied(sf, cw, cx, cy)) { p.alive = false; R.absorbed++; }   // merges into the pile
      else land(s, S, si, R, sf, def, p, cx, cy, v);
      landed = true;
    }
    if (landed) return;
  }
  if (X1 < -KILL || X1 > cw + KILL || Y1 < -KILL || Y1 > ch + KILL) kill(R, p);
}

void step_src(const Scene &s, size_t si, PartRT &rt, const Values &v, uint32_t mask, const std::vector<ObjRT> &objs,
              uint32_t dt) {
  const PSrc &S = s.psrcs[si];
  SrcRT &R = rt.src[si];
  const int cw = s.cw(), ch = s.ch();
  const int32_t drift = (int32_t) eval_param(S.drift, v), wamp = (int32_t) eval_param(S.wobble, v);
  R.wamp = wamp;
  for (Part &p : R.p)
    if (p.alive) advance_part(s, si, rt, v, p, drift, wamp, dt);
  // relaunch: lying particles of this source take off again while the value is above the threshold,
  // each with a chance per step that grows with the excess: (value - threshold) / 4 per second
  int64_t val;
  if (S.relaunch_vi != NO_IDX && v.get_ref_q8(S.relaunch_vi, val) && val > S.relaunch_thr) {
    int64_t p16 = std::min<int64_t>(65535, (val - S.relaunch_thr) * dt * 64 / 1000);
    for (SurfRT &sf : rt.surf)
      for (Lying &l : sf.pool) {
        if (l.state != LY_LYING || l.src != si || (int64_t) (R.rng.next() & 0xFFFF) >= p16) continue;
        Part *slot = nullptr;
        for (Part &p : R.p)
          if (!p.alive) { slot = &p; break; }
        if (!slot) break;
        Part q;
        q.alive = true;
        q.plane = l.plane;
        q.col = l.col;
        q.x = l.x * 256;
        q.y = l.y * 256;
        q.vy = (int32_t) (draw(S.has_rvel ? S.rvel : S.velocity, R.rng, v) * S.planes[l.plane].speed >> 8);
        q.life = ms_of(draw(S.life, R.rng, v));
        q.grace = 500;
        q.tgt = pick_target(s, S.planes[l.plane], R.rng, q.x);
        occ_set(sf, s.cw(), l.x, l.y, false);
        q.wph = (uint8_t) (R.rng.next() & 255);
        q.wper = (uint16_t) R.rng.range(1500, 2500);
        *slot = q;
        l.state = LY_FREE;
        R.relaunched++;
      }
  }
  // spawn
  bool on = cond_ok(s.conds, S.cond, mask);
  int64_t rt_q8 = eval_param(S.rate, v);
  if (!on || rt_q8 <= 0) { R.acc = 0; }
  else {
    const int64_t acc0 = R.acc;
    R.acc += rt_q8 * dt;
    const int64_t ONE_P = 256000;  // one particle = rate 1/s (q8) x 1000 ms
    // a long step (warmup): the j-th particle was born (j + 1) * ONE_P - acc0 into the step, so it has flown
    // the rest of it already; a normal step spawns at its end
    auto born = [&](Part *q, int64_t j) {
      if (!q || dt <= LONG_STEP_MS) return;
      int64_t t = ((j + 1) * ONE_P - acc0) / rt_q8;
      if (t < (int64_t) dt) advance_part(s, si, rt, v, *q, drift, wamp, (uint32_t) (dt - t));
    };
    int64_t j = 0;
    // at most one pool's worth of spawns per step (a particle that lands or dies inside its lead frees its slot
    // again): the work of a step is bounded by the pool, not by rate * dt
    bool full = false;
    if (S.area == AREA_ATTACH) {
      const ObjRT &po = objs[S.follow];
      int cnt = 0;
      for (const ObjInst &in : po.inst) cnt += in.alive && in.mvis;
      if (!cnt) R.acc = 0;
      while (R.acc >= ONE_P && cnt && !full) {
        R.acc -= ONE_P;
        int k = (int) R.rng.range(0, cnt - 1);
        for (const ObjInst &in : po.inst) {
          if (!(in.alive && in.mvis) || k--) continue;
          int64_t pw = (int64_t) s.sprites[in.spr].w * 256;
          Part *q = spawn(s, S, R, v, in.x + (in.mirror ? pw - S.dx - 256 : S.dx), in.y + S.dy, true);
          if (q) born(q, j++); else full = true;
          if (j >= (int64_t) R.p.size()) full = true;
          break;
        }
      }
    } else {
      while (R.acc >= ONE_P && !full) {
        R.acc -= ONE_P;
        Part *q = spawn(s, S, R, v, 0, 0, false);
        if (q) born(q, j++); else full = true;
        if (j >= (int64_t) R.p.size()) full = true;
      }
    }
    if (full) R.acc %= ONE_P;  // the skipped spawns are lost, as when each found the pool full in turn
    if (R.acc >= ONE_P) R.acc = ONE_P - 1;  // pool full: no burst later
  }
  R.peak = std::max<uint32_t>(R.peak, parts_alive(R));
}

}  // namespace

unsigned parts_alive(const SrcRT &r) {
  unsigned n = 0;
  for (const Part &p : r.p) n += p.alive;
  return n;
}

unsigned parts_lying(const PartRT &rt, size_t src) {
  unsigned n = 0;
  for (const SurfRT &sf : rt.surf)
    for (const Lying &l : sf.pool) n += l.state != LY_FREE && l.src == src;
  return n;
}

void parts_alloc(const Scene &s, PartRT &rt) {
  rt.src.assign(s.psrcs.size(), SrcRT());
  for (size_t i = 0; i < s.psrcs.size(); i++) {
    rt.src[i].p.assign(s.psrcs[i].max_alive, Part());
    rt.src[i].hist.assign(s.cw(), 0);
    rt.src[i].pspawn.assign(s.psrcs[i].planes.size(), 0);
  }
  rt.surf.assign(s.surfs.size(), SurfRT());
  for (size_t i = 0; i < s.surfs.size(); i++) {
    rt.surf[i].pool.assign(s.surfs[i].max_lying + LYING_SLACK, Lying());
    rt.surf[i].occ.assign(((size_t) s.cw() * s.ch() + 7) / 8, 0);
  }
}

size_t parts_bytes(const Scene &s) {
  size_t b = s.psrcs.size() * sizeof(SrcRT) + s.surfs.size() * sizeof(SurfRT);
  for (const PSrc &ps : s.psrcs)
    b += ps.max_alive * sizeof(Part) + (size_t) s.cw() * sizeof(uint32_t) + ps.planes.size() * sizeof(uint32_t);
  for (const Surface &sf : s.surfs)
    b += (size_t) (sf.max_lying + LYING_SLACK) * sizeof(Lying) + ((size_t) s.cw() * s.ch() + 7) / 8;
  return b;
}

void parts_init(const Scene &s, uint32_t seed, PartRT &rt) {
  for (size_t i = 0; i < s.psrcs.size(); i++) {
    SrcRT &r = rt.src[i];
    r.rng = stream(seed, (uint32_t) i, 0x50415254u);
    for (Part &p : r.p) p = Part();
    r.acc = 0;
    r.cols = Deck();
    r.spawned = r.landed = r.absorbed = r.died = r.relaunched = r.peak = 0;
    std::fill(r.hist.begin(), r.hist.end(), 0);
    std::fill(r.pspawn.begin(), r.pspawn.end(), 0);
  }
  for (SurfRT &sf : rt.surf) {
    for (Lying &l : sf.pool) l = Lying();
    std::fill(sf.occ.begin(), sf.occ.end(), 0);
    sf.seq = SEQ0;
    sf.peak = 0;
  }
}

void parts_step(const Scene &s, const Values &v, uint32_t mask, const std::vector<ObjRT> &objs, PartRT &rt,
                uint32_t dt) {
  for (size_t i = 0; i < s.psrcs.size(); i++) step_src(s, i, rt, v, mask, objs, dt);
  // every lying particle melts on its own when its lie time is up; a melted one frees its cell
  for (SurfRT &sf : rt.surf)
    for (Lying &l : sf.pool) {
      if (l.state == LY_LYING) {
        l.timer -= (int32_t) std::min<uint32_t>(dt, 1u << 30);
        if (l.timer <= 0) l.state = LY_MELT;
      } else if (l.state == LY_MELT) {
        uint32_t r = rate(dt, s.psrcs[l.src].melt_ms);
        if (l.vis > r) l.vis -= r;
        else { occ_set(sf, s.cw(), l.x, l.y, false); l = Lying(); }
      }
    }
}

namespace {

// A square of side `size` (q8 px) at (x, y) q8: every canvas pixel takes its covered area as weight.
void draw_box(uint16_t *canvas, int cw, int ch, int64_t x, int64_t y, int64_t size, const uint8_t *col, uint64_t pa,
              uint64_t alpha, uint8_t blend) {
  if (size <= 0 || !pa || !alpha) return;
  int64_t x1 = x + size, y1 = y + size;
  for (int64_t Y = y >> 8; Y <= (y1 - 1) >> 8; Y++) {
    if (Y < 0 || Y >= ch) continue;
    int64_t oy = std::min(y1, (Y + 1) * 256) - std::max(y, Y * 256);
    for (int64_t X = x >> 8; X <= (x1 - 1) >> 8; X++) {
      if (X < 0 || X >= cw) continue;
      int64_t ox = std::min(x1, (X + 1) * 256) - std::max(x, X * 256);
      uint64_t A = (uint64_t) (ox * oy) * pa * alpha / ONE;
      if (!A) continue;
      uint64_t S[3] = {A * col[0], A * col[1], A * col[2]};
      obj_blend_px(canvas + ((size_t) Y * cw + X) * 3, A, S, blend);
    }
  }
}

uint64_t part_alpha(const uint8_t *col, const Plane &P) { return std::min<uint64_t>(255, (uint64_t) col[3] * P.bright >> 8); }

}  // namespace

void parts_draw_layer(const Scene &s, const PartRT &rt, int layer, uint32_t lvis, uint16_t *canvas) {
  const int cw = s.cw(), ch = s.ch();
  for (const SurfRT &sf : rt.surf)
    for (const Lying &l : sf.pool) {
      if (l.state == LY_FREE) continue;
      const PSrc &S = s.psrcs[l.src];
      const Plane &P = S.planes[l.plane];
      if (P.layer != layer) continue;
      uint64_t alpha = (uint64_t) l.vis * lvis / ONE;
      draw_box(canvas, cw, ch, (int64_t) l.x * 256, (int64_t) l.y * 256, P.size, S.col + 4 * l.col, part_alpha(S.col + 4 * l.col, P),
               alpha, S.blend);
    }
  for (size_t i = 0; i < s.psrcs.size(); i++) {
    const PSrc &S = s.psrcs[i];
    for (const Part &p : rt.src[i].p) {
      if (!p.alive) continue;
      const Plane &P = S.planes[p.plane];
      if (P.layer != layer) continue;
      // fade out over the last quarter of a limited life
      uint64_t alpha = lvis;
      if (p.life > 0) {
        int64_t left = (int64_t) p.life - p.age_ms, q = p.life / 4;
        if (q > 0 && left < q) alpha = alpha * (uint64_t) std::max<int64_t>(left, 0) / (uint64_t) q;
      }
      if (p.fin > 0 && (int64_t) p.age_ms < p.fin) alpha = alpha * p.age_ms / (uint64_t) p.fin;  // fade-in
      int64_t x = (int64_t) p.x + wobble(p, rt.src[i].wamp), y = p.y;
      if (S.motion == MOTION_SNAP) { x = (int64_t) cell(x) * 256; y = (int64_t) cell(y) * 256; }
      const uint8_t *col = S.col + 4 * p.col;
      draw_box(canvas, cw, ch, x, y, P.size, col, part_alpha(col, P), alpha, S.blend);
    }
  }
}

}  // namespace lp
