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
  // z order: a tint goes below the layers of equal z (it acts on strictly lower ones), a glow right
  // after its own layer; then by layer index, then file order
  items_.clear();
  for (size_t i = 0; i < scene_.layers.size(); i++) items_.push_back({0, (uint16_t) i});
  for (size_t i = 0; i < scene_.tints.size(); i++) items_.push_back({1, (uint16_t) i});
  lmods_.assign(scene_.layers.size(), std::vector<uint16_t>());
  for (size_t i = 0; i < scene_.mods.size(); i++) {
    if (scene_.mods[i].kind == MOD_GLOW) items_.push_back({2, (uint16_t) i});
    else lmods_[scene_.mods[i].layer].push_back((uint16_t) i);
  }
  auto key = [&](const Item &it, int &z, int &rank) {
    if (it.kind == 1) { z = scene_.tints[it.idx].z; rank = 0; }
    else if (it.kind == 0) { z = scene_.layers[it.idx].z; rank = 1 + 2 * it.idx; }
    else { int l = scene_.mods[it.idx].layer; z = scene_.layers[l].z; rank = 2 + 2 * l; }
  };
  std::stable_sort(items_.begin(), items_.end(), [&](const Item &a, const Item &b) {
    int za, ra, zb, rb;
    key(a, za, ra);
    key(b, zb, rb);
    return za != zb ? za < zb : ra < rb;
  });
  lobj_.assign(scene_.layers.size(), 0);
  for (const Obj &o : scene_.objs) lobj_[o.layer] = 1;
  for (const Line &l : scene_.lines) lobj_[l.layer] = 1;
  for (const PSrc &ps : scene_.psrcs)
    for (const Plane &pl : ps.planes) lobj_[pl.layer] = 1;
  for (const Clip &c : scene_.clips) lobj_[c.layer] = 1;
  auto dynamic = [&](const Item &it) {
    return it.kind == 2 || (it.kind == 0 && (!lmods_[it.idx].empty() || lobj_[it.idx]));
  };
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
  runs_.clear();
  plan_.clear();
  has_dyn_ = false;
  const size_t npx = (size_t) scene_.cw() * scene_.ch();
  for (size_t i = 0; i < items_.size();) {
    if (dynamic(items_[i])) {
      plan_.push_back({items_[i].kind == 2 ? (uint8_t) 2 : (uint8_t) 1, items_[i].idx});
      has_dyn_ = true;
      i++;
      continue;
    }
    size_t j = i;
    while (j < items_.size() && !dynamic(items_[j])) j++;
    Run r;
    r.first = i;
    r.last = j;
    r.K.assign(npx, ONE);
    r.B.assign(npx * 3, 0);
    runs_.push_back(std::move(r));
    plan_.push_back({0, (uint16_t) (runs_.size() - 1)});
    i = j;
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
