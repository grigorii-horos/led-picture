// Host-only reference: the old player's crosstalk compensation (firmware/player.h, "light bleeding over the
// canvas"), the block copied verbatim in float. Reads frames of 8.8 values from stdin, writes the 8-bit output
// the old player would send to the LEDs. Build: g++ -O2 -DREF_W=13 -DREF_H=11 ref_crosstalk.cpp
// Usage: ref_crosstalk NEAR REFL < frame (W*H*3 uint16 text)  -> W*H*3 lines (0..255)
#include <algorithm>
#include <cstdio>
#include <cstdlib>
#include <cstring>

static const int W = REF_W, H = REF_H, N = W * H;
static bool xtalk_on = true;
static float xt_near = .05f, xt_refl = .03f;
static float fin[H][W][3];
static float drv[H][W][3], nxt[H][W][3], blur[H][W][3];

int main(int argc, char **argv) {
  xt_near = (float) atof(argv[1]);
  xt_refl = (float) atof(argv[2]);
  for (int y = 0; y < H; y++)
    for (int x = 0; x < W; x++)
      for (int c = 0; c < 3; c++) {
        int v;
        if (scanf("%d", &v) != 1) return 2;
        fin[y][x][c] = (float) v;
      }
  // --- verbatim from firmware/player.h ---
  if (xtalk_on) {
    static const float G[3] = {1.f, .60653f, .13534f};               // e^(-t^2/2), t = 0..2
    const float kn = xt_near * 1.64872f;                              // e^(1/2): the side neighbour gets xt_near
    // start from the answer for an even field (target / (1 + the whole share), the gauss sums to
    // ~5.17 neighbours' worth): the passes then only fix the edges, 3 are plenty
    const float k0 = 1.f / (1.f + kn * 5.17f + xt_refl);
    for (int yy = 0; yy < H; yy++)
      for (int xx = 0; xx < W; xx++)
        for (int c = 0; c < 3; c++)
          drv[yy][xx][c] = fin[yy][xx][c] * k0;
    for (int pass = 0; pass < 3; pass++) {
      float mean[3] = {0.f, 0.f, 0.f};
      for (int yy = 0; yy < H; yy++)
        for (int xx = 0; xx < W; xx++)
          for (int c = 0; c < 3; c++) {
            mean[c] += drv[yy][xx][c] / N;
            float r = 0.f;                                            // along the row
            for (int t = -2; t <= 2; t++) {
              const int X = xx + t;
              if (X >= 0 && X < W)
                r += G[t < 0 ? -t : t] * drv[yy][X][c];
            }
            nxt[yy][xx][c] = r;
          }
      for (int yy = 0; yy < H; yy++)
        for (int xx = 0; xx < W; xx++)
          for (int c = 0; c < 3; c++) {
            float b = 0.f;                                            // then along the column
            for (int t = -2; t <= 2; t++) {
              const int Y = yy + t;
              if (Y >= 0 && Y < H)
                b += G[t < 0 ? -t : t] * nxt[Y][xx][c];
            }
            const float near = kn * (b - drv[yy][xx][c]);             // all but the pixel itself
            blur[yy][xx][c] = std::max(0.f, fin[yy][xx][c] - near - xt_refl * mean[c]);
          }
      memcpy(drv, blur, sizeof(drv));
    }
  }
  // --- end verbatim ---
  for (int y = 0; y < H; y++)
    for (int x = 0; x < W; x++)
      for (int c = 0; c < 3; c++) {
        const int32_t v16 = std::max<int32_t>(0, std::min<int32_t>(65535, (int32_t) drv[y][x][c] + 128));
        printf("%d\n", v16 >> 8);
      }
  return 0;
}
