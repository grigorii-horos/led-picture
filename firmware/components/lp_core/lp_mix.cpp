#include "lp_mix.h"

#include <algorithm>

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

void crosstalk(uint16_t *px, int w, int h, int near_q8, int refl_q8, XtalkScratch &s) {
  static const int64_t G[3] = {65536, 39749, 8869};  // e^(-t^2/2), t = 0..2, q16
  const size_t n = (size_t) w * h, nc = n * 3;
  if (s.drv.size() != nc) return;
  const int64_t kn = ((int64_t) near_q8 * 256 * 108054) >> 16;   // near * e^(1/2), q16: the side neighbour gets `near`
  const int64_t refl = (int64_t) refl_q8 * 256;                   // q16
  // start from the answer for an even field: target / (1 + the whole share), the gauss sums to ~5.17 neighbours
  const int64_t k0 = ((int64_t) 1 << 32) / (65536 + ((kn * 338821) >> 16) + refl);
  int32_t *drv = s.drv.data(), *nxt = s.nxt.data(), *blur = s.blur.data();
  for (size_t i = 0; i < nc; i++) drv[i] = (int32_t) (((int64_t) px[i] * k0 + 32768) >> 16);
  for (int pass = 0; pass < 3; pass++) {
    int64_t sum[3] = {0, 0, 0};
    for (int y = 0; y < h; y++)
      for (int x = 0; x < w; x++)
        for (int c = 0; c < 3; c++) {
          sum[c] += drv[((size_t) y * w + x) * 3 + c];
          int64_t r = 0;  // along the row
          for (int t = -2; t <= 2; t++) {
            int X = x + t;
            if (X >= 0 && X < w) r += G[t < 0 ? -t : t] * drv[((size_t) y * w + X) * 3 + c];
          }
          nxt[((size_t) y * w + x) * 3 + c] = (int32_t) ((r + 32768) >> 16);
        }
    int32_t mean[3];
    for (int c = 0; c < 3; c++) mean[c] = (int32_t) ((sum[c] + (int64_t) n / 2) / (int64_t) n);
    for (int y = 0; y < h; y++)
      for (int x = 0; x < w; x++)
        for (int c = 0; c < 3; c++) {
          int64_t b = 0;  // then along the column
          for (int t = -2; t <= 2; t++) {
            int Y = y + t;
            if (Y >= 0 && Y < h) b += G[t < 0 ? -t : t] * nxt[((size_t) Y * w + x) * 3 + c];
          }
          const size_t i = ((size_t) y * w + x) * 3 + c;
          const int64_t bq = (b + 32768) >> 16;                       // all around, the pixel itself included
          const int64_t near = (kn * (bq - drv[i]) + 32768) >> 16;    // all but the pixel itself
          const int64_t v = (int64_t) px[i] - near - ((refl * mean[c] + 32768) >> 16);
          blur[i] = (int32_t) std::max<int64_t>(0, v);
        }
    std::copy(blur, blur + nc, drv);
  }
  for (size_t i = 0; i < nc; i++) px[i] = (uint16_t) std::min<int32_t>(65535, drv[i]);
}

}  // namespace lp
