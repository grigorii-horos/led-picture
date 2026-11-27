#include "lp_scene.h"

#include <algorithm>

#include "lp_mix.h"

namespace lp {

bool Player::load(const uint8_t *data, size_t len, std::string &err) {
  Scene s;
  if (!parse_scene(data, len, s, err)) return false;
  scene_ = std::move(s);
  seed_ = scene_.seed;
  time_ms_ = 0;
  values_.clear();
  order_.clear();
  for (size_t i = 0; i < scene_.layers.size(); i++) order_.push_back((int) i);
  std::stable_sort(order_.begin(), order_.end(),
                   [&](int a, int b) { return scene_.layers[a].z < scene_.layers[b].z; });
  canvas_.assign((size_t) scene_.cw() * scene_.ch() * 3, 0);
  dirty_ = true;
  rebuilds_ = 0;
  return true;
}

void Player::set_value(const std::string &k, const std::string &v) {
  auto it = values_.find(k);
  if (it != values_.end() && it->second == v) return;
  values_[k] = v;
  dirty_ = true;
}

void Player::clear_value(const std::string &k) {
  if (values_.erase(k)) dirty_ = true;
}

void Player::step(uint32_t dt_ms) { time_ms_ += dt_ms; }

// Compose every layer's active state bottom to top. Task 1 has only static layers, so the whole
// stack is one static run; later tasks split runs at modifiers/objects.
void Player::rebuild() {
  std::fill(canvas_.begin(), canvas_.end(), 0);
  size_t n = (size_t) scene_.cw() * scene_.ch();
  for (int li : order_) {
    const Layer &l = scene_.layers[li];
    for (const MapState &m : l.states) {
      if (m.cond == NO_COND) {
        over_rgba(canvas_.data(), m.rgba.data(), n);
        break;
      }
    }
  }
  rebuilds_++;
  dirty_ = false;
}

void Player::render(Frame &out) {
  if (dirty_ || !cache_on_) rebuild();
  int w = scene_.w, h = scene_.h, m = scene_.margin, cw = scene_.cw();
  out.w = w;
  out.h = h;
  out.level_shift_q8 = 0;
  if (out.px.size() != (size_t) w * h * 3) out.px.assign((size_t) w * h * 3, 0);
  for (int y = 0; y < h; y++)
    for (int x = 0; x < w; x++)
      for (int c = 0; c < 3; c++)
        out.px[((size_t) y * w + x) * 3 + c] = canvas_[((size_t) (y + m) * cw + (x + m)) * 3 + c];
}

}  // namespace lp
