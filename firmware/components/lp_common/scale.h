#pragma once
// The brightness scale shared by the strip drivers (pure functions, also built on the host by
// tests/test_scale.py). Brightness B is in units of "hardware level 1 at full colour".
//
// - The slider's 255 positions -> B, even steps by ratio: the first virtual_positions go from
//   1/32 up to 1 through the colours (below hardware level 1); the rest from 1 up to the top
//   level (the last level minus modifier_only_levels; those are left for the scene's shifts:
//   day +1, a lightning flash). virtual_positions 0 (or 1) = the slider starts at level 1.
// - split(): B -> a hardware level + a colour factor. Up to fill_to_level the colours fill in
//   between levels (no dead spans), above it the nearest plain level.
// - Strips without a global brightness field (global_levels 0, WS2812): the same split; their
//   driver turns the level into a colour factor level/31 (the player already scaled the colours
//   by the factor), so what reaches the LED is B/31 of full colour on both kinds of strip.
// - Effects multiply B by mod_ratio per step of their shifts; B is kept within 1/40 .. 31.
#include <algorithm>
#include <cmath>

namespace lp_scale {

struct Params {
  int virtual_positions;     // 0..254
  int modifier_only_levels;  // 0..8
  float mod_ratio;           // > 1
  float fill_to_level;       // >= 1
  int global_levels;         // 32 (5-bit field) or 0 (none)
};

static constexpr float B_MIN = 1.f / 40.f, B_BOTTOM = 1.f / 32.f, B_MAX = 31.f;

inline float b_top(const Params &p) { return B_MAX - (float) p.modifier_only_levels; }

inline float slider_b(const Params &p, int pos) {   // pos 1..255
  pos = std::max(1, std::min(255, pos));
  const int vp = p.virtual_positions;
  if (vp <= 1)
    return std::pow(b_top(p), (pos - 1) / 254.f);
  if (pos <= vp)
    return std::pow(1.f / B_BOTTOM, (float) (pos - vp) / (vp - 1));
  return std::pow(b_top(p), (float) (pos - vp) / (255 - vp));
}

inline void split(const Params &p, float b, int &level, float &factor) {
  b = std::max(B_MIN, std::min(B_MAX, b));
  if (b < 1.f) {
    level = 1;
    factor = b;
  } else if (b <= p.fill_to_level) {
    level = (int) std::ceil(b - 1e-4f);
    factor = b / level;
  } else {
    level = std::min(31, (int) std::lround(b));
    factor = 1.f;
  }
}

}  // namespace lp_scale
