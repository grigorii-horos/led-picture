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
  if (p.kind == 2) return p.lo + (int64_t) r.range(0, (uint32_t) ((int64_t) p.hi - p.lo));
  return eval_param(p, v);
}

int32_t ms_of(int64_t q8) { return q8 <= 0 ? 0 : (int32_t) std::min<int64_t>(q8 >> 8, 1 << 30); }

int cell(int64_t q8) { return (int) ((q8 + 128) >> 8); }
// the cell for landing: a position inside the canvas never rounds up to the cell past its last row / column
// The steps i of 1..n at which c0 + (c1 - c0) * i / n (C division) lies in 0..m-1: [lo, hi], empty when lo > hi.
// The value is monotone in i, so both ends are found by bisection: a walk over a long step costs only the cells
// inside the sheet, however far the particle went (64 bits: cells stay within +-2^23, n too).
void cell_steps(int64_t c0, int64_t c1, int64_t n, int64_t m, int64_t &lo, int64_t &hi) {
  auto at = [&](int64_t i) { return c0 + (c1 - c0) * i / n; };
  auto first = [&](auto pred) {  // pred false .. true over 1..n: the first true (n + 1: none)
    int64_t a = 1, b = n + 1;
    while (a < b) {
      int64_t c = a + (b - a) / 2;
      if (pred(at(c))) b = c;
      else a = c + 1;
    }
    return a;
  };
  if (c1 >= c0) {
    lo = first([](int64_t v) { return v >= 0; });
    hi = first([&](int64_t v) { return v > m - 1; }) - 1;
  } else {
    lo = first([&](int64_t v) { return v <= m - 1; });
    hi = first([](int64_t v) { return v < 0; }) - 1;
  }
}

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

// The turned frame of a source on a plane: C cells across the motion, L along it, in the sheet of the plane's layer;
// t: axis 1 (across = the sheet's y, along = its x).
struct Turn { bool t; int C, L; };
Turn turn(const Scene &s, const PSrc &S, const Plane &P) {
  const Layer &l = s.layers[P.layer];
  return S.axis ? Turn{true, l.sh, l.sw} : Turn{false, l.sw, l.sh};
}
template <class T> void to_sheet(bool t, T a, T l, T &x, T &y) {
  if (t) { x = l; y = a; } else { x = a; y = l; }
}
bool surf_at(const Surface &d, bool t, int a, int l) { return t ? d.at(l, a) : d.at(a, l); }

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

// lands in sheet cell (cx, cy)
void land(const PSrc &S, size_t si, SrcRT &R, SurfRT &sf, const Surface &def, Part &p, int cx, int cy,
          const Values &v) {
  Lying *l = take_slot(sf, def.w);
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
  occ_set(sf, def.w, cx, cy, true);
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

// scatter: a random mask cell of the particle's line along the motion at `a` across (a column for axis 0, a row for
// axis 1); that cell is the first along the motion the particle may land at
int16_t pick_target(const Scene &s, const PSrc &S, const Plane &P, Rng &rng, int32_t a) {
  if (!P.scatter || P.surface == NO_IDX) return 0;
  const Surface &def = s.surfs[P.surface];
  const Turn T = turn(s, S, P);
  const int col = std::max(0, std::min<int>(T.C - 1, a >> 8));
  int n = 0;
  for (int l = 0; l < T.L; l++) n += surf_at(def, T.t, col, l);
  if (!n) return 0;
  int k = (int) rng.range(0, (uint32_t) n - 1);
  for (int l = 0; l < T.L; l++)
    if (surf_at(def, T.t, col, l) && !k--) return (int16_t) l;
  return 0;
}

// q8 x in [0, w px): the column from the source's deck (each column once before a repeat), a random spot in it
uint32_t deck_x(SrcRT &R, uint32_t w) {
  uint32_t col = R.cols.pick(R.rng, w);
  return col * 256 + R.rng.range(0, 255);
}

// a new particle takes a free slot; null when the pool is full. At a parent, (px, py) is the canvas position (q8).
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
  const Turn T = turn(s, S, P);
  int32_t lox, loy;  // the plane layer's offset: canvas = sheet + offset
  layer_offset(s.layers[P.layer], v, lox, loy);
  if (at_parent) {
    int64_t x = px - lox, y = py - loy;
    q.x = (int32_t) (T.t ? y : x);
    q.y = (int32_t) (T.t ? x : y);
  } else if (S.area == AREA_RECT) {  // a rectangle of the sheet
    const uint32_t ra = T.t ? S.ry : S.rx, rl = T.t ? S.rx : S.ry, wa = T.t ? S.rh : S.rw, wl = T.t ? S.rw : S.rh;
    q.x = (int32_t) (ra * 256 + deck_x(R, wa));
    q.y = (int32_t) (rl * 256 + R.rng.range(0, wl * 256u - 1));
  } else {  // the window of the sheet under the canvas, at its edge where the motion starts
    const int64_t a0 = -(int64_t) (T.t ? loy : lox), l0 = -(int64_t) (T.t ? lox : loy);
    const int ca = T.t ? s.ch() : s.cw(), cl = T.t ? s.cw() : s.ch();
    q.x = (int32_t) (a0 + deck_x(R, (uint32_t) ca));
    q.y = (int32_t) (l0 + R.rng.range(0, 255) + (vel >= 0 ? 0 : (cl - 1) * 256));
  }
  q.tgt = pick_target(s, S, P, R.rng, q.x);
  q.fin = ms_of(draw(S.fade_in, R.rng, v));  // last draw: a scene without fade-in keeps its stream
  int32_t sx, sy;
  to_sheet(T.t, q.x, q.y, sx, sy);
  int col = std::max(0, std::min<int>(s.cw() - 1, (int32_t) (((int64_t) sx + lox) >> 8)));  // the canvas column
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
  const Plane &P = S.planes[p.plane];
  const Turn T = turn(s, S, P);  // X across, Y along the motion
  int X0 = in_cell((int64_t) p.x + wobble(p, wamp), T.C), Y0 = in_cell(p.y, T.L);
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
  // kept within +-2^30 (q8; far outside any sheet, where it is dropped): a huge velocity must not wrap it back in
  const int64_t LIM = (int64_t) 1 << 30;
  p.y = (int32_t) std::max(-LIM, std::min(LIM, (int64_t) p.y + ty / 1000));
  p.x = (int32_t) std::max(-LIM, std::min(LIM, (int64_t) p.x + tx / 1000));
  int X1 = in_cell((int64_t) p.x + wobble(p, wamp), T.C), Y1 = in_cell(p.y, T.L);
  if (P.surface != NO_IDX && p.vy > 0 && p.grace <= 0) {
    const Surface &def = s.surfs[P.surface];
    SurfRT &sf = rt.surf[P.surface];
    const int64_t n = std::max(std::abs((int64_t) X1 - X0), std::abs((int64_t) Y1 - Y0));
    bool landed = false;
    int64_t i0 = 1, i1 = n;
    if (n) {  // only the steps whose cell is inside the walked grid (C x L) can land
      int64_t a, b;
      cell_steps(X0, X1, n, T.C, a, b);
      i0 = std::max(i0, a), i1 = std::min(i1, b);
      cell_steps(Y0, Y1, n, T.L, a, b);
      i0 = std::max(i0, a), i1 = std::min(i1, b);
    }
    for (int64_t i = i0; i <= i1 && !landed; i++) {
      int cx = (int) (X0 + ((int64_t) X1 - X0) * i / n), cy = (int) (Y0 + ((int64_t) Y1 - Y0) * i / n);
      if (!surf_at(def, T.t, cx, cy) || (P.scatter && cy < p.tgt)) continue;
      int sx, sy;
      to_sheet(T.t, cx, cy, sx, sy);
      if (occupied(sf, def.w, sx, sy)) { p.alive = false; R.absorbed++; }   // merges into the pile
      else land(S, si, R, sf, def, p, sx, sy, v);
      landed = true;
    }
    if (landed) return;
  }
  // more than KILL cells outside its sheet: dropped
  if (X1 < -KILL || X1 > T.C + KILL || Y1 < -KILL || Y1 > T.L + KILL) kill(R, p);
}

void step_src(const Scene &s, size_t si, PartRT &rt, const Values &v, uint32_t mask, const std::vector<ObjRT> &objs,
              uint32_t dt) {
  const PSrc &S = s.psrcs[si];
  SrcRT &R = rt.src[si];
  const int32_t drift = (int32_t) eval_param(S.drift, v), wamp = (int32_t) eval_param(S.wobble, v);
  R.wamp = wamp;
  for (Part &p : R.p)
    if (p.alive) advance_part(s, si, rt, v, p, drift, wamp, dt);
  // relaunch: lying particles of this source take off again while the value is above the threshold,
  // each with a chance per step that grows with the excess: (value - threshold) / 4 per second
  int64_t val;
  if (S.relaunch_vi != NO_IDX && v.get_ref_q8(S.relaunch_vi, val) && val > S.relaunch_thr) {
    int64_t p16 = std::min<int64_t>(65535, (val - S.relaunch_thr) * dt * 64 / 1000);
    for (size_t k = 0; k < rt.surf.size(); k++)
      for (Lying &l : rt.surf[k].pool) {
        SurfRT &sf = rt.surf[k];
        if (l.state != LY_LYING || l.src != si || (int64_t) (R.rng.next() & 0xFFFF) >= p16) continue;
        Part *slot = nullptr;
        for (Part &p : R.p)
          if (!p.alive) { slot = &p; break; }
        if (!slot) break;
        Part q;
        q.alive = true;
        q.plane = l.plane;
        q.col = l.col;
        const bool tt = S.axis != 0;  // back into the turned frame
        q.x = (tt ? l.y : l.x) * 256;
        q.y = (tt ? l.x : l.y) * 256;
        q.vy = (int32_t) (draw(S.has_rvel ? S.rvel : S.velocity, R.rng, v) * S.planes[l.plane].speed >> 8);
        q.life = ms_of(draw(S.life, R.rng, v));
        q.grace = 500;
        q.tgt = pick_target(s, S, S.planes[l.plane], R.rng, q.x);
        occ_set(sf, s.surfs[k].w, l.x, l.y, false);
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
        int32_t pox, poy;  // the parent's drawn position: its sheet position through its layer's offset
        layer_offset(s.layers[s.objs[S.follow].layer], v, pox, poy);
        for (const ObjInst &in : po.inst) {
          if (!(in.alive && in.mvis) || k--) continue;
          int64_t pw = (int64_t) s.sprites[in.spr].w * 256, ph = (int64_t) s.sprites[in.spr].h * 256;
          Part *q = spawn(s, S, R, v, in.x + (in.mirror ? pw - S.dx - 256 : S.dx) + pox,
                          in.y + (in.mirror_y ? ph - S.dy - 256 : S.dy) + poy, true);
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
    rt.surf[i].occ.assign(((size_t) s.surfs[i].w * s.surfs[i].h + 7) / 8, 0);
  }
}

size_t parts_bytes(const Scene &s) {
  size_t b = s.psrcs.size() * sizeof(SrcRT) + s.surfs.size() * sizeof(SurfRT);
  for (const PSrc &ps : s.psrcs)
    b += ps.max_alive * sizeof(Part) + (size_t) s.cw() * sizeof(uint32_t) + ps.planes.size() * sizeof(uint32_t);
  for (const Surface &sf : s.surfs)
    b += (size_t) (sf.max_lying + LYING_SLACK) * sizeof(Lying) + ((size_t) sf.w * sf.h + 7) / 8;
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
  for (size_t k = 0; k < rt.surf.size(); k++)
    for (Lying &l : rt.surf[k].pool) {
      if (l.state == LY_LYING) {
        l.timer -= (int32_t) std::min<uint32_t>(dt, 1u << 30);
        if (l.timer <= 0) l.state = LY_MELT;
      } else if (l.state == LY_MELT) {
        uint32_t r = rate(dt, s.psrcs[l.src].melt_ms);
        if (l.vis > r) l.vis -= r;
        else { occ_set(rt.surf[k], s.surfs[k].w, l.x, l.y, false); l = Lying(); }
      }
    }
}

namespace {

// A square of side `size` (q8 px) at (x, y) q8: every canvas pixel takes its covered area as weight.
void draw_box(uint16_t *canvas, int cw, int ch, int64_t x, int64_t y, int64_t size, const uint8_t *col, uint64_t pa,
              uint64_t alpha, uint8_t blend, const SheetClip &clip) {
  if (size <= 0 || !pa || !alpha) return;
  int64_t x1 = x + size, y1 = y + size;
  // only the canvas pixels under the box: a huge particle costs the canvas, not its size
  const int64_t X0 = std::max<int64_t>(x >> 8, 0), X1 = std::min<int64_t>((x1 - 1) >> 8, cw - 1);
  for (int64_t Y = std::max<int64_t>(y >> 8, 0); Y <= std::min<int64_t>((y1 - 1) >> 8, ch - 1); Y++) {
    int64_t oy = std::min(y1, (Y + 1) * 256) - std::max(y, Y * 256);
    for (int64_t X = X0; X <= X1; X++) {
      int64_t ox = std::min(x1, (X + 1) * 256) - std::max(x, X * 256);
      uint64_t A = (uint64_t) (ox * oy) * pa * alpha / ONE;
      if (!A) continue;
      uint64_t S[3] = {A * col[0], A * col[1], A * col[2]};
      uint32_t cv = clip.cover(X, Y);
      if (cv) obj_blend_px_clip(canvas + ((size_t) Y * cw + X) * 3, A, S, blend, cv);
    }
  }
}

uint64_t part_alpha(const uint8_t *col, const Plane &P) { return std::min<uint64_t>(255, (uint64_t) col[3] * P.bright >> 8); }

}  // namespace

void part_xy(const PSrc &S, const Part &p, int32_t &x, int32_t &y) { to_sheet(S.axis != 0, p.x, p.y, x, y); }

void parts_draw_layer(const Scene &s, const PartRT &rt, const Values &v, int layer, uint32_t lvis, uint16_t *canvas) {
  const int cw = s.cw(), ch = s.ch();
  int32_t lox, loy;  // canvas = sheet + the layer's offset
  layer_offset(s.layers[layer], v, lox, loy);
  const SheetClip clip = sheet_clip(s, s.layers[layer], lox, loy);  // drawn only where the sheet is
  for (const SurfRT &sf : rt.surf)
    for (const Lying &l : sf.pool) {
      if (l.state == LY_FREE) continue;
      const PSrc &S = s.psrcs[l.src];
      const Plane &P = S.planes[l.plane];
      if (P.layer != layer) continue;
      uint64_t alpha = (uint64_t) l.vis * lvis / ONE;
      draw_box(canvas, cw, ch, (int64_t) l.x * 256 + lox, (int64_t) l.y * 256 + loy, P.size, S.col + 4 * l.col,
               part_alpha(S.col + 4 * l.col, P), alpha, S.blend, clip);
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
      int64_t x, y;  // the wobble is across the motion
      to_sheet<int64_t>(S.axis != 0, (int64_t) p.x + wobble(p, rt.src[i].wamp), p.y, x, y);
      x += lox;
      y += loy;
      if (S.motion == MOTION_SNAP) { x = (int64_t) cell(x) * 256; y = (int64_t) cell(y) * 256; }
      const uint8_t *col = S.col + 4 * p.col;
      draw_box(canvas, cw, ch, x, y, P.size, col, part_alpha(col, P), alpha, S.blend, clip);
    }
  }
}

}  // namespace lp
