// Player: scene state, step(), render(). Integer math on the render path; no allocation after load
// (set_value and step allocate nothing; render only the first time the frame buffer is sized).
#pragma once
#include <stddef.h>
#include <stdint.h>

#include <string>
#include <vector>

#include "lp_format.h"
#include "lp_rng.h"
#include "lp_values.h"

namespace lp {

struct Frame {
  int w = 0, h = 0;
  std::vector<uint16_t> px;  // w*h*3, 8.8 linear
  int32_t level_shift_q8 = 0;  // scene brightness: steps * 256
};

class Player {
 public:
  bool load(const uint8_t *data, size_t len, std::string &err);
  // Keys the scene does not name (VALS) are ignored and counted (ignored_sets()); no allocation.
  void set_value(const char *k, const char *v);
  void set_value(const std::string &k, const std::string &v) { set_value(k.c_str(), v.c_str()); }
  void clear_value(const char *k);
  void clear_value(const std::string &k) { clear_value(k.c_str()); }
  void step(uint32_t dt_ms);
  void render(Frame &out);  // the visible W x H (middle of the canvas)
  uint32_t seed() const { return seed_; }
  void reseed(uint32_t s) { seed_ = s; }

  uint32_t time_ms() const { return time_ms_; }
  uint32_t cache_rebuilds() const { return rebuilds_; }
  unsigned ignored_sets() const { return vals_.ignored(); }
  void set_cache_enabled(bool on) { cache_on_ = on; }

 private:
  struct LayerRT {
    uint32_t vis = 0;                 // layer fade (0..65536)
    uint32_t w[MAX_STATES] = {0};     // state weights (0..65536), sum <= 65536
  };
  struct Item { uint8_t kind; uint16_t idx; };  // kind 0 layer, 1 tint

  void ensure();
  void rebuild();
  int active_state(const Layer &l) const;

  Scene scene_;
  uint32_t seed_ = 0;
  uint32_t time_ms_ = 0;
  Values vals_;
  uint32_t mask_ = 0;
  bool vals_dirty_ = true, inited_ = false;
  std::vector<LayerRT> rt_;
  std::vector<uint32_t> tvis_;
  std::vector<Item> items_;       // bottom to top
  std::vector<uint16_t> canvas_;  // composed stack, (W+2m)x(H+2m)x3
  bool dirty_ = true;
  bool cache_on_ = true;
  uint32_t rebuilds_ = 0;
};

}  // namespace lp
