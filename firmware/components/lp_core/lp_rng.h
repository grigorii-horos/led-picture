// xorshift32 streams: one per object / modifier / event / particle source.
#pragma once
#include <stdint.h>

namespace lp {

struct Rng {
  uint32_t s;
  uint32_t next() {
    uint32_t x = s;
    x ^= x << 13;
    x ^= x >> 17;
    x ^= x << 5;
    s = x;
    return x;
  }
  // uniform-ish integer in [lo, hi] inclusive (modulo; bias is irrelevant at these sizes)
  uint32_t range(uint32_t lo, uint32_t hi) {
    if (hi <= lo) return lo;
    return lo + (uint32_t) (next() % ((uint64_t) hi - lo + 1));  // 64 bits: the full range 0..0xFFFFFFFF too
  }
};

// Balanced ("shuffle bag") draws, so a scene never runs into long streaks of the same choice; the long-run
// shares stay those of the plain draw. Each keeps a few bytes of state per record.

// The range [lo, hi] in four quarters drawn from a bag (each quarter once per four draws), uniform inside the
// quarter: at most two draws in a row from the same quarter (no three short pauses in a row).
struct Bag4 {
  uint8_t used = 0;
  uint32_t range(Rng &r, uint32_t lo, uint32_t hi) {
    if (hi <= lo) return lo;
    if (used == 15) used = 0;
    uint32_t k = r.range(0, 3u - (uint32_t) __builtin_popcount(used)), q = 0;
    for (;; q++)
      if (!(used >> q & 1) && k-- == 0) break;
    used |= (uint8_t) (1u << q);
    uint64_t span = (uint64_t) hi - lo + 1;
    uint32_t a = lo + (uint32_t) (span * q / 4), b = lo + (uint32_t) (span * (q + 1) / 4);
    return b > a ? r.range(a, b - 1) : a;
  }
};

// A coin from a bag of two heads and two tails: at most four the same way in a row.
struct Coin {
  uint8_t h = 0, t = 0;
  bool flip(Rng &r) {
    if (!h && !t) h = t = 2;
    bool head = r.range(0, (uint32_t) (h + t) - 1) < h;
    if (head) h--;
    else t--;
    return head;
  }
};

// One of n from a deck: every choice once before any comes again, never the same twice in a row (n > 1),
// and never `avoid` (the current one, NO_AVOID for none) when another is left. Above 32 choices it is a
// plain draw that only skips the last one.
struct Deck {
  static constexpr uint32_t NO_AVOID = 0xFFFFFFFFu;
  uint32_t used = 0;
  uint32_t last = NO_AVOID;  // the full index (a deck of a sheet-wide rect may have thousands of columns)
  uint32_t pick(Rng &r, uint32_t n, uint32_t avoid = NO_AVOID) {
    if (n <= 1) return 0;
    if (n > 32) {
      uint32_t k = r.range(0, n - 2);
      return last = (k >= last ? k + 1 : k), last;
    }
    uint32_t all = n == 32 ? 0xFFFFFFFFu : (1u << n) - 1;
    uint32_t ban = (last < n ? 1u << last : 0) | (avoid < n ? 1u << avoid : 0);
    if (!(all & ~used & ~ban)) used = 0;        // the deck is out (or only banned ones are left): a new deck
    uint32_t free = all & ~used & ~ban;
    if (!free) free = all & ~used;              // n == 2 with both banned: take any
    uint32_t k = r.range(0, (uint32_t) __builtin_popcount(free) - 1), q = 0;
    for (;; q++)
      if ((free >> q & 1) && k-- == 0) break;
    used |= 1u << q;
    last = q;
    return q;
  }
};

// A yes/no with chance p (q16, 0..65536) and memory: the chance grows by p on every roll and a "yes" takes one
// off, so the long-run rate is exactly p, but a "yes" right after a "yes" is rare and a long run of "no" rarer.
struct Luck {
  int32_t acc = 0;
  bool roll(Rng &r, uint32_t p16) {
    if (p16 >= 65536) return true;
    if (!p16) return false;  // never: acc may start above 0, and would otherwise give one "yes"
    acc += (int32_t) p16;
    bool yes = acc > 0 && (acc >= 65536 || (int32_t) (r.next() & 0xFFFF) < acc);
    if (yes) acc -= 65536;
    return yes;
  }
};

inline uint32_t mix32(uint32_t h) {
  h ^= h >> 16;
  h *= 0x7FEB352Du;
  h ^= h >> 15;
  h *= 0x846CA68Bu;
  h ^= h >> 16;
  return h;
}

// Independent stream from (scene seed, record index, purpose): integer hash, never state 0.
inline Rng stream(uint32_t seed, uint32_t index, uint32_t purpose) {
  uint32_t h = mix32(mix32(seed ^ index) ^ purpose);
  if (h == 0) h = 0x9E3779B9u;
  Rng r{h};
  r.next();  // decorrelate the first output from the hash
  return r;
}

}  // namespace lp
