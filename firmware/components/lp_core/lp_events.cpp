#include "lp_events.h"

#include <algorithm>

namespace lp {

namespace {

uint32_t phase_len(const Event &e, const EvRT &r) {
  return r.phase == 1 ? e.rise_ms : r.phase == 2 ? r.hold : e.fall_ms;
}

// progress 0..65536 of the event's contribution
uint32_t progress(const Event &e, const EvRT &r) {
  if (r.phase == 1) return e.rise_ms ? (uint32_t) ((uint64_t) r.t * 65536 / e.rise_ms) : 65536;
  if (r.phase == 2) return 65536;
  if (r.phase == 3) return e.fall_ms ? 65536 - (uint32_t) ((uint64_t) r.t * 65536 / e.fall_ms) : 0;
  return 0;
}

}  // namespace

void events_alloc(const Scene &s, std::vector<EvRT> &rt) { rt.assign(s.events.size(), EvRT()); }
size_t events_bytes(const Scene &s) { return s.events.size() * sizeof(EvRT); }

void events_init(const Scene &s, uint32_t seed, std::vector<EvRT> &rt) {
  for (size_t i = 0; i < s.events.size() && i < rt.size(); i++) {
    EvRT &r = rt[i];
    r = EvRT();
    r.rng = stream(seed, (uint32_t) i, 0xE7E70000u);
    r.luck.acc = (int32_t) (r.rng.next() & 0xFFFF) - 32768;   // a rare event may come early too
    r.wait = r.b_every.range(r.rng, s.events[i].every_lo, s.events[i].every_hi);
  }
}

bool events_step(const Scene &s, Values &v, uint32_t mask, std::vector<EvRT> &rt, uint32_t dt) {
  for (size_t i = 0; i < s.events.size() && i < rt.size(); i++) {
    const Event &e = s.events[i];
    EvRT &r = rt[i];
    const bool on = cond_ok(s.conds, e.cond, mask);
    // the schedule runs while the condition holds, also during a firing; a firing due while the previous
    // one is still going waits for it to finish
    if (on && r.wait) r.wait = r.wait > dt ? r.wait - dt : 0;
    if (r.phase) {
      uint32_t rem = dt;
      for (;;) {
        uint32_t len = phase_len(e, r);
        if (r.t + rem < len) { r.t += rem; break; }
        rem -= len - r.t;
        r.t = 0;
        if (++r.phase == 4) { r.phase = 0; break; }
      }
    }
    if (!r.phase && on && !r.wait) {
      bool fire = r.luck.roll(r.rng, e.chance);
      r.wait = r.b_every.range(r.rng, e.every_lo, e.every_hi);
      if (fire) {
        r.phase = 1;
        r.t = 0;
        r.hold = r.b_hold.range(r.rng, e.hold_lo, e.hold_hi);
      }
    }
    const int32_t rest = s.vars[e.var].rest;
    r.c = e.to > rest ? rest + (int32_t) ((int64_t) (e.to - rest) * progress(e, r) >> 16) : rest;
  }
  bool changed = false;
  for (size_t k = 0; k < s.vars.size(); k++) {
    int32_t m = s.vars[k].rest;
    for (size_t i = 0; i < s.events.size() && i < rt.size(); i++)
      if (s.events[i].var == k) m = std::max(m, rt[i].c);
    changed |= v.set_var((int) k, m);
  }
  return changed;
}

}  // namespace lp
