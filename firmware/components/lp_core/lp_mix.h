// Compositing in 8.8 linear light.
#pragma once
#include <stddef.h>
#include <stdint.h>

namespace lp {

// 8-bit channel value -> 8.8 fixed (255 -> 65280)
inline uint16_t to_q8(uint8_t v) { return (uint16_t) (v << 8); }

// Standard alpha-over of an RGBA8 map (colour straight, alpha 0..255) onto an 8.8 RGB canvas
// of n pixels (3 uint16 per pixel).
void over_rgba(uint16_t *dst, const uint8_t *rgba, size_t n);

}  // namespace lp
