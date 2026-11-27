#include "lp_mix.h"

namespace lp {

void over_rgba(uint16_t *dst, const uint8_t *rgba, size_t n) {
  for (size_t i = 0; i < n; i++, dst += 3, rgba += 4) {
    uint32_t a = rgba[3];
    if (a == 0) continue;
    for (int c = 0; c < 3; c++) {
      uint32_t s = to_q8(rgba[c]);
      // out = (s*a + d*(255-a)) / 255, rounded
      dst[c] = (uint16_t) ((s * a + (uint32_t) dst[c] * (255 - a) + 127) / 255);
    }
  }
}

}  // namespace lp
