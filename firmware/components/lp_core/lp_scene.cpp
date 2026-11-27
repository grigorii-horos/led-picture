#include "lp_scene.h"

#include <algorithm>

#include "lp_mix.h"

namespace lp {

namespace {

const uint32_t ONE = 65536;

// fade progress of one step: a full fade takes `fade_ms` (0 = at once)
uint32_t rate(uint32_t dt, uint32_t fade_ms) {
  if (!fade_ms) return ONE;
  uint64_t r = ((uint64_t) dt * ONE + fade_ms - 1) / fade_ms;
  return r > ONE ? ONE : (uint32_t) r;
}

bool approach(uint32_t &v, uint32_t target, uint32_t r) {
  uint32_t old = v;
  if (v < target) v = std::min(target, v + r);
  else if (v > target) v = v > target + r ? v - r : target;
  return v != old;
}

}  // namespace

bool Player::load(const uint8_t *data, size_t len, std::string &err) {
  Scene s;
  if (!parse_scene(data, len, s, err)) return false;
  load_scene(std::move(s));
  return true;
}

// z order: a tint goes below the layers of equal z (it acts on strictly lower ones), a glow right after its own
// layer; then by layer index, then file order. Every vector is reserved to its exact size (needed() counts them).
void Player::plan_stack(const Scene &sc, Stack &st) {
  size_t nglow = 0;
  for (const Mod &m : sc.mods) nglow += m.kind == MOD_GLOW;
  st.items.reserve(sc.layers.size() + sc.tints.size() + nglow);
  for (size_t i = 0; i < sc.layers.size(); i++) st.items.push_back({0, (uint16_t) i});
  for (size_t i = 0; i < sc.tints.size(); i++) st.items.push_back({1, (uint16_t) i});
  st.lmods.assign(sc.layers.size(), std::vector<uint16_t>());
  {
    std::vector<uint16_t> cnt(sc.layers.size(), 0);
    for (const Mod &m : sc.mods)
      if (m.kind != MOD_GLOW) cnt[m.layer]++;
    for (size_t l = 0; l < sc.layers.size(); l++) st.lmods[l].reserve(cnt[l]);
  }
  for (size_t i = 0; i < sc.mods.size(); i++) {
    if (sc.mods[i].kind == MOD_GLOW) st.items.push_back({2, (uint16_t) i});
    else st.lmods[sc.mods[i].layer].push_back((uint16_t) i);
  }
  auto key = [&](const Item &it, int &z, int &rank) {
    if (it.kind == 1) { z = sc.tints[it.idx].z; rank = 0; }
    else if (it.kind == 0) { z = sc.layers[it.idx].z; rank = 1 + 2 * it.idx; }
    else { int l = sc.mods[it.idx].layer; z = sc.layers[l].z; rank = 2 + 2 * l; }
  };
  std::stable_sort(st.items.begin(), st.items.end(), [&](const Item &a, const Item &b) {
    int za, ra, zb, rb;
    key(a, za, ra);
    key(b, zb, rb);
    return za != zb ? za < zb : ra < rb;
  });
  st.lobj.assign(sc.layers.size(), 0);
  for (const Obj &o : sc.objs) st.lobj[o.layer] = 1;
  for (const Line &l : sc.lines) st.lobj[l.layer] = 1;
  for (const PSrc &ps : sc.psrcs)
    for (const Plane &pl : ps.planes) st.lobj[pl.layer] = 1;
  for (const Clip &c : sc.clips) st.lobj[c.layer] = 1;
  auto dynamic = [&](const Item &it) {
    return it.kind == 2 || (it.kind == 0 && (!st.lmods[it.idx].empty() || st.lobj[it.idx]));
  };
  size_t nseg = 0, nrun = 0;
  for (size_t i = 0; i < st.items.size(); nseg++) {
    if (dynamic(st.items[i])) { i++; continue; }
    while (i < st.items.size() && !dynamic(st.items[i])) i++;
    nrun++;
  }
  st.plan.reserve(nseg);
  st.runs.reserve(nrun);
  for (size_t i = 0; i < st.items.size();) {
    if (dynamic(st.items[i])) {
      st.plan.push_back({st.items[i].kind == 2 ? (uint8_t) 2 : (uint8_t) 1, st.items[i].idx});
      i++;
      continue;
    }
    size_t j = i;
    while (j < st.items.size() && !dynamic(st.items[j])) j++;
    st.runs.push_back({i, j});
    st.plan.push_back({0, (uint16_t) (st.runs.size() - 1)});
    i = j;
  }
}

Player::Needed Player::needed(const Scene &sc) {
  Needed n;
  auto add = [&](size_t b) {
    n.total += b;
    n.block = std::max(n.block, b);
  };
  Stack st;
  plan_stack(sc, st);
  size_t nf = 0;
  for_each_param(sc, [&](const Param &p) { nf += p.slot >= 0; });
  add(Values::bytes(sc.vals, sc.vars.size(), nf));
  add(sc.layers.size() * sizeof(LayerRT));
  add(sc.tints.size() * sizeof(uint32_t));
  add(st.items.capacity() * sizeof(Item));
  add(st.lmods.capacity() * sizeof(std::vector<uint16_t>));
  for (const auto &v : st.lmods) add(v.capacity() * sizeof(uint16_t));
  add(st.lobj.capacity());
  add(st.plan.capacity() * sizeof(Seg));
  add(st.runs.size() * sizeof(Run));
  const size_t npx = (size_t) sc.cw() * sc.ch();
  for (size_t r = 0; r < st.runs.size(); r++) {
    add(npx * sizeof(uint32_t));      // K
    add(npx * 3 * sizeof(uint16_t));  // B
  }
  add((size_t) sc.cw() * sizeof(uint64_t));      // rowA_
  add((size_t) sc.cw() * 3 * sizeof(uint64_t));  // rowS_
  add((size_t) sc.cw() * 4 * sizeof(uint64_t));  // rowT_
  add(mods_bytes(sc));
  add(objs_bytes(sc));
  add(events_bytes(sc));
  add(clips_bytes(sc) - sc.max_clip_bytes);
  add(sc.max_clip_bytes);                        // the one clip buffer: a block of its own
  for (int k = 0; k < 3; k++) add((size_t) sc.w * sc.h * 3 * sizeof(int32_t));  // crosstalk scratch
  add(parts_bytes(sc));
  add(npx * 3 * sizeof(uint16_t));               // canvas_
  add((size_t) sc.w * sc.h * 3 * sizeof(uint16_t));  // the frame the first render sizes
  return n;
}

void Player::load_scene(Scene &&s) {
  scene_ = std::move(s);
  seed_ = scene_.seed;
  time_ms_ = 0;
  vals_.init(scene_.vals);
  vals_.init_vars(scene_.vars);
  {
    int nf = 0;
    for_each_param(scene_, [&](const Param &p) { nf += p.slot >= 0; });
    std::vector<const Param *> fp(nf, nullptr);
    for_each_param(scene_, [&](const Param &p) { if (p.slot >= 0) fp[p.slot] = &p; });
    vals_.init_fades(fp);
  }
  mask_ = 0;
  lit_vars_ = 0;
  for (const Lit &l : scene_.lits)
    if (l.vi >= 0x80) lit_vars_ |= 1u << (l.vi - 0x80);
  vals_dirty_ = true;
  inited_ = false;
  rt_.assign(scene_.layers.size(), LayerRT());
  tvis_.assign(scene_.tints.size(), 0);
  Stack st;
  plan_stack(scene_, st);
  items_ = std::move(st.items);
  lmods_ = std::move(st.lmods);
  lobj_ = std::move(st.lobj);
  plan_ = std::move(st.plan);
  // what the cached runs read: the offset param of every layer that is not drawn dynamically
  cdep_vars_ = 0;
  cdep_fades_ = 0;
  cdep_vals_ = false;
  for (size_t i = 0; i < scene_.layers.size(); i++) {
    if (!lmods_[i].empty() || lobj_[i]) continue;
    const Param &p = scene_.layers[i].dy;
    if (p.kind == 3) cdep_vars_ |= 1u << p.vi;
    else if (p.kind == 1 && p.slot >= 0) cdep_fades_ |= 1ull << p.slot;
    else if (p.kind == 1) cdep_vals_ = true;
  }
  has_dyn_ = false;
  for (const Seg &sg : plan_) has_dyn_ |= sg.kind != 0;
  const size_t npx = (size_t) scene_.cw() * scene_.ch();
  runs_.clear();
  runs_.reserve(st.runs.size());
  for (const auto &fl : st.runs) {
    Run r;
    r.first = fl.first;
    r.last = fl.second;
    r.K.assign(npx, ONE);
    r.B.assign(npx * 3, 0);
    runs_.push_back(std::move(r));
  }
  rowA_.assign(scene_.cw(), 0);
  rowS_.assign((size_t) scene_.cw() * 3, 0);
  rowT_.assign((size_t) scene_.cw() * 4, 0);
  mods_alloc(scene_, mrt_);
  objs_alloc(scene_, objs_);
  events_alloc(scene_, evs_);
  clips_alloc(scene_, clips_);
  xt_.alloc((size_t) scene_.w * scene_.h * 3);
  parts_alloc(scene_, parts_);
  mods_ready_ = false;
  canvas_.assign((size_t) scene_.cw() * scene_.ch() * 3, 0);
  dirty_ = true;
  rebuilds_ = 0;
}

void Player::set_value(const char *k, const char *v) {
  if (vals_.set(k, v)) vals_dirty_ = true;
}

void Player::clear_value(const char *k) {
  if (vals_.clear(k)) vals_dirty_ = true;
}

int Player::active_state(const Layer &l) const {
  for (size_t i = 0; i < l.states.size(); i++)
    if (cond_ok(scene_.conds, l.states[i].cond, mask_)) return (int) i;
  return -1;
}

// Values changed: recompute the literal mask. The first call after load snaps every fade to its target
// (the scene starts in the state its values give, no fade-in at boot).
void Player::ensure() {
  if (vals_dirty_) {
    mask_ = lit_mask(vals_, scene_.lits);
    vals_dirty_ = false;
    if (cdep_vals_) dirty_ = true;  // a cached layer's offset reads a value directly
  }
  if (!inited_) {
    for (size_t i = 0; i < scene_.layers.size(); i++) {
      const Layer &l = scene_.layers[i];
      LayerRT &r = rt_[i];
      r.vis = cond_ok(scene_.conds, l.cond, mask_) ? ONE : 0;
      int a = active_state(l);
      for (auto &x : r.w) x = 0;
      if (a >= 0) r.w[a] = ONE;
    }
    for (size_t i = 0; i < scene_.tints.size(); i++)
      tvis_[i] = cond_ok(scene_.conds, scene_.tints[i].cond, mask_) ? ONE : 0;
    inited_ = true;
    dirty_ = true;
  }
  if (!mods_ready_) {
    mods_init(scene_, seed_, vals_, mrt_);
    objs_init(scene_, seed_, vals_, mask_, objs_);
    parts_init(scene_, seed_, parts_);
    events_init(scene_, seed_, evs_);
    clips_init(scene_, seed_, clips_);
    mods_ready_ = true;
    // start already lived-in: step the whole scene warmup_ms in warmup_step_ms steps (the clock stays at 0)
    for (uint32_t left = scene_.warmup_ms; left;) {
      uint32_t d = std::min<uint32_t>(left, scene_.warmup_step_ms);
      step(d);
      if (tick_) tick_();
      left -= d;
    }
    time_ms_ = 0;
  }
}

// Crossfade: the active state rises at its own fade rate, the others shrink to what is left of 1 (in
// proportion), so a change mid-fade continues from the current mix. With no active state everything
// fades out at the rate of the state that is most visible.
void Player::step(uint32_t dt_ms) {
  ensure();
  time_ms_ += dt_ms;
  // the static runs are rebuilt only when a variable or a fade that a cached layer's offset reads has moved
  vals_.clear_vars_moved();
  events_step(scene_, vals_, mask_, evs_, dt_ms);
  vals_.advance(dt_ms);
  // conditions may read variables: what follows (and the next step's events) sees this step's values
  if (vals_.vars_moved() & lit_vars_) mask_ = lit_mask(vals_, scene_.lits);
  if ((vals_.vars_moved() & cdep_vars_) || (vals_.fades_moved() & cdep_fades_)) dirty_ = true;
  clips_step(scene_, mask_, clips_, dt_ms);
  mods_eval(scene_, vals_, mrt_);
  mods_step(scene_, mrt_, dt_ms);
  objs_step(scene_, vals_, mask_, objs_, dt_ms);
  parts_step(scene_, vals_, mask_, objs_, parts_, dt_ms);
  for (size_t i = 0; i < scene_.layers.size(); i++) {
    const Layer &l = scene_.layers[i];
    LayerRT &r = rt_[i];
    if (approach(r.vis, cond_ok(scene_.conds, l.cond, mask_) ? ONE : 0, rate(dt_ms, l.fade_ms))) dirty_ = true;
    int a = active_state(l);
    size_t ns = l.states.size();
    uint64_t others = 0;
    for (size_t k = 0; k < ns; k++)
      if ((int) k != a) others += r.w[k];
    uint32_t before[MAX_STATES];
    for (size_t k = 0; k < ns; k++) before[k] = r.w[k];
    if (a >= 0) {
      uint32_t rt = rate(dt_ms, l.states[a].fade_ms);
      r.w[a] = std::min(ONE, r.w[a] + rt);
      uint64_t cap = ONE - r.w[a];
      if (others > cap)
        for (size_t k = 0; k < ns; k++)
          if ((int) k != a) r.w[k] = (uint32_t) ((uint64_t) r.w[k] * cap / others);
    } else if (others) {
      size_t top = 0;
      for (size_t k = 1; k < ns; k++)
        if (r.w[k] > r.w[top]) top = k;
      uint64_t left = others > rate(dt_ms, l.states[top].fade_ms) ? others - rate(dt_ms, l.states[top].fade_ms) : 0;
      for (size_t k = 0; k < ns; k++) r.w[k] = (uint32_t) ((uint64_t) r.w[k] * left / others);
    }
    for (size_t k = 0; k < ns; k++)
      if (before[k] != r.w[k]) dirty_ = true;
  }
  for (size_t i = 0; i < scene_.tints.size(); i++) {
    const Tint &t = scene_.tints[i];
    if (approach(tvis_[i], cond_ok(scene_.conds, t.cond, mask_) ? ONE : 0, rate(dt_ms, t.fade_ms))) dirty_ = true;
  }
}

// One row of a layer: the weighted mix of its states' pixels (two taps per state when a fractional
// vertical offset is set) as premultiplied sums: A = sum w*a (scale 255*65536), S = sum w*a*colour.
void Player::mix_row(const Layer &l, const LayerRT &r, int y, int32_t dy, uint64_t *A, uint64_t *S) const {
  const int cw = scene_.cw(), ch = scene_.ch();
  std::fill(A, A + cw, 0);
  std::fill(S, S + (size_t) cw * 3, 0);
  int64_t pos = (int64_t) y * 256 - dy;
  int64_t r0 = pos >> 8;
  uint32_t f = (uint32_t) (pos & 255);
  const uint8_t *rows[2 * MAX_STATES];
  uint32_t wt[2 * MAX_STATES];
  int nt = 0;
  for (size_t k = 0; k < l.states.size(); k++) {
    uint32_t wk = (uint32_t) ((uint64_t) r.w[k] * r.vis / ONE);
    if (!wk) continue;
    for (int tap = 0; tap < 2; tap++) {
      int64_t row = r0 + tap;
      uint32_t tw = tap ? (uint32_t) ((uint64_t) wk * f / 256) : (uint32_t) ((uint64_t) wk * (256 - f) / 256);
      if (!tw || row < 0 || row >= ch) continue;
      rows[nt] = l.states[k].rgba.data() + (size_t) row * cw * 4;
      wt[nt++] = tw;
    }
  }
  for (int x = 0; x < cw; x++) {
    for (int t = 0; t < nt; t++) {
      const uint8_t *p = rows[t] + x * 4;
      uint64_t wa = (uint64_t) wt[t] * p[3];
      A[x] += wa;
      S[x * 3] += wa * p[0];
      S[x * 3 + 1] += wa * p[1];
      S[x * 3 + 2] += wa * p[2];
    }
  }
}

// Static runs: fold each run's layers and tints (bottom to top) into K and B per pixel. Over a zero
// canvas B is exactly the sequential alpha-over result.
void Player::rebuild_runs() {
  const int cw = scene_.cw(), ch = scene_.ch();
  const size_t n = (size_t) cw * ch;
  const uint64_t DEN = 255ull * ONE;
  for (Run &run : runs_) {
    std::fill(run.K.begin(), run.K.end(), ONE);
    std::fill(run.B.begin(), run.B.end(), 0);
    for (size_t k = run.first; k < run.last; k++) {
      const Item &it = items_[k];
      if (it.kind == 1) {
        const Tint &t = scene_.tints[it.idx];
        uint64_t A = (uint64_t) t.rgba[3] * tvis_[it.idx];
        if (!A) continue;
        for (size_t i = 0; i < n; i++) {
          uint16_t *d = &run.B[i * 3];
          for (int c = 0; c < 3; c++)
            d[c] = (uint16_t) (((uint64_t) t.rgba[c] * A * 256 + (uint64_t) d[c] * (DEN - A) + 127ull * ONE) / DEN);
          run.K[i] = (uint32_t) (((uint64_t) run.K[i] * (DEN - A) + DEN / 2) / DEN);
        }
        continue;
      }
      const Layer &l = scene_.layers[it.idx];
      const LayerRT &r = rt_[it.idx];
      if (!r.vis) continue;
      int32_t dy = eval_param(l.dy, vals_);
      for (int y = 0; y < ch; y++) {
        mix_row(l, r, y, dy, rowA_.data(), rowS_.data());
        for (int x = 0; x < cw; x++) {
          uint64_t A = rowA_[x];
          if (!A) continue;
          size_t i = (size_t) y * cw + x;
          uint16_t *d = &run.B[i * 3];
          for (int c = 0; c < 3; c++)
            d[c] = (uint16_t) ((rowS_[x * 3 + c] * 256 + (uint64_t) d[c] * (DEN - A) + 127ull * ONE) / DEN);
          run.K[i] = (uint32_t) (((uint64_t) run.K[i] * (DEN - A) + DEN / 2) / DEN);
        }
      }
    }
  }
  rebuilds_++;
  dirty_ = false;
}

// Whole stack, bottom to top: a run maps what is below (d*K + B), a modifier layer is mixed row by
// row, its modifiers applied, then laid over, a glow adds light from the stack so far.
void Player::compose() {
  std::fill(canvas_.begin(), canvas_.end(), 0);
  const int cw = scene_.cw(), ch = scene_.ch();
  const size_t n = (size_t) cw * ch;
  const uint64_t DEN = 255ull * ONE;
  for (const Seg &sg : plan_) {
    if (sg.kind == 0) {
      const Run &run = runs_[sg.idx];
      uint16_t *d = canvas_.data();
      for (size_t i = 0; i < n; i++, d += 3)
        for (int c = 0; c < 3; c++) {
          uint64_t v = (((uint64_t) d[c] * run.K[i] + 32768) >> 16) + run.B[i * 3 + c];
          d[c] = (uint16_t) std::min<uint64_t>(v, 65535);
        }
    } else if (sg.kind == 1) {
      const Layer &l = scene_.layers[sg.idx];
      const LayerRT &r = rt_[sg.idx];
      if (!r.vis) continue;
      int32_t dy = eval_param(l.dy, vals_);
      if (!l.states.empty() || !lmods_[sg.idx].empty()) for (int y = 0; y < ch; y++) {
        mix_row(l, r, y, dy, rowA_.data(), rowS_.data());
        for (uint16_t mi : lmods_[sg.idx])
          mod_apply_row(scene_.mods[mi], mrt_[mi], cw, y, r.vis, rowA_.data(), rowS_.data(), rowT_.data());
        uint16_t *d = canvas_.data() + (size_t) y * cw * 3;
        for (int x = 0; x < cw; x++, d += 3) {
          uint64_t A = std::min<uint64_t>(rowA_[x], DEN);
          if (!A) continue;
          for (int c = 0; c < 3; c++) {
            uint64_t v = (rowS_[x * 3 + c] * 256 + (uint64_t) d[c] * (DEN - A) + 127ull * ONE) / DEN;
            d[c] = (uint16_t) std::min<uint64_t>(v, 65535);
          }
        }
      }
      if (lobj_[sg.idx]) {
        objs_draw_layer(scene_, objs_, (int) sg.idx, r.vis, canvas_.data());
        parts_draw_layer(scene_, parts_, (int) sg.idx, r.vis, canvas_.data());
        clips_draw_layer(scene_, clips_, (int) sg.idx, r.vis, canvas_.data());
      }
    } else {
      glow_apply(scene_.mods[sg.idx], mrt_[sg.idx], canvas_.data(), cw, ch);
    }
  }
}

void Player::render(Frame &out) {
  ensure();
  mods_eval(scene_, vals_, mrt_);
  bool rr = dirty_ || !cache_on_;
  if (rr) rebuild_runs();
  if (rr || has_dyn_) compose();
  int w = scene_.w, h = scene_.h, m = scene_.margin, cw = scene_.cw();
  out.w = w;
  out.h = h;
  int64_t shift = 0;
  for (const Param &p : scene_.brights) shift += eval_param(p, vals_);
  out.level_shift_q8 = (int32_t) shift;
  if (out.px.size() != (size_t) w * h * 3) out.px.assign((size_t) w * h * 3, 0);
  for (int y = 0; y < h; y++)
    for (int x = 0; x < w; x++)
      for (int c = 0; c < 3; c++)
        out.px[((size_t) y * w + x) * 3 + c] = canvas_[((size_t) (y + m) * cw + (x + m)) * 3 + c];
  // glow, objects, particles and clips are in the canvas: the compensation sees the whole composed frame
  if (xt_on_) crosstalk(out.px.data(), w, h, xt_near_, xt_refl_, xt_);
}

}  // namespace lp
