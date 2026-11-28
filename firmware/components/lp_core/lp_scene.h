// Player: scene state, step(), render(). Integer math on the render path; no allocation after load
// (set_value and step allocate nothing; render only the first time the frame buffer is sized).
#pragma once
#include <stddef.h>
#include <stdint.h>

#include <algorithm>
#include <string>
#include <utility>
#include <vector>

#include "lp_clips.h"
#include "lp_events.h"
#include "lp_format.h"
#include "lp_mix.h"
#include "lp_mods.h"
#include "lp_objects.h"
#include "lp_particles.h"
#include "lp_rng.h"
#include "lp_values.h"

namespace lp {

struct Frame {
  int w = 0, h = 0;
  std::vector<uint16_t> px;  // w*h*3, 8.8 linear
  int32_t level_shift_q8 = 0;  // scene brightness: steps * 256
};

class Player {
 public:
  bool load(const uint8_t *data, size_t len, std::string &err);
  // load a scene parsed with parse_scene (the firmware parses first to check what it needs in memory)
  void load_scene(Scene &&s);
  // What load_scene and the first render will allocate for a parsed scene (the parsed Scene itself is already
  // allocated): `total` bytes in all, `block` the largest single buffer. Computed without allocating them.
  struct Needed { size_t total = 0, block = 0; };
  static Needed needed(const Scene &s);
  // Keys the scene does not name (VALS) are ignored and counted (ignored_sets()); no allocation.
  void set_value(const char *k, const char *v);
  void set_value(const std::string &k, const std::string &v) { set_value(k.c_str(), v.c_str()); }
  void clear_value(const char *k);
  void clear_value(const std::string &k) { clear_value(k.c_str()); }
  void step(uint32_t dt_ms);
  void render(Frame &out);  // the visible W x H (middle of the canvas)
  uint32_t seed() const { return seed_; }
  // Per-pixel modifier streams are drawn from the seed at the first frame after load or reseed.
  void reseed(uint32_t s) { seed_ = s; mods_ready_ = false; }

  // false until the first step or render after load / reseed, which runs the warmup (a slow call: the firmware
  // keeps it out of its frame time; the tick, when set, is called after each warmup step, e.g. to feed a watchdog)
  bool ready() const { return mods_ready_; }
  void set_warm_tick(void (*tick)()) { tick_ = tick; }

  uint32_t time_ms() const { return time_ms_; }
  uint32_t cache_rebuilds() const { return rebuilds_; }
  unsigned warnings() const { return scene_.warnings; }
  size_t object_count() const { return objs_.size(); }
  unsigned object_alive(size_t i) const { return objs_alive(objs_[i]); }
  const PartRT &parts() const { return parts_; }
  const Scene &scene() const { return scene_; }
  int var_count() const { return vals_.var_count(); }
  int32_t var_q8(int i) const { return vals_.var(i); }
  unsigned ignored_sets() const { return vals_.ignored(); }
  void set_cache_enabled(bool on) { cache_on_ = on; }
  // Crosstalk compensation of the visible LEDs (off by default; docs/format.md). near / refl q8.
  void set_crosstalk(bool on, int near_q8, int refl_q8) {
    xt_on_ = on;
    xt_near_ = std::max(0, std::min(near_q8, 1024));
    xt_refl_ = std::max(0, std::min(refl_q8, 1024));
  }
  uint32_t clip_mem() const { return clips_.mem(); }  // bytes of the unpacked clip that plays, 0 when none
  uint32_t clip_capacity() const { return clips_.capacity(); }  // the clip buffer: the largest clip, 0 without clips

 private:
  struct LayerRT {
    uint32_t vis = 0;                 // layer fade (0..65536)
    uint32_t w[MAX_STATES] = {0};     // state weights (0..65536), sum <= 65536
  };
  struct Item { uint8_t kind; uint16_t idx; };  // kind 0 layer, 1 tint, 2 glow (idx = modifier)
  // The stack is split into segments: a run of adjacent static items (layers without modifiers, tints)
  // is folded once into a per-pixel affine map out = below * K + B (cached until something changes);
  // a layer with modifiers and a glow are drawn every frame.
  struct Run { size_t first, last; std::vector<uint32_t> K; std::vector<uint16_t> B; };  // items [first, last)
  struct Seg { uint8_t kind; uint16_t idx; };  // kind 0 run (runs_[idx]), 1 dynamic layer, 2 glow (mod idx)

  // the stack order and its segments (no pixel buffers): shared by load_scene and needed(), sized exactly
  struct Stack {
    std::vector<Item> items;
    std::vector<std::vector<uint16_t>> lmods;
    std::vector<char> lobj;
    std::vector<char> lsheet;  // per layer: composed through the sheet buffer (else the row path)
    std::vector<Seg> plan;
    std::vector<std::pair<size_t, size_t>> runs;  // items [first, last) of each static run
    size_t sheet_px = 0;  // the sheet buffer: the most a sheet-path layer needs, min(sh, ch + 1) x sheet_cols()
    size_t row_w = 0;     // the widest row a modifier works on (the canvas or a buffered sheet row): sway scratch
  };
  static void plan_stack(const Scene &s, Stack &st);

  void ensure();
  void rebuild_runs();
  void compose();
  void mix_row(const Layer &l, const LayerRT &r, int y, int32_t dy, uint64_t *A, uint64_t *S) const;
  // The sheet path: the sheet rows under the canvas window (with the layer's modifiers applied) into the sheet
  // buffer, then a canvas row resampled from it (bilinear by the offset).
  void fill_sheet(size_t li, int32_t offx, int32_t offy, bool mods);
  // the sheet columns a sheet-path layer buffers: the window's cw + 1 plus its sway pad either side, at most sw
  static int sheet_cols(const Scene &s, const Layer &l) {
    return (int) std::min<int64_t>(l.sw, (int64_t) s.cw() + 1 + 2 * (int64_t) l.xpad);
  }
  void sheet_row(size_t li, int32_t offx, int32_t offy, int y, uint64_t *A, uint64_t *S) const;
  // canvas row y of layer li (either path) as premultiplied sums; layer_begin before the first row
  void layer_begin(size_t li, int32_t offx, int32_t offy, bool mods);
  void layer_row(size_t li, int32_t offx, int32_t offy, int y, bool mods, uint64_t *A, uint64_t *S);
  int active_state(const Layer &l) const;

  Scene scene_;
  uint32_t seed_ = 0;
  uint32_t time_ms_ = 0;
  Values vals_;
  uint32_t mask_ = 0;
  uint32_t lit_vars_ = 0;  // the variables that literals read: a move of one recomputes the mask
  bool vals_dirty_ = true, inited_ = false;
  std::vector<LayerRT> rt_;
  std::vector<uint32_t> tvis_;
  std::vector<Item> items_;       // bottom to top
  std::vector<Run> runs_;
  std::vector<Seg> plan_;
  std::vector<std::vector<uint16_t>> lmods_;  // per layer: its non-glow modifiers
  std::vector<ModRT> mrt_;
  std::vector<ObjRT> objs_;
  std::vector<EvRT> evs_;
  PartRT parts_;
  std::vector<char> lobj_;  // per layer: it holds objects or lines (dynamic)
  std::vector<char> lsheet_;  // per layer: composed through the sheet buffer
  std::vector<uint64_t> shA_, shS_;  // the sheet buffer: sums of rows [sh_lo_, sh_hi_) x columns [sh_c0_, sh_c1_)
  int sh_lo_ = 0, sh_hi_ = 0, sh_c0_ = 0, sh_c1_ = 0;
  std::vector<uint64_t> rowA_, rowS_, rowT_;  // one row of a layer: alpha, colour sums, sway scratch
  bool mods_ready_ = false, has_dyn_ = false;
  void (*tick_)() = nullptr;
  std::vector<uint16_t> canvas_;  // composed stack, (W+2m)x(H+2m)x3
  ClipSet clips_;
  XtalkScratch xt_;
  bool xt_on_ = false;
  int xt_near_ = 0, xt_refl_ = 0;
  // what a cached (static-run) layer's params read: variables, fade slots, plain values
  uint32_t cdep_vars_ = 0;
  uint64_t cdep_fades_ = 0;
  bool cdep_vals_ = false;
  bool dirty_ = true;
  bool cache_on_ = true;
  uint32_t rebuilds_ = 0;
};

}  // namespace lp
