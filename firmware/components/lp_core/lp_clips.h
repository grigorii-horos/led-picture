// Frame clips (fallback for what the generators cannot express): RGBA frames laid over a layer. The frames
// stay zlib-packed (delta against the previous frame) in the scene; only the clip that plays is unpacked,
// into the one fixed buffer sized at load for the largest clip. Semantics: docs/format.md.
#pragma once
#include <stddef.h>
#include <stdint.h>

#include <vector>

#include "lp_format.h"
#include "lp_rng.h"
#include "lp_values.h"

namespace lp {

struct ClipRT {
  Rng rng{1};
  Bag4 b_every;  // balanced draw of the pause (lp_rng.h)
  bool playing = false, was_on = false;
  bool pending = false;  // CLIP_ONCE: the condition began and the play has not started yet (buffer taken)
  uint32_t t = 0;     // ms into the play
  uint32_t wait = 0;  // CLIP_EVERY: ms to the next play (counts down while the condition holds)
  bool broken = false;  // its stream did not inflate: it never plays (not tried again every step)
};

struct ClipSet {
  std::vector<ClipRT> rt;
  std::vector<uint8_t> buf;  // the one unpacked clip (largest at load)
  int owner = -1;            // the clip held in `buf`, -1 none
  uint32_t used = 0;         // bytes of the unpacked clip that is playing, 0 when none
  uint32_t mem() const { return owner >= 0 ? used : 0; }      // bytes in use (lpsim trace)
  uint32_t capacity() const { return (uint32_t) buf.size(); }  // the buffer: the largest clip, 0 without clips
};

void clips_alloc(const Scene &s, ClipSet &c);  // the only allocation
size_t clips_bytes(const Scene &s);              // exactly what clips_alloc allocates
void clips_init(const Scene &s, uint32_t seed, ClipSet &c);
void clips_step(const Scene &s, uint32_t mask, ClipSet &c, uint32_t dt_ms);
// Lay the playing frame of every clip of `layer` over the canvas (8.8 RGB, cw x ch), scaled by the layer fade. The
// frames are the layer's sheet, drawn through its offset now (from `v`; bilinear for a fractional one).
void clips_draw_layer(const Scene &s, const ClipSet &c, const Values &v, int layer, uint32_t lvis, uint16_t *canvas);

}  // namespace lp
