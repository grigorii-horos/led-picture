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
  scene_ = std::move(s);
  seed_ = scene_.seed;
  time_ms_ = 0;
  vals_.init(scene_.vals);
  mask_ = 0;
  vals_dirty_ = true;
  inited_ = false;
  rt_.assign(scene_.layers.size(), LayerRT());
  tvis_.assign(scene_.tints.size(), 0);
  // z order: a tint goes below the layers of equal z (it acts on strictly lower ones), then by index
  items_.clear();
  for (size_t i = 0; i < scene_.layers.size(); i++) items_.push_back({0, (uint16_t) i});
  for (size_t i = 0; i < scene_.tints.size(); i++) items_.push_back({1, (uint16_t) i});
  auto zof = [&](const Item &it) { return it.kind ? scene_.tints[it.idx].z : scene_.layers[it.idx].z; };
  std::stable_sort(items_.begin(), items_.end(), [&](const Item &a, const Item &b) {
    int za = zof(a), zb = zof(b);
    if (za != zb) return za < zb;
    return a.kind > b.kind;
  });
  canvas_.assign((size_t) scene_.cw() * scene_.ch() * 3, 0);
  dirty_ = true;
  rebuilds_ = 0;
  return true;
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
    dirty_ = true;  // params (offsets, brightness) may depend on the values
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
}

// Crossfade: the active state rises at its own fade rate, the others shrink to what is left of 1 (in
// proportion), so a change mid-fade continues from the current mix. With no active state everything
// fades out at the rate of the state that is most visible.
void Player::step(uint32_t dt_ms) {
  ensure();
  time_ms_ += dt_ms;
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

// Compose the stack bottom to top. A layer is the weighted mix of its states' premultiplied pixels
// (two taps per state when a fractional vertical offset is set); a tint is a uniform veil over what
// is below it. Whole-stack rebuild: only when something changed (values, a fade in progress).
void Player::rebuild() {
  std::fill(canvas_.begin(), canvas_.end(), 0);
  const int cw = scene_.cw(), ch = scene_.ch();
  const size_t n = (size_t) cw * ch;
  const uint64_t DEN = 255ull * ONE;
  for (const Item &it : items_) {
    if (it.kind) {
      const Tint &t = scene_.tints[it.idx];
      uint64_t A = (uint64_t) t.rgba[3] * tvis_[it.idx];
      if (!A) continue;
      uint16_t *d = canvas_.data();
      for (size_t i = 0; i < n; i++, d += 3)
        for (int c = 0; c < 3; c++)
          d[c] = (uint16_t) (((uint64_t) t.rgba[c] * A * 256 + (uint64_t) d[c] * (DEN - A) + 127ull * ONE) / DEN);
      continue;
    }
    const Layer &l = scene_.layers[it.idx];
    const LayerRT &r = rt_[it.idx];
    if (!r.vis) continue;
    int32_t dy = eval_param(l.dy, vals_);  // q8 pixels; the layer moves down by dy
    for (int y = 0; y < ch; y++) {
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
      if (!nt) continue;
      uint16_t *d = canvas_.data() + (size_t) y * cw * 3;
      for (int x = 0; x < cw; x++, d += 3) {
        uint64_t A = 0, S[3] = {0, 0, 0};
        for (int t = 0; t < nt; t++) {
          const uint8_t *p = rows[t] + x * 4;
          uint64_t wa = (uint64_t) wt[t] * p[3];
          A += wa;
          S[0] += wa * p[0];
          S[1] += wa * p[1];
          S[2] += wa * p[2];
        }
        if (!A) continue;
        for (int c = 0; c < 3; c++)
          d[c] = (uint16_t) ((S[c] * 256 + (uint64_t) d[c] * (DEN - A) + 127ull * ONE) / DEN);
      }
    }
  }
  rebuilds_++;
  dirty_ = false;
}

void Player::render(Frame &out) {
  ensure();
  if (dirty_ || !cache_on_) rebuild();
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
}

}  // namespace lp
