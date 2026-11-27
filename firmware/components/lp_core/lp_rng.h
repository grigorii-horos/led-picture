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
    return lo + next() % (hi - lo + 1);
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
