// Particles: one mechanism for snow, rain, petals, leaves, sparks, bubbles and smoke. A source spawns
// particles over an area (or at a parent object), they fall / drift through its depth planes (each plane:
// a layer, a share, size / speed / brightness multipliers, an optional surface), land on the first surface cell they reach (a taken one absorbs them), lie, melt each on its own, and relaunch while a value is above a threshold.
// Integer math, one random stream per source, fixed pools (flying: max_alive per source; lying:
// max_lying + a few melting slots per surface), no allocation after parts_alloc. Semantics: docs/format.md.
#pragma once
#include <stddef.h>
#include <stdint.h>

#include <vector>

#include "lp_format.h"
#include "lp_objects.h"
#include "lp_rng.h"
#include "lp_values.h"

namespace lp {

// A flying particle lives in its source's turned frame: x across the motion, y along it (axis 0: the sheet's x, y;
// axis 1: the sheet's y, x), in the sheet of its plane's layer.
struct Part {
  bool alive = false;
  uint8_t plane = 0, col = 0;
  int32_t x = 0, y = 0;         // q8 across / along (the particle's top-left corner)
  int32_t vy = 0;               // px/s q8 along the motion, drawn at spawn and scaled by the plane
  int32_t carry_x = 0, carry_y = 0;  // movement remainders (px/s x ms mod 1000)
  int32_t life = 0;             // ms; 0 = until it leaves the canvas or lands
  int32_t idle = 0;             // ms without moving (a particle with no life limit that cannot move is dropped)
  int16_t tgt = 0;              // scatter: the cell along the motion it lands at (or beyond)
  int32_t grace = 0;            // ms after a relaunch during which it does not land again
  uint32_t age_ms = 0;
  int32_t fin = 0;              // fade-in ms (drawn at spawn; 0 = at once)
  uint16_t wper = 2000;         // wobble period ms
  uint8_t wph = 0;              // wobble phase, 256 = one turn
};

enum : uint8_t { LY_FREE = 0, LY_LYING = 1, LY_MELT = 2 };

struct Lying {
  uint8_t state = LY_FREE, src = 0, plane = 0, col = 0;
  int16_t x = 0, y = 0;         // sheet cell
  int32_t timer = 0;            // ms of lying left
  uint32_t seq = 0;             // landing order (compared with a signed difference: wrap safe)
  uint32_t vis = 0;             // 0..65536, falls while melting
};

struct SrcRT {
  Rng rng{1};
  Deck cols;                    // spawn columns from a deck (lp_rng.h): rain and snow even over the width
  std::vector<Part> p;
  int32_t wamp = 0;             // wobble amplitude now (q8 px), kept for drawing
  int64_t acc = 0;              // rate x ms not yet turned into a particle
  uint32_t spawned = 0, landed = 0, absorbed = 0, died = 0, relaunched = 0, peak = 0;  // diagnostics (wrap harmlessly)
  std::vector<uint32_t> hist;   // spawn column histogram (canvas columns)
  std::vector<uint32_t> pspawn; // per plane
};

struct SurfRT {
  std::vector<Lying> pool;
  std::vector<uint8_t> occ;     // bitset over the surface's sheet: cells holding a lying or melting particle
  uint32_t seq = 0, peak = 0;
};

struct PartRT {
  std::vector<SrcRT> src;
  std::vector<SurfRT> surf;
};

void parts_alloc(const Scene &s, PartRT &rt);  // sizes every pool (the only allocation)
size_t parts_bytes(const Scene &s);              // exactly what parts_alloc allocates
void parts_init(const Scene &s, uint32_t seed, PartRT &rt);
void parts_step(const Scene &s, const Values &v, uint32_t mask, const std::vector<ObjRT> &objs, PartRT &rt,
                uint32_t dt_ms);
// Lying particles, then flying ones, of the planes on `layer`, over the composed canvas (8.8 RGB), through the
// layer's offset now (from `v`).
void parts_draw_layer(const Scene &s, const PartRT &rt, const Values &v, int layer, uint32_t lvis, uint16_t *canvas);
// A flying particle's position in its plane's sheet (q8, without the wobble).
void part_xy(const PSrc &S, const Part &p, int32_t &x, int32_t &y);
unsigned parts_alive(const SrcRT &r);
unsigned parts_lying(const PartRT &rt, size_t src);  // lying + melting particles of a source

}  // namespace lp
