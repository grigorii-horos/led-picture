// Player: scene state, step(), render(). Integer math only; no allocation after load/first render.
#pragma once
#include <stddef.h>
#include <stdint.h>

#include <map>
#include <string>
#include <vector>

#include "lp_format.h"
#include "lp_rng.h"

namespace lp {

struct Frame {
  int w = 0, h = 0;
  std::vector<uint16_t> px;  // w*h*3, 8.8 linear
  int32_t level_shift_q8 = 0;
};

class Player {
 public:
  bool load(const uint8_t *data, size_t len, std::string &err);
  void set_value(const std::string &k, const std::string &v);
  void clear_value(const std::string &k);
  void step(uint32_t dt_ms);
  void render(Frame &out);  // the visible W x H (middle of the canvas)
  uint32_t seed() const { return seed_; }
  void reseed(uint32_t s) { seed_ = s; }

  uint32_t time_ms() const { return time_ms_; }
  uint32_t cache_rebuilds() const { return rebuilds_; }
  void set_cache_enabled(bool on) { cache_on_ = on; }

 private:
  void rebuild();

  Scene scene_;
  uint32_t seed_ = 0;
  uint32_t time_ms_ = 0;
  std::map<std::string, std::string> values_;
  std::vector<int> order_;       // layer indices, bottom to top
  std::vector<uint16_t> canvas_; // composed static run, (W+2m)x(H+2m)x3
  bool dirty_ = true;
  bool cache_on_ = true;
  uint32_t rebuilds_ = 0;
};

}  // namespace lp
