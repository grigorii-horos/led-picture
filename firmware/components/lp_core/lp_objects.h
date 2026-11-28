// Objects: instances of sprites that spawn, move (Still / Pass / Hover), follow a parent (attach / link)
// and are drawn into their layer's place in the stack, plus lines between anchors. Integer math, one
// random stream per object record, a fixed instance pool per object (no allocation after objs_alloc).
// Semantics: docs/format.md.
#pragma once
#include <stddef.h>
#include <stdint.h>

#include <vector>

#include "lp_format.h"
#include "lp_rng.h"
#include "lp_values.h"

namespace lp {

struct ObjInst {
  bool alive = false, mirror = false, seen = false, ended = false, has_trail = false;
  bool mirror_y = false;            // flip_y: drawn upside down (a crossing towards smaller y)
  bool fresh = false;               // spawned in the current step (group minimums: one forced spawn per step)
  uint8_t spr = 0, tint[4] = {255, 255, 255, 255};
  uint8_t seg = 0, hstate = 0, tgt = 0;
  bool rev = false;
  uint32_t vis = 0, mvis = 0;       // own fade (when) and the product with the parent chain, 0..65536
  uint32_t age_ms = 0, trail_age = 0, trail_ms = 1;
  int32_t speed = 0;                // px/s q8, drawn at spawn when a Range
  int32_t carry = 0;                // movement remainder (px/s x ms mod 1000)
  int32_t timer = 0, wait = 0;      // hover: ms left in dwell / away; dead Pass slot: ms to the next spawn
  int32_t snx = 0, sny = 0, tx = 0, ty = 0;  // last whole-pixel position, trail position
  int64_t x = 0, y = 0;             // q8 coordinates of the sprite's top-left pixel in its layer's sheet
  int64_t seg_t = 0, ex = 0, ey = 0;  // pass: distance along the segment (q8 px); hover: exit point
};

struct ObjRT {
  Rng rng{1};
  // balanced draws (lp_rng.h), shared by the record's instances
  Bag4 b_pause, b_speed, b_dwell, b_away;
  Coin dir;
  Deck var, spot;
  Luck leave;
  std::vector<ObjInst> inst;
};

void objs_alloc(const Scene &s, std::vector<ObjRT> &rt);  // sizes the pools (the only allocation)
size_t objs_bytes(const Scene &s);                         // exactly what objs_alloc allocates
void objs_init(const Scene &s, uint32_t seed, const Values &v, uint32_t mask, std::vector<ObjRT> &rt);
void objs_step(const Scene &s, const Values &v, uint32_t mask, std::vector<ObjRT> &rt, uint32_t dt_ms);
// Draw the lines, then the objects of `layer` (record order) over the composed canvas (8.8 RGB, cw x ch);
// lvis = the layer fade (0..65536). Positions are in the layer's sheet, drawn through its offset now (from `v`).
void objs_draw_layer(const Scene &s, const std::vector<ObjRT> &rt, const Values &v, int layer, uint32_t lvis,
                     uint16_t *canvas);
unsigned objs_alive(const ObjRT &r);
// One blended contribution to a canvas pixel (A = sum weight*alpha, scale 255*65536; S = same x colour), shared
// with the particle drawing.
void obj_blend_px(uint16_t *d, uint64_t A, const uint64_t *S, uint8_t mode);

}  // namespace lp
