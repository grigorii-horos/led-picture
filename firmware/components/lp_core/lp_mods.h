// Pixel modifiers: flicker, blink, wave, sway (act on one layer's own pixels) and glow (acts on the
// composed stack). Integer math, sine from a table, one random stream per pixel; no allocation
// after mods_init. Semantics: docs/format.md.
#pragma once
#include <stddef.h>
#include <stdint.h>

#include <vector>

#include "lp_format.h"
#include "lp_values.h"

namespace lp {

struct PixelState {
  uint32_t ph1 = 0, ph2 = 0, ph3 = 0;  // phases, 2^32 = one turn (flicker: three sines; sway: ph1)
  uint32_t ratio = 0, ratio3 = 0;  // flicker: second / third sine speed over the first, q8
  uint32_t rate1 = 256;       // own rhythm: this pixel's speed / the nominal one, q8 (0.6 .. 1.4)
  int32_t rem = 0;            // blink: ms left in the current phase
  uint32_t rng = 1;           // blink: this pixel's stream state
  uint8_t on = 1;             // blink
};

// Runtime state of one modifier.
struct ModRT {
  std::vector<PixelState> ps;
  std::vector<int32_t> rv[3];     // Range draws: per pixel (flicker, blink, sway) or one (wave, glow)
  std::vector<uint32_t> rowstart; // px index of the first pixel of each sheet row (sh + 1 entries)
  std::vector<uint16_t> gsrc;     // glow: source colours, snapshot
  std::vector<uint64_t> lift;     // vertical sway: the lifted pixels (4 sums each)
  int32_t cur[3] = {0, 0, 0};     // params at the current values (q8)
  int64_t wacc = 0;               // wave: crest travel, q8 px * 1000
  int xmin = 0, xmax = 0, ymin = 0, ymax = 0;
};

// Size all state at load (the only allocation); mods_init then refills it from a seed.
void mods_alloc(const Scene &s, std::vector<ModRT> &rt);
size_t mods_bytes(const Scene &s);  // exactly what mods_alloc allocates
// Redraw the state of every modifier from the scene seed: per pixel from stream(seed, record
// index, canvas pixel index). `vals` gives ByValue params their initial value (blink starts in a
// random phase of its duty cycle).
void mods_init(const Scene &s, uint32_t seed, const Values &vals, std::vector<ModRT> &rt);
void mods_eval(const Scene &s, const Values &vals, std::vector<ModRT> &rt);   // refresh cur[]
void mods_step(const Scene &s, std::vector<ModRT> &rt, uint32_t dt_ms);

// Apply modifier `m` (not glow) to row y of its layer (cw = the row's full width): A (alpha sum, scale 255*65536) and
// S (3 colour sums per pixel, same scale x colour) hold only its columns [c0, c1) (A[0] is column c0); pixels outside
// them are left alone; vis = the layer fade (0..65536). tmp: 4*(c1 - c0) uint64.
void mod_apply_row(const Mod &m, const ModRT &rt, int cw, int y, uint32_t vis, uint64_t *A, uint64_t *S,
                   uint64_t *tmp, int c0, int c1);

// Vertical sway over the sheet rows [lo, hi) held in A / S (the columns [c0, c1) of a sheet sw wide, row lo first):
// each targeted pixel of those rows and columns
// is lifted out and put back at y + amp * sin, split between two rows of its column.
void mod_sway_y(const Mod &m, ModRT &rt, int sw, int lo, int hi, uint64_t *A, uint64_t *S, int c0, int c1);

// Glow: add light from the composed canvas pixels of `m` to their neighbours (8.8 RGB, cw x ch). The targets are
// sheet pixels (sheet width sw); sheet pixel (x, y) is canvas (x + ix, y + iy), the whole-pixel part of the offset.
void glow_apply(const Mod &m, ModRT &rt, uint16_t *canvas, int cw, int ch, int sw, int ix, int iy);

}  // namespace lp
