// LPS2 reader. Layout: docs/format.md. No platform headers; inflate is pluggable.
#pragma once
#include <stddef.h>
#include <stdint.h>

#include <string>
#include <vector>

#include "lp_values.h"

namespace lp {

// Inflate a zlib stream (RFC1950) of `n` bytes into exactly `dst_len` bytes. Host: zlib,
// firmware: ROM tinfl. Returns false on error.
typedef bool (*InflateFn)(const uint8_t *src, size_t n, uint8_t *dst, size_t dst_len);
void set_inflate(InflateFn fn);
bool inflate_bytes(const uint8_t *src, size_t n, uint8_t *dst, size_t dst_len);  // through the installed function

enum : uint8_t {
  TAG_VALS = 1, TAG_COND = 2, TAG_LAYR = 3, TAG_MAPS = 4, TAG_FX = 5, TAG_MODS = 6, TAG_OBJS = 7, TAG_PART = 8,
  TAG_SCEN = 9, TAG_EVNT = 10, TAG_CLIP = 11,
};

enum : uint16_t { NO_COND = 0xFFFF };

static const size_t HEADER_SIZE = 20;
static const uint32_t MAX_RAW_SIZE = 1u << 20;  // refuse bigger inflated bodies

// Caps on what a file may ask for (docs/format.md "Limits"): a file over one is refused with an error, before
// the player allocates anything for it. The canvas cap is what a MAPS record can hold (65535-byte record).
static const int MAX_MARGIN = 8;
static const uint32_t MAX_CANVAS_PX = 16382;
enum : int {
  MAX_LAYERS = 64, MAX_TINTS = 64, MAX_BRIGHTS = 16, MAX_MODS = 64, MAX_SPRITES = 128, MAX_GROUPS = 32,
  MAX_OBJS = 128, MAX_LINES = 64, MAX_PSRCS = 32, MAX_SURFS = 16, MAX_CONDS = 1024,
};
static const uint32_t MAX_POINTS = 4096;  // ByValue points of all params together
static const uint32_t MAX_MOD_PIXELS = 65536;  // targeted pixels of all modifiers together
static const int LINE_SLACK = 16;  // line anchors are clamped to the canvas plus this many pixels around it

struct MapState {
  uint16_t cond;
  uint16_t fade_ms;
  std::vector<uint8_t> rgba;  // the layer's sheet, sw x sh x 4
};

// A layer is a sheet of sw x sh pixels whose top-left pixel sits at canvas (ox, oy), shifted by (dx, dy):
// sheet pixel (sx, sy) shows at canvas (ox + dx + sx, oy + dy + sy). Everything of the layer (map states,
// modifier targets, objects, lines, particles, surfaces, clips) is in sheet coordinates.
struct Layer {
  int16_t z;
  uint16_t cond;
  uint16_t fade_ms = 1000;  // fade in/out when `cond` changes
  Param dy;                 // vertical pixel offset (q8)
  Param dx;                 // horizontal pixel offset (q8)
  uint16_t sw = 0, sh = 0;  // the sheet (the parser sets the canvas when the record has none)
  int16_t ox = 0, oy = 0;   // canvas position of the sheet's top-left pixel
  int32_t xpad = 0;         // set at load: the most px a sideways sway of the layer moves a pixel (+1), at most sw
  std::vector<MapState> states;
};

// The layer's offset now: canvas position of sheet pixel (0, 0), q8. Summed in 64 bits and clamped to
// +-(32767 + 16382) px: far beyond any canvas, and every later sum stays in range.
inline void layer_offset(const Layer &l, const Values &v, int32_t &x, int32_t &y) {
  const int64_t LIM = (int64_t) (32767 + 16382) * 256;
  int64_t a = (int64_t) l.ox * 256 + eval_param(l.dx, v), b = (int64_t) l.oy * 256 + eval_param(l.dy, v);
  x = (int32_t) (a < -LIM ? -LIM : a > LIM ? LIM : a);
  y = (int32_t) (b < -LIM ? -LIM : b > LIM ? LIM : b);
}

// A translucent colour veil at z: acts on the layers below it only.
struct Tint {
  int16_t z = 0;
  uint16_t cond = NO_COND, fade_ms = 1000;
  uint8_t rgba[4] = {0, 0, 0, 0};
};

enum : uint8_t { MOD_FLICKER = 1, MOD_BLINK = 2, MOD_WAVE = 3, MOD_SWAY = 4, MOD_GLOW = 5 };
enum : int { MAX_FLICKER_COLOURS = 8, MAX_GLOW_RADIUS = 4 };

// A pixel modifier on a layer. `px` = the targeted sheet pixel indices (y * sw + x), sorted, unique
// (list, rect and mask targets are all resolved to this at load). Params by kind (docs/format.md):
// flicker p[0] strength (mode 0), p[1] period_ms; blink p[0] on_ms, p[1] off_ms, p[2] jitter;
// wave p[0] speed px/s, p[1] width px, p[2] strength (mode 0); sway p[0] amp px, p[1] period_ms;
// glow p[0] strength.
struct Mod {
  uint8_t kind = 0, layer = 0;
  std::vector<uint32_t> px;
  Param p[3];
  uint8_t mode = 0;    // flicker/wave: 0 strength, 1 colour(s)
  uint8_t dir = 0;     // wave: 0 right, 1 left, 2 down, 3 up
  uint8_t radius = 1;  // glow
  uint8_t axis = 0;    // sway: 0 along x, 1 along y
  uint8_t ncol = 0;    // flicker colours (rgba each) or wave colour (1)
  uint8_t col[MAX_FLICKER_COLOURS * 4] = {0};
};

// --- objects (OBJS, docs/format.md) ---
struct Sprite {
  uint8_t w = 0, h = 0, nph = 0;
  uint16_t phase_ms = 200;
  std::vector<uint8_t> rgba;  // nph * w * h * 4
};

struct Group { Param max, min; };  // min: constant 0 unless the record carries one

struct Variant { uint8_t kind = 0, spr = 0, rgba[4] = {255, 255, 255, 255}; };  // kind 0 sprite, 1 tint

struct Pt2 { int32_t x = 0, y = 0; };  // canvas coordinates, q8

enum : uint8_t { B_NONE = 0, B_STILL = 1, B_PASS = 2, B_HOVER = 3 };
enum : uint8_t { MOTION_SMOOTH = 0, MOTION_SNAP = 1, MOTION_TRAIL = 2 };
enum : uint8_t { BLEND_NORMAL = 0, BLEND_LIGHT = 1, BLEND_SHADE = 2 };
enum : uint8_t { FOLLOW_NONE = 0, FOLLOW_ATTACH = 1, FOLLOW_LINK = 2 };
enum : uint8_t { NO_IDX = 0xFF };
enum : int { MAX_ALIVE = 32 };

struct Obj {
  uint8_t spr = 0, layer = 0, motion = 0, blend = 0, group = NO_IDX, group2 = NO_IDX, max_alive = 1;
  uint8_t follow = NO_IDX, follow_mode = FOLLOW_NONE;
  uint16_t cond = NO_COND, fade_ms = 1000;
  int32_t dx = 0, dy = 0;  // attach offset (q8 px)
  std::vector<Variant> variants;
  uint8_t behav = B_NONE;  // B_NONE: unknown behaviour kind (counted warning), never spawns
  bool dir_any = false, flip = false, flip_y = false;  // flip_y: mirrored vertically while crossing upwards
  bool speed_spawn = false;  // Pass: the speed is read once at spawn (flag bit 2), not every step
  Param speed, pause, dwell, leave, away;
  std::vector<Pt2> pts;
};

struct Anchor { uint8_t kind = 0, obj = 0; int32_t x = 0, y = 0; };  // 0 fixed point, 1 object + offset
struct Line { uint8_t layer = 0; Anchor a, b; uint8_t rgba[4] = {0, 0, 0, 0}; };

// --- particles (PART, docs/format.md) ---
enum : int { MAX_PART_ALIVE = 64, MAX_PLANES = 8, MAX_PART_COLOURS = 8, MAX_LYING = 255, LYING_SLACK = 8 };
static const uint32_t MAX_WARMUP_MS = 600000;  // longer warmups are clamped (10 min)
static const uint32_t DEFAULT_WARMUP_STEP_MS = 250;  // warmup steps this coarse unless the scene says otherwise
static const uint32_t MAX_WARMUP_STEP_MS = 2000;    // a step of the scene's own choice is clamped to 1..2000
enum : uint8_t { AREA_CANVAS = 0, AREA_RECT = 1, AREA_ATTACH = 2 };

// A surface: the cells of a sheet where particles of a plane may lie, and how many lie at once. It is the size of the
// sheet of every plane that uses it (default: the canvas).
struct Surface {
  uint16_t max_lying = 1;
  uint16_t w = 0, h = 0;      // its sheet
  std::vector<uint8_t> bits;  // bitset over w x h, row-major, LSB first
  bool at(int x, int y) const {
    if (x < 0 || y < 0 || x >= w || y >= h) return false;
    size_t i = (size_t) y * w + x;
    return bits[i >> 3] >> (i & 7) & 1;
  }
};

// One depth plane of a source: its layer, share of the particles, size / speed / brightness multipliers
// (q8) and the surface its particles lie on (NO_IDX: none, they fall out of the canvas).
struct Plane {
  uint8_t layer = 0, surface = NO_IDX, scatter = 0;  // scatter: land on a random cell of the spawn column
  uint16_t share = 1;
  int32_t size = 256, speed = 256, bright = 256;
};

struct PSrc {
  uint8_t area = AREA_CANVAS, blend = BLEND_NORMAL, motion = MOTION_SMOOTH, max_alive = 1;
  uint8_t axis = 0;  // 0 vertical (velocity along y, drift along x), 1 horizontal (velocity along x, drift along y)
  uint8_t follow = NO_IDX, relaunch_vi = NO_IDX, ncol = 0;
  uint16_t cond = NO_COND, melt_ms = 600, rx = 0, ry = 0, rw = 0, rh = 0;
  int32_t dx = 0, dy = 0, relaunch_thr = 0;
  uint8_t col[MAX_PART_COLOURS * 4] = {0};
  Param rate, velocity, drift, wobble, life, lie_ms;
  Param fade_in;           // ms a new particle takes to ramp from 0 to full (0 = at once)
  Param rvel;              // relaunch velocity (px/s along the motion); used when has_rvel, else `velocity`
  bool has_rvel = false;
  std::vector<Plane> planes;
  uint32_t share_total = 0;
};

// --- events (EVNT, docs/format.md): raise a variable to a value and let it fall back ---
enum : int { MAX_EVENTS = 64 };
static const uint32_t MAX_EVENT_MS = 86400000;  // every duration in an event record is at most a day
struct Event {
  uint16_t cond = NO_COND;
  uint8_t var = 0;
  int32_t to = 0;  // q8
  uint32_t every_lo = 0, every_hi = 0, rise_ms = 0, hold_lo = 0, hold_hi = 0, fall_ms = 0;
  uint32_t chance = 65536;  // per scheduled firing, 65536 = 1.0
  bool from_end = false;    // the next interval counts from the end of a firing, not its start
  bool in_turn = false;     // the first event of a group: its members fire in record order, not from the bag
  uint8_t group = 0xFF;     // events of one group share the first one's schedule (0xFF: none)
  uint8_t weight = 1;       // a group member's share of the firings
  uint8_t no_repeat = 0;    // the first event of a group: never pick one of the last this many (0..2) if another may fire
};

// --- clips (CLIP, docs/format.md): RGBA frames on a layer, delta + zlib inside the record ---
enum : int { MAX_CLIPS = 16 };
enum : uint8_t { CLIP_LOOP = 0, CLIP_ONCE = 1, CLIP_EVERY = 2 };
static const uint32_t MAX_CLIP_BYTES = 1u << 20;  // one unpacked clip
struct Clip {
  uint8_t layer = 0, mode = CLIP_LOOP;
  uint16_t cond = NO_COND, frame_ms = 100, nframes = 0;
  uint32_t every_lo = 0, every_hi = 0, usize = 0;  // usize: nframes * sheet * 4 bytes unpacked (the layer's sheet)
  std::vector<uint8_t> z;                           // the zlib stream of the delta-coded frames
};

struct Scene {
  int w = 0, h = 0, margin = 2;
  uint32_t seed = 0;
  std::vector<Layer> layers;
  std::vector<std::string> vals;  // VALS: value names, index = id
  std::vector<Lit> lits;          // COND literals
  std::vector<Cond> conds;        // COND conditions, id = index
  std::vector<Tint> tints;
  std::vector<Param> brights;     // scene brightness params (steps, q8), summed
  std::vector<Mod> mods;          // pixel modifiers, file order = record index
  std::vector<Sprite> sprites;
  std::vector<Group> groups;
  std::vector<Obj> objs;
  std::vector<Line> lines;
  std::vector<Surface> surfs;
  std::vector<PSrc> psrcs;
  std::vector<Var> vars;          // EVNT variables, index = id
  std::vector<Event> events;
  std::vector<Clip> clips;
  uint32_t max_clip_bytes = 0;  // the largest unpacked clip: the player's one clip buffer
  uint32_t warmup_ms = 0;  // SCEN: the core steps the scene this long before the first frame
  uint32_t warmup_step_ms = DEFAULT_WARMUP_STEP_MS;  // SCEN kind 2: the size of those steps
  uint32_t mod_px = 0;    // targeted pixels of all modifiers (capped at MAX_MOD_PIXELS)
  uint32_t points = 0;    // ByValue points of all params (capped at MAX_POINTS)
  unsigned warnings = 0;  // skipped: unknown record kinds, section tags, target / variant / anchor kinds
  int cw() const { return w + 2 * margin; }
  int ch() const { return h + 2 * margin; }
  // the layer's sheet is the canvas at (0, 0) and it does not move sideways (it may move vertically)
  bool canvas_sheet(const Layer &l) const {
    return l.sw == cw() && l.sh == ch() && !l.ox && !l.oy && l.dx.kind == 0 && !l.dx.c;
  }
};

// Visit every param of the scene (S may be const): the one list used for checks and fade slots.
template <class S, class F>
void for_each_param(S &s, F f) {
  for (auto &l : s.layers) f(l.dy);
  for (auto &b : s.brights) f(b);
  for (auto &m : s.mods)
    for (auto &p : m.p) f(p);
  for (auto &g : s.groups) {
    f(g.max);
    f(g.min);
  }
  for (auto &o : s.objs)
    for (auto *p : {&o.speed, &o.pause, &o.dwell, &o.leave, &o.away}) f(*p);
  for (auto &o : s.psrcs)
    for (auto *p : {&o.rate, &o.velocity, &o.drift, &o.wobble, &o.life, &o.lie_ms, &o.fade_in, &o.rvel}) f(*p);
  for (auto &l : s.layers) f(l.dx);  // last: the fade slots of older params keep their numbers
}

// Parse a whole file. On failure returns false and fills `err`.
bool parse_scene(const uint8_t *data, size_t len, Scene &out, std::string &err);

}  // namespace lp
