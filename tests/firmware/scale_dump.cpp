// prints the brightness scale for the params given on the command line:
//   scale_dump VIRTUAL_POSITIONS MODIFIER_ONLY_LEVELS MOD_RATIO FILL_TO GLOBAL_LEVELS
// lines: "S pos b" for the slider, "P b level factor" for split() over a grid of b
#include <cstdio>
#include <cstdlib>
#include "scale.h"

int main(int argc, char **argv) {
  if (argc != 6)
    return 2;
  lp_scale::Params p{atoi(argv[1]), atoi(argv[2]), (float) atof(argv[3]), (float) atof(argv[4]), atoi(argv[5])};
  for (int pos = 1; pos <= 255; pos++)
    printf("S %d %.7g\n", pos, lp_scale::slider_b(p, pos));
  for (int i = 0; i <= 400; i++) {
    const float b = 0.01f * i * i / 40.f;   // 0 .. 40, denser at the bottom
    int lv;
    float f;
    lp_scale::split(p, b, lv, f);
    printf("P %.7g %d %.7g\n", b, lv, f);
  }
  printf("T %.7g\n", lp_scale::b_top(p));
  return 0;
}
