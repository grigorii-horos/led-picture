// Compositing in 8.8 linear light.
#pragma once
#include <stddef.h>
#include <stdint.h>

#include <vector>

namespace lp {

// 8-bit channel value -> 8.8 fixed (255 -> 65280)
inline uint16_t to_q8(uint8_t v) { return (uint16_t) (v << 8); }

// Standard alpha-over of an RGBA8 map (colour straight, alpha 0..255) onto an 8.8 RGB canvas
// of n pixels (3 uint16 per pixel).
void over_rgba(uint16_t *dst, const uint8_t *rgba, size_t n);

// Crosstalk compensation, ported from the old player (firmware/player.h): the light a pixel gets from its
// neighbours (near: the side neighbour's share, spread by a gauss curve over 2 px; refl: a share of the mean of
// the whole picture) is taken off its drive value, 3 passes, never below 0. Works on the visible w x h LEDs
// only, in place on 8.8 RGB. Integer / fixed point (q16 coefficients); scratch = 3 buffers of w*h*3 int32.
struct XtalkScratch { std::vector<int32_t> drv, nxt, blur; void alloc(size_t n) { drv.assign(n, 0); nxt.assign(n, 0); blur.assign(n, 0); } };
void crosstalk(uint16_t *px, int w, int h, int near_q8, int refl_q8, XtalkScratch &s);

}  // namespace lp
