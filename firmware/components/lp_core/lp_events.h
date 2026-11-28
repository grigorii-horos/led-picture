// Events: a variable rises to a value, holds, falls back; fired at random intervals while a condition holds.
// No platform headers, no allocation after load.
#pragma once
#include <stdint.h>

#include <vector>

#include "lp_format.h"
#include "lp_rng.h"
#include "lp_values.h"

namespace lp {

struct EvRT {
  Rng rng{1};
  Bag4 b_every, b_hold;  // balanced draws (lp_rng.h)
  Luck luck;
  uint8_t phase = 0;  // 0 idle, 1 rise, 2 hold, 3 fall
  uint32_t t = 0, hold = 0, wait = 0;  // ms in the phase, drawn hold, ms to the next scheduled firing
  int32_t c = 0;  // contribution to the variable (q8)
  int16_t lead = 0;     // the event that owns this one's schedule (itself, or its group's first event)
  bool redraw = false;  // the owner of a from_end schedule: draw the next interval once its firing is over
  int16_t last = -1;    // the first event of an in_turn group: the member that fired last
  int16_t recent[2] = {-1, -1};  // the first event of a group: its last two picks (no_repeat), newest first
  uint8_t left = 0;     // a group member: firings left in the group's current bag of weights
};

void events_alloc(const Scene &s, std::vector<EvRT> &rt);
size_t events_bytes(const Scene &s);  // exactly what events_alloc allocates
void events_init(const Scene &s, uint32_t seed, std::vector<EvRT> &rt);
// Advance every event and write the variables (max of the rest and all contributions).
// Returns true when a variable changed.
bool events_step(const Scene &s, Values &v, uint32_t mask, std::vector<EvRT> &rt, uint32_t dt_ms);

}  // namespace lp
