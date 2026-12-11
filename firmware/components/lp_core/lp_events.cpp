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
    r.lead = (int16_t) i;
    if (s.events[i].group != 0xFF)
      for (size_t k = 0; k < i; k++)
        if (s.events[k].group == s.events[i].group) { r.lead = (int16_t) k; break; }
  }
}

namespace {

// a group's next firing: one of its members whose condition holds, from a bag of their weights (each member
// `weight` times per bag), so the shares hold and streaks stay short; -1 when none may fire
// (in_turn: the next one in record order instead)
int pick_member(const Scene &s, uint32_t mask, std::vector<EvRT> &rt, size_t lead) {
  const size_t n = std::min(s.events.size(), rt.size());
  if (s.events[lead].in_turn) {   // the next member after the last one, in record order, whose condition holds
    for (size_t step = 1; step <= n; step++) {
      size_t k = (size_t) ((rt[lead].last < 0 ? (int64_t) lead - 1 : rt[lead].last) + (int64_t) step) % n;
      if (k < lead) continue;
      if (rt[k].lead == (int16_t) lead && cond_ok(s.conds, s.events[k].cond, mask)) {
        rt[lead].last = (int16_t) k;
        return (int) k;
      }
    }
    return -1;
  }
  // a member may fire now: its condition holds and (no_repeat) it is not one of the last picks, unless only those can
  const int nr = s.events[lead].no_repeat;
  auto recent = [&](size_t k) {
    for (int r = 0; r < nr; r++)
      if (rt[lead].recent[r] == (int16_t) k) return true;
    return false;
  };
  bool fresh_any = false;
  for (size_t k = lead; k < n; k++)
    fresh_any |= rt[k].lead == (int16_t) lead && cond_ok(s.conds, s.events[k].cond, mask) && !recent(k);
  auto may = [&](size_t k) {
    return rt[k].lead == (int16_t) lead && cond_ok(s.conds, s.events[k].cond, mask) && !(fresh_any && recent(k));
  };
  auto picked = [&](size_t k) {
    rt[lead].recent[1] = rt[lead].recent[0];
    rt[lead].recent[0] = (int16_t) k;
    return (int) k;
  };
  for (int pass = 0; pass < 2; pass++) {
    uint32_t total = 0;
    for (size_t k = lead; k < n; k++)
      if (may(k)) total += rt[k].left;
    if (total) {
      uint32_t x = rt[lead].rng.range(0, total - 1);
      for (size_t k = lead; k < n; k++) {
        if (!may(k)) continue;
        if (x < rt[k].left) { rt[k].left--; return picked(k); }
        x -= rt[k].left;
      }
    }
    bool any = false;   // the bag is out for the members that may fire now: a new bag
    for (size_t k = lead; k < n; k++)
      if (rt[k].lead == (int16_t) lead) { rt[k].left = s.events[k].weight; any |= may(k); }
    if (!any) return -1;
  }
  return -1;
}

}  // namespace

bool events_step(const Scene &s, Values &v, uint32_t mask, std::vector<EvRT> &rt, uint32_t dt) {
  const size_t n = std::min(s.events.size(), rt.size());
  // the firings run on
  for (size_t i = 0; i < n; i++) {
    const Event &e = s.events[i];
    EvRT &r = rt[i];
    if (!r.phase) continue;
    uint32_t rem = dt;
    for (;;) {
      uint32_t len = phase_len(e, r);
      if (r.t + rem < len) { r.t += rem; break; }
      rem -= len - r.t;
      r.t = 0;
      if (++r.phase == 4) { r.phase = 0; break; }
    }
  }
  // the schedules: one per event, or one per group (its first event's every, chance, from_end and condition)
  for (size_t i = 0; i < n; i++) {
    EvRT &r = rt[i];
    if (r.lead != (int16_t) i) continue;
    const Event &e = s.events[i];
    const bool on = cond_ok(s.conds, e.cond, mask);
    bool busy = false;
    for (size_t k = i; k < n; k++) busy |= rt[k].lead == (int16_t) i && rt[k].phase;
    if (r.redraw && !busy) {
      r.redraw = false;
      r.wait = r.b_every.range(r.rng, e.every_lo, e.every_hi);
      continue;   // the interval starts now
    }
    // the schedule counts down while the condition holds (from_end: only between firings); a firing due while
    // the last one is still going waits for it to finish
    if (on && r.wait && !(e.from_end && (busy || r.redraw))) r.wait = r.wait > dt ? r.wait - dt : 0;
    if (busy || r.redraw || !on || r.wait) continue;
    bool fire = r.luck.roll(r.rng, e.chance);
    int m = !fire ? -1 : e.group == 0xFF ? (int) i : pick_member(s, mask, rt, i);
    if (m >= 0 && e.from_end) r.redraw = true;
    else r.wait = r.b_every.range(r.rng, e.every_lo, e.every_hi);
    if (m >= 0) {
      EvRT &f = rt[(size_t) m];
      f.phase = 1;
      f.t = 0;
      f.hold = f.b_hold.range(f.rng, s.events[(size_t) m].hold_lo, s.events[(size_t) m].hold_hi);
    }
  }
  for (size_t i = 0; i < n; i++) {
    const Event &e = s.events[i];
    EvRT &r = rt[i];
    const int32_t rest = s.vars[e.var].rest;
    r.c = e.to > rest ? (int32_t) (rest + (((int64_t) e.to - rest) * progress(e, r) >> 16)) : rest;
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
