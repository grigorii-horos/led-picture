// Animation library + player for an LED picture (grid, strip and layout from device_config.h).
//
// Library: the raw flash partition "frames" (partitions.csv), memory-mapped (read-only).
//   [0, 8 KB)  directory: magic "LDIR", count, entries {name[32], offset, size}; a copy in RAM
//   [8 KB, …)  animation blobs (compiled by led-picture/led.py from .led files)
// Uploads are written into the free space after the blobs, a removal moves the later blobs
// down in flash, the directory sector is written last.
//
// Blob "LDA4" (little endian), all colours are raw LED bytes (no gamma):
//   AnimHdr | FrameRec x frames | SegRec x segments | OvRec x overlays |
//   uint32 raw size | pixels
// pixels: frames x STRIDE bytes, a frame = N alpha bytes + N x RGB (row-major from
// the top-left). Base frames have alpha 255; overlay frames use it for transparency.
// Unless hdr.flags & FLAG_RAW, the pixels are stored as byte-wise differences from the
// previous frame (mod 256), zlib-compressed, and unpacked into PSRAM on play() with the
// inflater in the ESP32-S3 ROM (owner 2026-11-17: the raw library filled up at 13
// animations; ~7x smaller).
//
// Model (owner 2026-11-17: more life than a fixed loop):
// - layers: every segment belongs to a layer (SegRec.flags & 15, LD13; bit 7 = the layer's
//   start segment). Layer 0 is the base (opaque); layers 1..7 are always-running
//   sprites with transparency drawn over it (e.g. a balloon that drifts while the
//   clouds behind it keep moving), each with its own segment graph.
// - base: segments = frame ranges; after the last frame of a segment the next one is
//   picked by weight from its "next" list (empty = stay on the last frame). Frame
//   properties describe how a frame is entered (fade/transition) and how long it stays
//   (hold +- jitter); bri = 5-bit level offset from the HA level.
// - overlays: short sprites with transparency drawn over the base while it keeps going
//   (their frames' bri raises the hardware level too, e.g. lightning);
//   each has its own random timer (min..max s), weighted variants (no variant twice in a
//   row), a group (at most one active overlay per group, 0 = no group) and an optional
//   mask of segments it may start in (any layer: bit s = segment s is playing). Up to MAX_ACTIVE run at once. An overlay
//   fades in from transparent with its first frame's fade and fades out the same way.
// The same player runs in led-picture/emulator.html (JavaScript) for checks without the
// board: keep both in step.
//
// Player: 25 fps from the "Picture" effect. Base frames mix (linear, or Catmull-Rom "smooth"
// across 4 frames; fade 0 = at once); switching animations crossfades from the old one's last
// frame (switch_*, only the new one runs); overlays
// cross-fade (linear, or in-out for in-out/spline). Colours are mixed in 16-bit and
// rounded to 8 bits (no dithering); a level change between base frames is blended through the
// colours (hardware level = max of both).
#pragma once
#include <vector>
#include <deque>
#include <string>
#include <cstring>
#include <cstdint>
#include <cmath>
#include <algorithm>
#include "esp_partition.h"
#include "esp_heap_caps.h"
#include "esp_random.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/queue.h"
#include "freertos/semphr.h"
#include "esphome/core/log.h"
#include "esphome/core/hal.h"
#include "esphome/core/application.h"
#include "esphome/components/light/addressable_light.h"
#include "miniz.h"  // esp_rom: tinfl_decompress lives in the chip ROM
#include <mutex>
#include <map>
#include <functional>
#include "esphome/components/web_server_base/web_server_base.h"

namespace led_player {

static const char *const TAG = "led_player";
// the device (grid, LED order, buffer, brightness scale): device_config.h written by tools/build.py
#ifndef LP_W
#error "include the generated device_config.h before player.h (tools/build.py does)"
#endif
static const int W = LP_W, H = LP_H, N = LP_N, STRIDE = N * 4;
static const uint32_t DIR_MAGIC = 0x5249444C;   // "LDIR"
static const uint32_t ANIM_MAGIC = 0x3631444C;  // "LD16": + w, h (the grid it was made for); LD15: + @level (brightness shifts); LD14: + @begin (where each layer starts); 12 layers, clips, counters, values, variants
static const size_t DIR_SIZE = 8192;
static const int NAME_LEN = 32;
static const int MAX_CNT = 8;
static const int MAX_NEXT = 16, MAX_VAR = 4, MAX_ACTIVE = 4, MAX_OV = 32, MAX_LAYERS = 12;   // LD13: 12 (was 8)
static const uint16_t FLAG_RAW = 1;

#pragma pack(push, 1)
struct Entry {
  char name[NAME_LEN];
  uint32_t offset;  // from the start of the data area (DIR_SIZE)
  uint32_t size;
};
struct Dir {
  uint32_t magic;
  uint32_t count;
};
// LD11 values (owner 2026-11-18): conditions on key=value pairs set from HA or over HTTP
// (season=winter, time=night, precip=rain, wind=9.5, wash=true ...). The animation keeps a
// table of literals ("season=winter|autumn", "wind>8", "wash" = "wash=true"); the board
// evaluates them when the values change into a bit mask. A condition = up to 4 alternatives
// (OR), each "these literals true and those false" (AND); n = 0 = always true.
static const int COND_OR = 4, MAX_FLAGS = 32, FLAG_LEN = 32, MAX_CNT_REC = 16, MAX_LEVEL = 4;
struct Cond {
  uint8_t n, pad[3];
  uint32_t set[COND_OR], clr[COND_OR];  // bits = this animation's flag table
};
struct LayerRec {
  int8_t z;            // drawing order (low first); the file order unless set
  uint8_t nspeed;
  uint16_t sync;       // front plane: frame (base frame + sync - 1); 0 = an ordinary layer
  Cond cond;           // shown while true (fades in / out over 1 s)
  uint16_t speed_pct[2];  // clip speed (% of normal), the first alternative whose cond holds
  Cond speed_cond[2];
  // LD14 @begin (owner 2026-11-19): where the layer starts in its start segment - kind 0 =
  // default, 1 = lo..hi % of it (frames or clip time), 2 = frames lo..hi (1 = its first)
  uint8_t begin_kind, pad5;
  uint16_t begin_lo, begin_hi, pad6;
};
struct LevelRec {      // LD15 @level: a brightness shift of the whole scene, in scale steps
  int8_t shift;
  uint8_t pad[3];
  Cond cond;           // the shifts of all the records that hold add up
};
struct CntRec {        // a counter's limits under a condition; the first one that holds wins
  uint8_t idx, min, max, pad;
  Cond cond;
};
// LD12 variants (owner 2026-11-18): a layer (0 = the base) shows other pictures under other
// values without leaving its place in time - frame f of the layer is shown as f + foff, clip c
// as c + coff, while cond holds (the first VarDef of the layer that holds; none -> its own
// frames). A switch crossfades over 1.5 s at the same moment.
struct VarDef {
  uint8_t layer, coff;
  uint16_t foff;
  Cond cond;
};
struct AnimHdr {
  uint32_t magic;
  uint16_t frames;
  uint8_t ease;      // 0 linear, 1 in-out, 2 spline
  uint8_t segments;  // >= 1
  uint8_t overlays;
  uint8_t start;     // first segment
  uint16_t flags;
  uint8_t sprites, clips, w, h;     // LD16: the grid the animation was made for
  uint32_t sprite_bytes;  // RGBA bytes of all sprites, after the frames in the pixel stream
  // counters (LDA7): how many marked objects may be on screen at once; their limits come
  // from cnt[] (per condition, LD10). Front planes (LDA8) and z / when / speed: layers[].
  uint8_t counters, cnt_recs, nflags, nvars;   // nvars: VarDefs after the overlays (LD12)
  LayerRec layers[MAX_LAYERS];
  CntRec cnt[MAX_CNT_REC];
  char lits[MAX_FLAGS][FLAG_LEN];   // literal texts, see above
  uint8_t nlevels, padl[3];         // LD15: brightness shifts by the values (day +1, night -1, ...)
  LevelRec lvl[MAX_LEVEL];
};
// sprites (2026-11-18): a small picture with phases, moved by a clip instead of hundreds of
// frames. Pixels: phase-major, row-major, 4 bytes R G B A.
struct SpriteRec {
  uint8_t w, h, phases, pad;
  uint32_t offset;  // into the sprite area
};
struct ClipPt {
  uint32_t t;    // ms from the clip start
  int16_t x, y;  // top-left of the sprite, 1/64 px
};
struct ClipWob {
  uint8_t axis, pad;  // 0 = x, 1 = y
  int16_t amp;        // 1/64 px
  uint16_t period;    // ms
  uint16_t phase;     // 1/65536 of a period
};
static const int CLIP_PTS = 8, CLIP_WOB = 4;
static const uint8_t CLIP_SNAP = 1, CLIP_FLIP = 2, CLIP_INOUT = 4, CLIP_TRAIL = 8;   // TRAIL: 2026-11-22
struct ClipRec {
  uint8_t sprite, flags, pad0, npts;  // (LDA5 had a per-clip mask here; masks are per layer now)
  uint16_t phase_ms;
  uint8_t nwob, pad;
  ClipPt pts[CLIP_PTS];
  ClipWob wob[CLIP_WOB];
  uint16_t fade_in, fade_out;  // LDA9: ms, the sprite fades in after the start / out before the end
};
static const uint8_t SEG_CLIP = 0x40;   // SegRec.flags: the segment is a clip (first = clip index)
static const uint8_t VAR_CLIP = 1;      // VarRec.pad: the variant is a clip (first = clip index)
struct FrameRec {
  uint16_t hold, jitter, fade;  // ms
  uint8_t trans;
  int8_t bri;
};
struct NextRec {
  uint8_t seg, weight;
};
struct SegRec {
  uint16_t first, last;
  uint8_t n_next, flags;  // flags: layer (bits 0-3), 0x40 clip, bit 7 = start segment of its layer
  uint8_t cnt, pad;       // counters this segment adds to while it plays (bit c = counter c)
  NextRec next[MAX_NEXT];
  Cond cond;              // LD10: may be chosen only while true
};
struct VarRec {
  uint16_t first, last;
  uint8_t weight, pad;
};
struct OvRec {
  uint8_t n_var, group;
  uint16_t min_s, max_s;
  uint32_t seg_mask;  // bit s = may start while base segment s plays; 0 = always
  VarRec var[MAX_VAR];
  uint8_t pad0, cnt, pad[2];  // LDA7: counters it adds to
  Cond cond;                  // LD10: may start only while true
};
#pragma pack(pop)
// the blob layout is written by led-picture/led.py: keep the two in step
static_assert(sizeof(AnimHdr) == 3340, "AnimHdr: led.py packs 3340 bytes");
static_assert(sizeof(SegRec) == 76, "SegRec: led.py packs 76 bytes");
static_assert(sizeof(OvRec) == 74, "OvRec: led.py packs 74 bytes");
static_assert(sizeof(VarDef) == 40, "VarDef: led.py packs 40 bytes");

static const int MAX_ENTRIES = (DIR_SIZE - sizeof(Dir)) / sizeof(Entry);

enum Ease { LINEAR = 0, INOUT = 1, SPLINE = 2 };
// frames only mix (fade N ms, 0 = at once); dip / wipe / slide / dissolve dropped 2026-11-21
// (owner: a short list we use). CUT stays for blobs compiled before: fade 0, any other code = fade.
enum Trans { FADE = 0, CUT = 1 };

// ---------------------------------------------------------------- library

// 2026-11-26 (owner: more frames): no PSRAM mirror of the partition any more. The directory
// (8 KB) is kept in RAM; the animations are read straight from flash through a memory map
// (esp_partition_mmap, the flash cache), uploads are written straight into the partition.
// So the PSRAM is all for unpacked frames (6 MB instead of 3 MB next to a 2 MB mirror).
// Writing flash invalidates the cache of the written range (esp_flash), the map stays valid.
static uint8_t *lib = nullptr;              // the directory sector, in RAM
static const uint8_t *lib_map = nullptr;    // the whole partition, read-only, memory-mapped
static esp_partition_mmap_handle_t lib_map_h;
static size_t lib_cap = 0;
static size_t stage_size = 0, stage_at = 0; // the upload being written: size, partition offset
static bool stage_ok = false;
static char stage_name[NAME_LEN] = {0};
// result of the last upload for led-picture/led.py: "<seq> <name>: ok, <free> KB free" or an error
static std::string last_status;
static uint32_t upload_seq = 0;
static const size_t SECTOR = 4096;

// fixed PSRAM buffer for unpacked frames: LP_PIX_CAP (profile buffer.pix_cap_mb, 6 MB = ~11000
// frames of 13 x 11; led.py checks the same number); allocated once at boot (re-allocating fragmented PSRAM, 2026-11-17)
static const size_t PIX_CAP = LP_PIX_CAP;
static uint8_t *pix_buf_ = nullptr;
static size_t pix_cap_ = 0;
inline void pix_buf_alloc() {
  if (pix_buf_ == nullptr) {
    pix_buf_ = (uint8_t *) heap_caps_malloc(PIX_CAP, MALLOC_CAP_SPIRAM);
    pix_cap_ = pix_buf_ ? PIX_CAP : 0;
    if (pix_buf_ == nullptr)
      ESP_LOGE(TAG, "PSRAM: no %u bytes for the frame buffer", (unsigned) PIX_CAP);
    ESP_LOGI(TAG, "PSRAM free after the frame buffer: %u KB (largest block %u KB)",
             (unsigned) (heap_caps_get_free_size(MALLOC_CAP_SPIRAM) / 1024),
             (unsigned) (heap_caps_get_largest_free_block(MALLOC_CAP_SPIRAM) / 1024));
  }
}

inline const esp_partition_t *partition() {
  return esp_partition_find_first(ESP_PARTITION_TYPE_DATA, (esp_partition_subtype_t) 0x40, "frames");
}
inline Dir *dir() { return (Dir *) lib; }
inline Entry *entries() { return (Entry *) (lib + sizeof(Dir)); }
inline const uint8_t *data_area() { return lib_map + DIR_SIZE; }

inline size_t used_size() {
  size_t end = 0;
  for (uint32_t i = 0; i < dir()->count; i++)
    end = std::max<size_t>(end, (size_t) entries()[i].offset + entries()[i].size);
  return DIR_SIZE + end;
}

inline void dir_reset() {
  memset(lib, 0, DIR_SIZE);
  dir()->magic = DIR_MAGIC;
}

inline bool init() {
  if (lib != nullptr)
    return true;
  const esp_partition_t *p = partition();
  if (p == nullptr) {
    ESP_LOGE(TAG, "No 'frames' partition");
    return false;
  }
  lib_cap = p->size;
  pix_buf_alloc();
  const void *m = nullptr;
  if (esp_partition_mmap(p, 0, lib_cap, ESP_PARTITION_MMAP_DATA, &m, &lib_map_h) != ESP_OK) {
    ESP_LOGE(TAG, "Can't map the 'frames' partition");
    return false;
  }
  lib_map = (const uint8_t *) m;
  lib = (uint8_t *) heap_caps_malloc(DIR_SIZE, MALLOC_CAP_SPIRAM);
  if (lib == nullptr) {
    ESP_LOGE(TAG, "No memory for the library directory");
    return false;
  }
  memcpy(lib, lib_map, DIR_SIZE);
  if (dir()->magic != DIR_MAGIC || dir()->count > (uint32_t) MAX_ENTRIES) {
    ESP_LOGI(TAG, "Library empty");
    dir_reset();
    return true;
  }
  size_t used = used_size();
  if (used > lib_cap) {
    ESP_LOGE(TAG, "Library directory broken, starting empty");
    dir_reset();
    return true;
  }
  ESP_LOGI(TAG, "Library: %u animation(s), %u of %u KB", (unsigned) dir()->count,
           (unsigned) (used / 1024), (unsigned) (lib_cap / 1024));
  return true;
}

inline void breathe() {        // long flash work: feed the watchdog, let Wi-Fi run
  esphome::App.feed_wdt();
  vTaskDelay(1);
}

// the directory sector LAST after any data change, so an interrupted change never leaves a
// directory pointing at half-written data
inline bool save_dir() {
  const esp_partition_t *p = partition();
  if (p == nullptr || esp_partition_erase_range(p, 0, DIR_SIZE) != ESP_OK ||
      esp_partition_write(p, 0, lib, DIR_SIZE) != ESP_OK)
    return false;
  esphome::App.feed_wdt();
  ESP_LOGI(TAG, "Library saved: %u animation(s), %u KB", (unsigned) dir()->count,
           (unsigned) (used_size() / 1024));
  return true;
}

// make [from, to) of the partition writable (all 0xFF): the sector holding `from` keeps its
// bytes before `from` (the tail of the last animation), the rest is erased
inline bool clear_from(size_t from, size_t to) {
  const esp_partition_t *p = partition();
  if (p == nullptr)
    return false;
  to = std::min(lib_cap, (to + SECTOR - 1) & ~(SECTOR - 1));
  size_t s = from & ~(SECTOR - 1);
  if (s < from) {                     // a shared sector: rewrite it only if its tail is dirty
    bool clean = true;
    for (size_t k = from; k < s + SECTOR && clean; k++)
      clean = lib_map[k] == 0xFF;
    if (!clean) {
      uint8_t *buf = (uint8_t *) heap_caps_malloc(SECTOR, MALLOC_CAP_INTERNAL);
      if (buf == nullptr)
        return false;
      memcpy(buf, lib_map + s, from - s);
      memset(buf + (from - s), 0xFF, s + SECTOR - from);
      const bool ok = esp_partition_erase_range(p, s, SECTOR) == ESP_OK &&
                      esp_partition_write(p, s, buf, from - s) == ESP_OK;
      heap_caps_free(buf);
      if (!ok)
        return false;
    }
    s += SECTOR;
  }
  for (; s < to; s += 16 * 1024) {
    if (esp_partition_erase_range(p, s, std::min<size_t>(16 * 1024, to - s)) != ESP_OK)
      return false;
    breathe();
  }
  return true;
}

// move [src, end) of the partition down to dst (dst < src), sector by sector through a 4 KB
// buffer: every source byte of a destination sector lies at or after it, so nothing is read
// after it is erased; the bytes after the moved data are left erased (0xFF)
inline bool move_down(size_t dst, size_t src, size_t end) {
  const esp_partition_t *p = partition();
  uint8_t *buf = (uint8_t *) heap_caps_malloc(SECTOR, MALLOC_CAP_INTERNAL);
  if (p == nullptr || buf == nullptr) {
    heap_caps_free(buf);
    return false;
  }
  const size_t shift = src - dst, new_end = end - shift;
  bool ok = true;
  for (size_t s = dst & ~(SECTOR - 1); ok && s < end; s += SECTOR) {
    for (size_t k = 0; k < SECTOR; k++) {
      const size_t a = s + k;
      buf[k] = a < dst ? lib_map[a] : a < new_end ? lib_map[a + shift] : 0xFF;
    }
    ok = esp_partition_erase_range(p, s, SECTOR) == ESP_OK &&
         (s >= new_end || esp_partition_write(p, s, buf, std::min(SECTOR, new_end - s)) == ESP_OK);
    if ((s / SECTOR) % 4 == 3)
      breathe();
  }
  heap_caps_free(buf);
  return ok;
}

inline int find(const std::string &name) {
  for (uint32_t i = 0; i < dir()->count; i++)
    if (strncmp(entries()[i].name, name.c_str(), NAME_LEN) == 0)
      return (int) i;
  return -1;
}

inline void lib_moved();   // the player: the library changed in flash - re-point (player section)

// remove entry i and close the gap in the data area (flash); the directory is saved by the caller.
// data_end: the end of the data to move down, if past the library (an upload not in it yet)
inline bool remove_entry(int i, size_t data_end = 0) {
  const Entry e = entries()[i];
  const size_t end = std::max(used_size(), data_end);
  const size_t a = DIR_SIZE + e.offset;
  const bool ok = a + e.size >= end || move_down(a, a + e.size, end);
  for (uint32_t k = 0; k < dir()->count; k++)
    if (entries()[k].offset > e.offset)
      entries()[k].offset -= e.size;
  memmove(&entries()[i], &entries()[i + 1], (dir()->count - i - 1) * sizeof(Entry));
  dir()->count--;
  lib_moved();   // always: the removed one may be playing, and its flash is reused next
  return ok;
}

inline size_t free_kb() { return lib ? (lib_cap - used_size()) / 1024 : 0; }

inline std::string list() {
  std::string s;
  for (uint32_t i = 0; i < dir()->count; i++) {
    if (!s.empty())
      s += ", ";
    s += std::string(entries()[i].name, strnlen(entries()[i].name, NAME_LEN));
  }
  return s;
}

// options of the HA select "Animation": library names at boot (HA reads the options when
// it connects, so new animations show up after a restart - owner agreed to a static list)
static char opt_names[MAX_ENTRIES][NAME_LEN];
template<typename S> inline void fill_options(S *sel) {
  esphome::FixedVector<const char *> v;
  const uint32_t n = lib ? dir()->count : 0;
  v.init(n ? n : 1);
  for (uint32_t i = 0; i < n; i++) {
    memcpy(opt_names[i], entries()[i].name, NAME_LEN);
    opt_names[i][NAME_LEN - 1] = 0;
    v.push_back(opt_names[i]);
  }
  if (n == 0) {
    strcpy(opt_names[0], "-");
    v.push_back(opt_names[0]);
  }
  sel->traits.set_options(v);
}

// the upload goes straight into the free space after the library; the directory changes only
// in upload_end, so a broken upload leaves the library as it was
inline void upload_begin(const std::string &name, int size) {
  stage_ok = false;
  stage_size = 0;
  if (!init())
    return;
  memset(stage_name, 0, NAME_LEN);
  strncpy(stage_name, name.c_str(), NAME_LEN - 1);
  if (size <= 0)
    return;
  int i = find(stage_name);
  if (i >= 0 && used_size() + (size_t) size > lib_cap) {   // no room for both: drop the old one first
    remove_entry(i);
    save_dir();
  }
  stage_at = used_size();
  if (stage_at + (size_t) size > lib_cap)
    return;  // too big: upload_end reports it
  if (!clear_from(stage_at, stage_at + size)) {
    ESP_LOGE(TAG, "upload: can't erase flash");
    return;
  }
  stage_size = size;
  stage_ok = true;
}

// data: ints of 3 bytes each (big endian inside the int), starting at byte offset
template<typename V> inline void upload_data(int offset, const V &data) {
  if (!stage_ok)
    return;
  const esp_partition_t *p = partition();
  uint8_t buf[768];
  size_t o = (size_t) std::max(0, offset), n = 0;
  auto flush = [&]() {
    if (n && esp_partition_write(p, stage_at + o - n, buf, n) != ESP_OK)
      stage_ok = false;
    n = 0;
  };
  for (auto v : data) {
    for (int b = 2; b >= 0 && o < stage_size; b--) {
      buf[n++] = (uint8_t) ((((uint32_t) v) >> (b * 8)) & 0xFF);
      o++;                            // o = the byte after buf[n - 1]
      if (n == sizeof(buf))
        flush();
    }
  }
  flush();
}

// raw bytes of the upload at byte offset (the HTTP API)
inline void upload_bytes(size_t offset, const uint8_t *data, size_t len) {
  if (!stage_ok || offset >= stage_size)
    return;
  len = std::min(len, stage_size - offset);
  for (size_t o = 0; o < len && stage_ok; o += 16 * 1024) {   // in parts: the watchdog, Wi-Fi
    if (esp_partition_write(partition(), stage_at + offset + o, data + o, std::min<size_t>(16 * 1024, len - o)) != ESP_OK)
      stage_ok = false;
    breathe();
  }
}

inline bool upload_end_(std::string &err);

inline bool upload_end(std::string &err) {
  const bool ok = upload_end_(err);
  stage_ok = false;
  char buf[96];
  upload_seq++;
  if (ok)
    snprintf(buf, sizeof(buf), "%u %s: ok, %u KB free", (unsigned) upload_seq, stage_name, (unsigned) free_kb());
  else
    snprintf(buf, sizeof(buf), "%u %s: error: %s, %u KB free", (unsigned) upload_seq, stage_name, err.c_str(),
             (unsigned) free_kb());
  last_status = buf;
  return ok;
}

inline bool upload_end_(std::string &err) {
  if (!stage_ok || stage_size < sizeof(AnimHdr) || ((const AnimHdr *) (lib_map + stage_at))->magic != ANIM_MAGIC) {
    err = stage_size == 0 && stage_name[0] ? "no space left in the library (or bad size)"
                                           : "bad animation data (old format, or flash write failed)";
    return false;
  }
  {
    const AnimHdr *h = (const AnimHdr *) (lib_map + stage_at);
    if (h->w != W || h->h != H) {
      err = "made for " + std::to_string(h->w) + "x" + std::to_string(h->h) + ", this picture is " +
            std::to_string(W) + "x" + std::to_string(H);
      return false;
    }
  }
  if (dir()->count >= (uint32_t) MAX_ENTRIES && find(stage_name) < 0) {
    err = "library directory full";
    return false;
  }
  int i = find(stage_name);
  if (i >= 0) {                       // the old one goes; the new one (after it) moves down
    const size_t old = entries()[i].size;
    const bool ok = remove_entry(i, stage_at + stage_size);
    stage_at -= old;
    if (!ok) {
      err = "flash write failed while compacting";
      save_dir();
      return false;
    }
  }
  Entry &e = entries()[dir()->count++];
  memset(&e, 0, sizeof(e));
  memcpy(e.name, stage_name, NAME_LEN);
  e.offset = stage_at - DIR_SIZE;
  e.size = stage_size;
  return save_dir();
}

// ---------------------------------------------------------------- player

static const AnimHdr *hdr = nullptr;
// LD15 brightness: the scene's shift (@level) as it is now - it walks a step per 300 ms to the
// target, so day / night / a storm come in gently; set at once when an animation starts
static int lvl_cur = 0;
static uint32_t lvl_t = 0;
static const FrameRec *recs = nullptr;
static const SegRec *segs = nullptr;
static const OvRec *ovs = nullptr;
static const VarDef *vars = nullptr;
struct VarState {
  int8_t cur, prev;   // VarDef index, -1 = the layer's own frames
  float w;            // 0..1: crossfade prev -> cur
};
static VarState vstate[MAX_LAYERS];
inline int vfoff(int v) { return v < 0 ? 0 : vars[v].foff; }
inline int vcoff(int v) { return v < 0 ? 0 : vars[v].coff; }
static const SpriteRec *sprs = nullptr;
static const ClipRec *clips = nullptr;
static const uint8_t *spr_px = nullptr;   // sprite area in pix_buf
static const uint8_t *pix = nullptr;  // frames x STRIDE, unpacked
static uint8_t *&pix_buf = pix_buf_;  // PSRAM buffer for unpacked pixels, fixed size
static size_t &pix_cap = pix_cap_;
static std::string current;

// base sequence
struct Step {
  int16_t f, seg;
};
static std::deque<Step> ahead;     // upcoming base frames
static int seq_seg = 0, seq_f = 0; // last frame put into "ahead"
static bool seq_end = false;       // a segment without "next" finished: stay
static int prev_f = 0, cur_f = 0, cur_seg = 0;
static uint32_t t0 = 0, hold_cur = 0;
static uint32_t frame_no = 0;

// overlays
struct Inst {
  bool on;
  uint8_t ov, var;
  int16_t cur, nxt, last;  // frames; -1 = transparent
  uint16_t fade;
  uint32_t t0, hold;
};
static Inst act[MAX_ACTIVE];
static uint32_t next_fire[MAX_OV];
static int8_t last_var[MAX_OV];

inline uint32_t rnd(uint32_t lo, uint32_t hi) { return hi <= lo ? lo : lo + esp_random() % (hi - lo + 1); }

// frame index of a clip on a layer / overlay: -2 - clip (frames are >= 0, -1 = transparent)
inline int clip_of(int f) { return f <= -2 ? -2 - f : -1; }
inline uint32_t clip_dur(int c) { return clips[c].npts ? clips[c].pts[clips[c].npts - 1].t : 0; }
inline int bri_of(int f) { return f >= 0 ? recs[f].bri : 0; }

inline uint32_t hold_of(int f) {
  if (f <= -2)
    return clip_dur(clip_of(f));
  if (f < 0)
    return 0;
  const FrameRec &r = recs[f];
  int32_t h = (int32_t) r.hold + (r.jitter ? (int32_t) rnd(0, 2 * r.jitter) - (int32_t) r.jitter : 0);
  return (uint32_t) std::max<int32_t>(0, h);
}
inline uint16_t fade_of(int f) { return f < 0 ? 0 : recs[f].trans == CUT ? 0 : recs[f].fade; }

// weighted pick among n items; skip = index to avoid (-1 none) when there is a choice
template<typename F> inline int pick(int n, F weight, int skip) {
  uint32_t total = 0;
  for (int i = 0; i < n; i++)
    if (i != skip || n == 1)
      total += weight(i);
  if (total == 0)
    return 0;
  uint32_t r = esp_random() % total;
  for (int i = 0; i < n; i++) {
    if (i == skip && n > 1)
      continue;
    if (r < weight(i))
      return i;
    r -= weight(i);
  }
  return n - 1;
}

// next frame after (sseg, sf) of a segment graph; false = stay (segment without "next")
inline int seg_first(int sg) { return (segs[sg].flags & SEG_CLIP) ? -2 - segs[sg].first : segs[sg].first; }

// ---- flags (owner 2026-11-18): named switches set from HA (action "flags") or over HTTP
// (/flags?set=rain,evening&clear=sunny); an animation's conditions read them as a bit mask
// over its own flag table. Changed from other tasks -> guarded, applied in render().
static std::map<std::string, std::string> vals;   // key -> value
static std::mutex flag_mx;
static volatile uint32_t flag_gen = 1;
static uint32_t flag_seen = 0, fm = 0;   // fm: this animation's literals that are true
inline void csv_each(const std::string &csv, const std::function<void(const std::string &)> &f) {
  size_t a = 0;
  while (a <= csv.size()) {
    size_t b = csv.find(',', a);
    if (b == std::string::npos)
      b = csv.size();
    std::string w = csv.substr(a, b - a);
    while (!w.empty() && w.front() == ' ')
      w.erase(0, 1);
    while (!w.empty() && w.back() == ' ')
      w.pop_back();
    if (!w.empty())
      f(w);
    a = b + 1;
  }
}
// set "key=value" (a bare "key" = "key=true"; a new value replaces the old one) and clear keys
// (comma lists); clear "*" = all of them first
inline void flags_update(const std::string &set, const std::string &clear) {
  std::lock_guard<std::mutex> lk(flag_mx);
  csv_each(clear, [](const std::string &w) {
    if (w == "*")
      vals.clear();
    else
      vals.erase(w.substr(0, w.find('=')));
  });
  csv_each(set, [](const std::string &w) {
    const size_t e = w.find('=');
    const std::string k = w.substr(0, e), v = e == std::string::npos ? "true" : w.substr(e + 1);
    if (!k.empty() && k.size() < 24 && v.size() < 24 && (vals.count(k) || vals.size() < 48))
      vals[k] = v;
  });
  flag_gen++;
}
inline std::string flags_text() {
  std::lock_guard<std::mutex> lk(flag_mx);
  std::string t;
  for (auto &kv : vals)
    t += (t.empty() ? "" : ",") + kv.first + "=" + kv.second;
  return t.empty() ? std::string("-") : t;
}
// one literal: "key", "key=a|b", "key<n", "key>n", "key<=n", "key>=n" (numbers; a missing or
// non-numeric value makes a comparison false)
inline bool lit_true(const std::string &l) {
  size_t o = l.find_first_of("<>=");
  if (o == std::string::npos) {
    auto it = vals.find(l);
    return it != vals.end() && it->second == "true";
  }
  const std::string k = l.substr(0, o);
  std::string op(1, l[o]);
  if (o + 1 < l.size() && l[o + 1] == '=' && op != "=")
    op += "=";
  const std::string rhs = l.substr(o + op.size());
  auto it = vals.find(k);
  if (it == vals.end())
    return false;
  if (op == "=") {
    size_t a = 0;
    while (a <= rhs.size()) {
      size_t b = rhs.find('|', a);
      if (b == std::string::npos)
        b = rhs.size();
      if (rhs.compare(a, b - a, it->second) == 0)
        return true;
      a = b + 1;
    }
    return false;
  }
  char *end = nullptr;
  const float v = strtof(it->second.c_str(), &end);
  if (end == it->second.c_str() || *end)
    return false;
  const float r = strtof(rhs.c_str(), nullptr);
  return op == "<" ? v < r : op == ">" ? v > r : op == "<=" ? v <= r : v >= r;
}
inline bool flags_refresh() {           // this animation's literals under the current values;
  if (flag_seen == flag_gen || hdr == nullptr)   // true = they changed
    return false;
  std::lock_guard<std::mutex> lk(flag_mx);
  flag_seen = flag_gen;
  const uint32_t old = fm;
  fm = 0;
  for (int i = 0; i < hdr->nflags && i < MAX_FLAGS; i++)
    if (lit_true(std::string(hdr->lits[i], strnlen(hdr->lits[i], FLAG_LEN))))
      fm |= 1u << i;
  return fm != old;
}
inline bool cond_ok(const Cond &c) {
  if (!c.n)
    return true;
  for (int i = 0; i < c.n && i < COND_OR; i++)
    if ((fm & c.set[i]) == c.set[i] && !(fm & c.clr[i]))
      return true;
  return false;
}
inline void cnt_lim(int k, int &mn, int &mx) {   // the first limits whose condition holds
  for (int i = 0; i < hdr->cnt_recs && i < MAX_CNT_REC; i++)
    if (hdr->cnt[i].idx == k && cond_ok(hdr->cnt[i].cond)) {
      mn = hdr->cnt[i].min;
      mx = hdr->cnt[i].max;
      return;
    }
  mn = 0;
  mx = 255;
}

inline int var_pick(int li) {
  for (int v = 0; v < hdr->nvars; v++)
    if (vars[v].layer == li && cond_ok(vars[v].cond))
      return v;
  return -1;
}
inline void vars_update(bool instant) {       // after the values changed (or at the start)
  for (int li = 0; li < MAX_LAYERS; li++) {
    const int v = var_pick(li);
    VarState &s = vstate[li];
    if (instant) {
      s.cur = s.prev = v;
      s.w = 1.f;
    } else if (v != s.cur) {
      s.prev = s.w >= .5f ? s.cur : s.prev;     // mid-crossfade: from whichever shows more
      s.cur = v;
      s.w = 0.f;
    }
  }
}

// ---- counters (owner 2026-11-18): "birds 1-3, clouds max 3, everything 2-8": a layer's next
// segment and an overlay's start are nudged so the marked objects on screen stay in range
struct Layer;
inline void counts_now(int skip_layer, int *cnt);
inline uint8_t need_mask(const int *c) {      // counters below their minimum
  uint8_t m = 0;
  for (int k = 0; k < hdr->counters; k++) {
    int mn, mx;
    cnt_lim(k, mn, mx);
    if (c[k] < mn)
      m |= 1 << k;
  }
  return m;
}
inline bool fits(const int *c, uint8_t add) {  // adding these counters stays within the maxima
  for (int k = 0; k < hdr->counters; k++) {
    int mn, mx;
    cnt_lim(k, mn, mx);
    if ((add >> k & 1) && c[k] >= mx)
      return false;
  }
  return true;
}
// next segment after s for layer `li` (base: -1) with the counters in mind
inline int choose_next(const SegRec &s, int li) {
  // flags first: only choices whose condition holds (none holds -> ignore the conditions,
  // a picture must never freeze)
  bool ok[MAX_NEXT], any = false;
  for (int i = 0; i < s.n_next; i++)
    any |= ok[i] = cond_ok(segs[s.next[i].seg].cond);
  if (!any)
    for (int i = 0; i < s.n_next; i++)
      ok[i] = true;
  if (!hdr->counters || li < 0)
    return s.next[pick(s.n_next, [&](int i) { return ok[i] ? (uint32_t) s.next[i].weight : 0u; }, -1)].seg;
  int c[MAX_CNT];
  counts_now(li, c);   // without this layer: its current segment is ending
  const uint8_t need = need_mask(c);
  // class of each choice: 3 = fits and supplies a missing counter, 2 = fits,
  // 1 = counts nothing (a pause), 0 = would go over a maximum. Pick among the best class.
  uint8_t cls[MAX_NEXT], best = 0;
  for (int i = 0; i < s.n_next; i++) {
    const uint8_t a = segs[s.next[i].seg].cnt;
    cls[i] = !a ? 1 : !fits(c, a) ? 0 : (a & need) ? 3 : 2;
    if (!need && cls[i] >= 1)
      cls[i] = 3;   // nothing missing: counted choices and pauses are equal, as written
    if (ok[i])
      best = std::max(best, cls[i]);
  }
  if (best == 2)
    best = 1;       // something missing but nothing here supplies it: any choice that fits
  const int k = pick(s.n_next, [&](int i) {
    return ok[i] && (best == 0 || cls[i] >= best) ? (uint32_t) s.next[i].weight : 0u; }, -1);
  return s.next[k].seg;
}

inline bool step_sequence(int &sseg, int &sf, Step &out, int li = -1) {
  const SegRec &s = segs[sseg];
  if (!(s.flags & SEG_CLIP) && sf < s.last) {
    sf++;
  } else {
    if (s.n_next == 0)
      return false;
    sseg = choose_next(s, li);
    sf = seg_first(sseg);
  }
  out = {(int16_t) sf, (int16_t) sseg};
  return true;
}

inline void fill() {
  while (ahead.size() < 2) {
    Step st;
    if (!seq_end && step_sequence(seq_seg, seq_f, st)) {
      ahead.push_back(st);
    } else {
      seq_end = true;
      ahead.push_back(ahead.empty() ? Step{(int16_t) cur_f, (int16_t) cur_seg} : ahead.back());
    }
  }
}

// layers 1.. : sprites with transparency over the base, always running (simple
// cross-fades between their frames, eased like overlays)
struct Layer {
  int seq_seg, seq_f, cur_seg;
  bool end;
  int16_t cur, nxt;
  uint16_t fade;
  uint32_t t0, hold;
  float vis, speed;     // LD10: shown 0..1 (its "when", fades over 1 s); clip speed
};
static int lay_order[MAX_LAYERS];   // layers 1.. by z (drawing order)
static Layer lay[MAX_LAYERS];
static int n_layers = 1;

inline void counts_now(int skip_layer, int *c) {
  for (int k = 0; k < MAX_CNT; k++)
    c[k] = 0;
  for (int i = 1; i < n_layers; i++)
    if (i != skip_layer && cond_ok(hdr->layers[i].cond))   // a hidden layer shows nothing
      for (int k = 0; k < hdr->counters; k++)
        c[k] += segs[lay[i].cur_seg].cnt >> k & 1;
  for (int i = 0; i < MAX_ACTIVE; i++)
    if (act[i].on)
      for (int k = 0; k < hdr->counters; k++)
        c[k] += ovs[act[i].ov].cnt >> k & 1;
}

inline void layer_next(Layer &l) {
  Step st;
  const int li = (int) (&l - lay);
  if (!l.end && step_sequence(l.seq_seg, l.seq_f, st, li)) {
    l.nxt = st.f;
  } else {
    l.end = true;
    l.nxt = l.cur;
  }
  l.fade = l.nxt == l.cur ? 0 : fade_of(l.nxt);
}

// @begin: where in its start segment a layer starts. Returns a frame offset for frames, or a
// fraction of the clip for a clip. Default: anywhere (0..100 %); a crossing that replaced a pause
// (mid): 10..60 % (on its way, not about to leave)
inline float begin_pick(int li, int sg, bool mid) {
  const LayerRec &r = hdr->layers[li];
  const SegRec &s = segs[sg];
  const bool clip = s.flags & SEG_CLIP;
  const int n = clip ? 0 : s.last - s.first;
  uint32_t lo = mid ? 10 : 0, hi = mid ? 60 : 100;
  if (r.begin_kind == 1 || (r.begin_kind == 2 && clip)) {
    lo = std::min<uint32_t>(100, r.begin_lo);
    hi = std::min<uint32_t>(100, std::max(r.begin_lo, r.begin_hi));
  } else if (r.begin_kind == 2) {
    const int a = std::min(n, std::max(0, r.begin_lo - 1)), b = std::min(n, std::max(a, r.begin_hi - 1));
    return (float) rnd(a, b);
  }
  const float u = rnd(lo, hi) / 100.f;
  return clip ? u : (float) (int) (u * n + .5f);
}

// where a layer starts: its start segment, or - when that one's condition does not hold - the
// first of its segments whose condition does (LD10: the scene starts as the flags say)
inline int start_seg(int li, int dflt) {
  if (cond_ok(segs[dflt].cond))
    return dflt;
  for (int s = 0; s < hdr->segments; s++)
    if ((segs[s].flags & 15) == li && cond_ok(segs[s].cond))
      return s;
  return dflt;
}
inline float layer_speed(int li) {     // LD10: clip speed of a layer under the flags
  const LayerRec &r = hdr->layers[li];
  for (int i = 0; i < r.nspeed && i < 2; i++)
    if (cond_ok(r.speed_cond[i]))
      return std::max(5, (int) r.speed_pct[i]) / 100.f;
  return 1.f;
}
inline void start_seg_frame(Layer &l) {   // a layer shows its new frame / clip: hold and speed
  l.speed = layer_speed((int) (&l - lay));
  l.hold = l.cur <= -2 ? (uint32_t) (clip_dur(clip_of(l.cur)) / l.speed) : hold_of(l.cur);
}
inline void advance_layer(Layer &l, uint32_t now) {
  if (hdr->counters) {
    const SegRec &s = segs[l.cur_seg];
    const uint32_t el = (int32_t) (now - l.t0) > 0 ? now - l.t0 : 0;
    if (!s.cnt && el >= 1500 && el < l.hold) {          // a long pause while something is missing:
      int c[MAX_CNT];                                   // cut it short if this layer can supply it
      counts_now(-1, c);
      const uint8_t need = need_mask(c);
      for (int i = 0; need && i < s.n_next; i++)
        if (segs[s.next[i].seg].cnt & need) {
          l.hold = el;
          break;
        }
    }
  }
  for (int guard = 0; guard < 64; guard++) {
    if ((int32_t) (now - l.t0) < (int32_t) (l.hold + l.fade))
      return;
    const SegRec &cs = segs[l.cur_seg];
    if ((hdr->counters || hdr->nflags) && !l.end && cs.n_next &&   // leaving this segment: decide what
        ((cs.flags & SEG_CLIP) || l.cur == (int) cs.last)) {    // comes next now, not when it began
      const SegRec &s = cs;
      {
        l.seq_seg = choose_next(s, (int) (&l - lay));
        l.seq_f = seg_first(l.seq_seg);
        l.nxt = l.seq_f;
        l.fade = l.nxt == l.cur ? 0 : fade_of(l.nxt);
      }
    }
    if ((l.end || l.hold + l.fade == 0) && l.nxt == l.cur) {
      l.t0 = now;
      return;
    }
    l.t0 += l.hold + l.fade;
    l.cur = l.nxt;
    l.cur_seg = l.seq_seg;
    start_seg_frame(l);
    layer_next(l);
  }
}

// values changed (owner 2026-11-18: "why the pause?"): a segment whose condition no longer holds
// does not play to its end (a sky held 8 s) - its transition to the next fitting one starts now
inline void fill();
inline void apply_values_now(uint32_t now) {
  if (!cond_ok(segs[cur_seg].cond) && segs[cur_seg].n_next) {          // the base
    const uint32_t el = (int32_t) (now - t0) > 0 ? now - t0 : 0;
    seq_seg = cur_seg;
    seq_f = segs[cur_seg].last;                                        // next step = a new segment
    seq_end = false;
    ahead.clear();
    fill();
    hold_cur = std::min(hold_cur, el);
  }
  for (int i = 1; i < n_layers; i++) {
    Layer &l = lay[i];
    if (hdr->layers[i].sync || cond_ok(segs[l.cur_seg].cond) || !segs[l.cur_seg].n_next)
      continue;
    const uint32_t el = (int32_t) (now - l.t0) > 0 ? now - l.t0 : 0;
    l.seq_seg = choose_next(segs[l.cur_seg], i);
    l.seq_f = seg_first(l.seq_seg);
    l.nxt = l.seq_f;
    l.fade = l.nxt == l.cur ? 0 : fade_of(l.nxt);
    l.end = false;
    l.hold = std::min(l.hold, el);
  }
}

// bit s set = segment s is playing in its layer (for overlays' "only")
inline uint32_t playing_mask() {  // only the first 32 segments can be named in "only"
  uint32_t m = cur_seg < 32 ? 1u << cur_seg : 0;
  for (int i = 1; i < n_layers; i++)
    if (lay[i].cur_seg < 32)
      m |= 1u << lay[i].cur_seg;
  return m;
}

inline void schedule(int o, uint32_t now) {
  next_fire[o] = now + rnd(ovs[o].min_s, ovs[o].max_s) * 1000;
}

inline void start_overlay(int o, uint32_t now) {
  const OvRec &ov = ovs[o];
  if (!cond_ok(ov.cond)) {
    next_fire[o] = now + rnd(1000, 3000);  // not under these flags: try again soon
    return;
  }
  if (ov.cnt) {
    int c[MAX_CNT];
    counts_now(-1, c);
    if (!fits(c, ov.cnt)) {
      next_fire[o] = now + rnd(1000, 3000);  // enough of these on screen: try again soon
      return;
    }
  }
  if (ov.seg_mask && !(ov.seg_mask & playing_mask())) {
    next_fire[o] = now + rnd(1000, 3000);  // not in this part of the scene: try again soon
    return;
  }
  int slot = -1;
  for (int i = 0; i < MAX_ACTIVE; i++) {
    if (act[i].on && (act[i].ov == o || (ov.group && ovs[act[i].ov].group == ov.group))) {
      next_fire[o] = now + rnd(1000, 3000);  // busy (same overlay / group): try again soon
      return;
    }
    if (!act[i].on && slot < 0)
      slot = i;
  }
  if (slot < 0) {
    next_fire[o] = now + rnd(1000, 3000);
    return;
  }
  const int v = pick(ov.n_var, [&](int i) { return (uint32_t) ov.var[i].weight; }, last_var[o]);
  last_var[o] = v;
  Inst &a = act[slot];
  a.on = true;
  a.ov = o;
  a.var = v;
  a.cur = -1;
  const bool vclip = ov.var[v].pad & VAR_CLIP;
  a.nxt = vclip ? -2 - ov.var[v].first : ov.var[v].first;
  a.last = vclip ? a.nxt : ov.var[v].last;
  a.hold = 0;
  a.fade = fade_of(a.nxt);
  a.t0 = now;
  schedule(o, now);
}

inline void advance_overlay(Inst &a, uint32_t now) {
  for (int guard = 0; guard < 64 && a.on; guard++) {
    if ((int32_t) (now - a.t0) < (int32_t) (a.hold + a.fade))
      return;
    a.t0 += a.hold + a.fade;
    a.cur = a.nxt;
    if (a.cur < 0) {
      a.on = false;  // faded out
      return;
    }
    a.hold = hold_of(a.cur);
    a.nxt = (a.cur >= 0 && a.cur < a.last) ? a.cur + 1 : -1;
    const bool vclip = ovs[a.ov].var[a.var].pad & VAR_CLIP;
    a.fade = a.nxt >= 0 ? fade_of(a.nxt) : (vclip ? 0 : fade_of(ovs[a.ov].var[a.var].first));  // out like in
  }
}

// LDA4 pixels: inflate (ROM) into pix_buf and undo the frame differences, or copy raw
inline bool unpack(const std::string &name, const AnimHdr *h, const uint8_t *src, const uint8_t *end) {
  uint32_t raw;
  memcpy(&raw, src, 4);
  if (raw != (uint32_t) h->frames * STRIDE + h->sprite_bytes) {
    ESP_LOGE(TAG, "'%s': bad pixel size", name.c_str());
    return false;
  }
  hdr = nullptr;  // pix_buf is about to change under the renderer
  if (raw > pix_cap) {
    ESP_LOGE(TAG, "'%s': %u bytes of frames, the buffer holds %u (%u frames)", name.c_str(), (unsigned) raw,
             (unsigned) pix_cap, (unsigned) (pix_cap / STRIDE));
    return false;
  }
  if (h->flags & FLAG_RAW) {
    if ((size_t) (end - (src + 4)) < raw)
      return false;
    memcpy(pix_buf, src + 4, raw);
    return true;
  }
  tinfl_decompressor *d = (tinfl_decompressor *) heap_caps_malloc(sizeof(tinfl_decompressor), MALLOC_CAP_SPIRAM);
  if (d == nullptr)
    return false;
  tinfl_init(d);
  size_t in_len = end - (src + 4), out_len = raw;
  const tinfl_status st = tinfl_decompress(d, src + 4, &in_len, pix_buf, pix_buf, &out_len,
                                           TINFL_FLAG_PARSE_ZLIB_HEADER | TINFL_FLAG_USING_NON_WRAPPING_OUTPUT_BUF);
  heap_caps_free(d);
  if (st != TINFL_STATUS_DONE || out_len != raw) {
    ESP_LOGE(TAG, "'%s': inflate failed (%d, %u of %u bytes)", name.c_str(), (int) st, (unsigned) out_len,
             (unsigned) raw);
    return false;
  }
  const size_t fb = (size_t) h->frames * STRIDE;  // frames are deltas; the sprites after them are raw
  for (size_t k = STRIDE; k < fb; k++)
    pix_buf[k] = (uint8_t) (pix_buf[k] + pix_buf[k - STRIDE]);
  return true;
}

// switching animations (2026-11-21, owner: only one runs, no dip to black): render() keeps its
// last frame in sw_last; play() copies it to sw_snap, which then
// fades out over the new animation for SWITCH_MS - every pixel a mix, the brightness carries over
// Several kinds, one picked at random per switch (owner 2026-11-21: more variety; never through
// black - each pixel goes straight from the old colour to the new one, only *when* differs):
// crossfade; a soft-edged wipe from any side or corner; a circle opening from the centre or
// closing to it; pixels one by one in random order (each fading over a quarter of the time).
enum SwKind { SW_FADE, SW_WIPE_L, SW_WIPE_R, SW_WIPE_U, SW_WIPE_D, SW_DIAG_1, SW_DIAG_2, SW_OPEN, SW_CLOSE,
              SW_DISSOLVE, SW_KINDS };
static const uint32_t SWITCH_MS = 1500, SWITCH_MOVE_MS = 2000;   // crossfade / the moving kinds
static float sw_last[N][3], sw_snap[N][3];
static int sw_last_lev = 0, sw_lev = 0;
static bool sw_have = false, sw_on = false;
static uint32_t sw_t0 = 0, sw_ms = SWITCH_MS;
static uint8_t sw_kind = SW_FADE, sw_rank[N];

// how much of the new animation at pixel (x, y) (p = its LED), t = 0..1 of the switch
inline float sw_mix(int x, int y, int p, float t) {
  auto band = [](float pos, float s, float soft) {   // a front moving over 0..1 with a soft edge
    return std::max(0.f, std::min(1.f, (pos * (1.f + soft) - s) / soft));
  };
  const float e = t * t * (3.f - 2.f * t);
  switch (sw_kind) {
    case SW_WIPE_L: return band(e, (W - 1 - x) / (float) (W - 1), .3f);
    case SW_WIPE_R: return band(e, x / (float) (W - 1), .3f);
    case SW_WIPE_U: return band(e, (H - 1 - y) / (float) (H - 1), .35f);
    case SW_WIPE_D: return band(e, y / (float) (H - 1), .35f);
    case SW_DIAG_1: return band(e, (x + y) / (float) (W + H - 2), .3f);
    case SW_DIAG_2: return band(e, (W - 1 - x + y) / (float) (W + H - 2), .3f);
    case SW_OPEN: case SW_CLOSE: {
      const float dx = (x - (W - 1) / 2.f) / ((W - 1) / 2.f), dy = (y - (H - 1) / 2.f) / ((W - 1) / 2.f);
      const float d = std::min(1.f, sqrtf(dx * dx + dy * dy) / 1.25f);
      return band(e, sw_kind == SW_OPEN ? d : 1.f - d, .35f);
    }
    case SW_DISSOLVE: return std::max(0.f, std::min(1.f, (t * 1.25f - sw_rank[p] / (float) N) / .25f));
    default: return e;
  }
}

inline int level_target() {      // the sum of the @level shifts whose conditions hold now
  int s = 0;
  for (int i = 0; hdr && i < hdr->nlevels && i < MAX_LEVEL; i++)
    if (cond_ok(hdr->lvl[i].cond))
      s += hdr->lvl[i].shift;
  return s;
}

inline bool play(const std::string &name) {
  if (!init())
    return false;
  int i = find(name);
  if (i < 0) {
    ESP_LOGW(TAG, "No animation '%s'", name.c_str());
    return false;
  }
  const uint8_t *b = data_area() + entries()[i].offset;
  const AnimHdr *h = (const AnimHdr *) b;
  if (h->magic != ANIM_MAGIC || h->frames == 0 || h->segments == 0 || h->overlays > MAX_OV ||
      h->start >= h->segments) {
    ESP_LOGE(TAG, "'%s': not an LD16 animation (re-upload it)", name.c_str());
    return false;
  }
  if (h->w != W || h->h != H) {
    ESP_LOGE(TAG, "'%s': made for %ux%u, this picture is %ux%u", name.c_str(), (unsigned) h->w, (unsigned) h->h,
             (unsigned) W, (unsigned) H);
    return false;
  }
  const FrameRec *r = (const FrameRec *) (b + sizeof(AnimHdr));
  const SegRec *sg = (const SegRec *) ((const uint8_t *) r + h->frames * sizeof(FrameRec));
  const OvRec *ov = (const OvRec *) ((const uint8_t *) sg + h->segments * sizeof(SegRec));
  const VarDef *vd = (const VarDef *) ((const uint8_t *) ov + h->overlays * sizeof(OvRec));
  const SpriteRec *sp = (const SpriteRec *) ((const uint8_t *) vd + h->nvars * sizeof(VarDef));
  const ClipRec *cl = (const ClipRec *) ((const uint8_t *) sp + h->sprites * sizeof(SpriteRec));
  const uint8_t *px = (const uint8_t *) cl + h->clips * sizeof(ClipRec);
  if (!unpack(name, h, px, b + entries()[i].size))
    return false;
  hdr = h;
  recs = r;
  segs = sg;
  ovs = ov;
  vars = vd;
  sprs = sp;
  clips = cl;
  pix = pix_buf;
  spr_px = pix_buf + (size_t) h->frames * STRIDE;
  const uint32_t now = esphome::millis();
  ahead.clear();
  seq_end = false;
  flag_seen = 0;
  flags_refresh();                       // conditions decide where each layer starts too
  vars_update(true);
  const int st0 = start_seg(0, h->start);
  seq_seg = cur_seg = st0;
  // not from frame 0 every time (owner 2026-11-19): where @begin of the base says (default anywhere)
  seq_f = prev_f = cur_f = segs[st0].first + (int) begin_pick(0, st0, false);
  t0 = now;
  hold_cur = hold_of(cur_f);
  fill();
  n_layers = 1;
  for (int s0 = 0; s0 < h->segments; s0++) {
    const int li = segs[s0].flags & 15;
    if (li >= 1 && li < MAX_LAYERS && (segs[s0].flags & 0x80)) {
      int s = start_seg(li, s0);
      Layer &l = lay[li];
      // a layer that would start on a pause (one still frame that repeats itself: random
      // crossings) starts in the middle of a crossing instead - switching to an animation
      // showed an empty sky for half a minute (owner 2026-11-19). Counters and values apply.
      const SegRec &ss = segs[s];
      bool pause = !(ss.flags & SEG_CLIP) && ss.first == ss.last && ss.n_next > 1;
      bool mid = false;
      if (pause) {
        bool self = false;
        for (int k = 0; k < ss.n_next; k++)
          self |= ss.next[k].seg == s;
        if (self)
          for (int tries = 0; tries < 8; tries++) {
            const int c = choose_next(ss, li);
            if (c != s) {
              s = c;
              mid = true;
              break;
            }
          }
      }
      l.seq_seg = l.cur_seg = s;
      l.seq_f = l.cur = seg_first(s);
      // every layer from a random place too: frames - a random frame (a crossing that replaced a
      // pause - within its first 60 %), a clip - some way along (a crossing: 10..60 %)
      const float bp = begin_pick(li, s, mid);                       // @begin of the layer
      if (!(segs[s].flags & SEG_CLIP))
        l.seq_f = l.cur = segs[s].first + (int) bp;
      l.end = false;
      l.t0 = now;
      start_seg_frame(l);
      if (segs[s].flags & SEG_CLIP)
        l.t0 = now - (uint32_t) (l.hold * std::min(.95f, bp));
      l.vis = cond_ok(h->layers[li].cond) ? 1.f : 0.f;
      layer_next(l);
      n_layers = std::max(n_layers, li + 1);
    }
  }
  for (int li = 1; li < MAX_LAYERS; li++)
    if (h->layers[li].sync) {                // front plane: follows the base, set every frame
      Layer &l = lay[li];
      l.seq_seg = l.cur_seg = cur_seg;
      l.cur = l.nxt = cur_f + h->layers[li].sync - 1;
      l.vis = cond_ok(h->layers[li].cond) ? 1.f : 0.f;
      l.speed = 1.f;
      l.end = true;
      l.t0 = now;
      l.hold = 0;
      l.fade = 0;
      n_layers = std::max(n_layers, li + 1);
    }
  for (int i = 1; i < n_layers; i++)     // drawing order: z, then the file order
    lay_order[i] = i;
  std::stable_sort(lay_order + 1, lay_order + n_layers, [&](int a, int b) { return h->layers[a].z < h->layers[b].z; });
  for (int k = 0; k < MAX_ACTIVE; k++)
    act[k].on = false;
  for (int o = 0; o < h->overlays; o++) {
    last_var[o] = -1;
    schedule(o, now);
  }
  if (sw_have) {                     // a switch: the old one's last frame fades out over the new one
    memcpy(sw_snap, sw_last, sizeof(sw_snap));
    sw_lev = sw_last_lev;
    sw_t0 = esphome::millis();
    sw_on = true;
    sw_kind = esp_random() % SW_KINDS;
    sw_ms = sw_kind == SW_FADE ? SWITCH_MS : SWITCH_MOVE_MS;
    if (sw_kind == SW_DISSOLVE) {
      for (int q = 0; q < N; q++)
        sw_rank[q] = q;
      for (int q = N - 1; q > 0; q--)
        std::swap(sw_rank[q], sw_rank[esp_random() % (q + 1)]);
    }
  }
  lvl_cur = level_target();
  lvl_t = esphome::millis();
  current = name;
  ESP_LOGI(TAG, "Playing '%s': %u frame(s), %u segment(s), %u overlay(s)", name.c_str(), h->frames, h->segments,
           h->overlays);
  return true;
}

inline bool remove(const std::string &name) {
  if (!init())
    return false;
  int i = find(name);
  if (i < 0)
    return false;
  if (name == current) {
    hdr = nullptr;
    current.clear();
  }
  const bool moved = remove_entry(i);   // re-plays the current one if it moved (lib_moved)
  return save_dir() && moved;
}

// an animation was removed (the later ones moved down in flash): the pointers into the map are
// stale - start the current one again from its new place (or stop, if it was the removed one)
inline void lib_moved() {
  hdr = nullptr;
  const std::string keep = current;
  if (!keep.empty())
    play(keep);
}

inline int idx(int x, int y) { return y * W + x; }

// ---------------------------------------------------------------- HTTP API (docs/http-api.md)
// On the board's web server (port 80), for led.py / flags.py / anything on the LAN:
//   GET /api/status, GET /api/list, POST /api/upload?name=N (body: the blob, octet-stream),
//   POST /api/play?name=N, POST /api/delete?name=N, POST /api/flags?set=a=1,b&clear=c
// Answers are JSON; errors {"ok":false,"error":"..."}. With LP_HTTP_TOKEN built in, every call
// needs the header X-Token. The web server runs in its own task: it only queues a command (the
// upload body goes into PSRAM first) and waits; http_poll() in the main loop carries it out, so
// the library and the player are touched from one task only.
struct ApiCmd {
  char op;                       // s status, l list, u upload, p play, d delete, f flags
  std::string name, set, clear;
  uint8_t *body = nullptr;
  size_t size = 0;
  int code = 200;
  std::string reply;
  bool abandoned = false;        // the web server gave up waiting: the main loop frees it
  SemaphoreHandle_t done = nullptr;
};
static QueueHandle_t api_q = nullptr;
static std::mutex api_mx;
static std::function<void(const std::string &)> on_played;   // set in YAML: remember the last one

inline std::string json_str(const std::string &v) {
  std::string o = "\"";
  for (char c : v) {
    if (c == '"' || c == '\\')
      o += '\\', o += c;
    else if ((unsigned char) c < 0x20)
      o += ' ';
    else
      o += c;
  }
  return o + "\"";
}

inline std::string api_err(ApiCmd &c, int code, const std::string &e) {
  c.code = code;
  return "{\"ok\":false,\"error\":" + json_str(e) + "}";
}

inline void api_run(ApiCmd &c) {
  if (!init()) {
    c.reply = api_err(c, 500, "no library (flash partition)");
    return;
  }
  if (c.op == 's') {
    c.reply = "{\"playing\":" + json_str(current) + ",\"flags\":" + json_str(flags_text()) +
              ",\"w\":" + std::to_string(W) + ",\"h\":" + std::to_string(H) + ",\"version\":\"LD16\"" +
              ",\"free_kb\":" + std::to_string(free_kb()) + ",\"last_upload\":" + json_str(last_status) + "}";
  } else if (c.op == 'l') {
    std::string names;
    for (uint32_t i = 0; i < dir()->count; i++)
      names += (i ? "," : "") + json_str(std::string(entries()[i].name, strnlen(entries()[i].name, NAME_LEN)));
    c.reply = "{\"names\":[" + names + "],\"free_kb\":" + std::to_string(free_kb()) + "}";
  } else if (c.op == 'u') {
    std::string err;
    if (c.name.empty() || c.name.size() >= (size_t) NAME_LEN) {
      c.reply = api_err(c, 400, "name: 1-31 bytes");
      return;
    }
    // the whole body is here: refuse a wrong one before upload_begin may drop the old copy
    const AnimHdr *h = (const AnimHdr *) c.body;
    if (c.size < sizeof(AnimHdr) || h->magic != ANIM_MAGIC) {
      c.reply = api_err(c, 400, "not an LD16 animation (compile it with tools/led.py)");
      return;
    }
    if (h->w != W || h->h != H) {
      c.reply = api_err(c, 400, "made for " + std::to_string(h->w) + "x" + std::to_string(h->h) +
                                    ", this picture is " + std::to_string(W) + "x" + std::to_string(H));
      return;
    }
    upload_begin(c.name, (int) c.size);
    upload_bytes(0, c.body, c.size);
    if (!upload_end(err)) {
      c.reply = api_err(c, 400, err.empty() ? "upload failed" : err);
      return;
    }
    if (play(c.name) && on_played)
      on_played(c.name);
    c.reply = "{\"ok\":true,\"free_kb\":" + std::to_string(free_kb()) + "}";
  } else if (c.op == 'p') {
    if (find(c.name) < 0) {
      c.reply = api_err(c, 404, "no such animation");
    } else if (!play(c.name)) {
      c.reply = api_err(c, 500, "could not play it (see the log)");
    } else {
      if (on_played)
        on_played(c.name);
      c.reply = "{\"ok\":true}";
    }
  } else if (c.op == 'd') {
    c.reply = remove(c.name) ? "{\"ok\":true}" : api_err(c, 404, "no such animation");
  } else if (c.op == 'f') {
    flags_update(c.set, c.clear);
    c.reply = "{\"ok\":true,\"flags\":" + json_str(flags_text()) + "}";
  } else {
    c.reply = api_err(c, 404, "unknown call");
  }
}

// main loop (YAML interval): carry out what the web server queued
inline void http_poll() {
  ApiCmd *c;
  while (api_q != nullptr && xQueueReceive(api_q, &c, 0) == pdTRUE) {
    api_run(*c);
    std::lock_guard<std::mutex> lk(api_mx);
    if (c->abandoned) {
      heap_caps_free(c->body);
      vSemaphoreDelete(c->done);
      delete c;
    } else {
      xSemaphoreGive(c->done);
    }
  }
}

class ApiHandler : public esphome::web_server_idf::AsyncWebHandler {
 public:
  bool canHandle(esphome::web_server_idf::AsyncWebServerRequest *req) const override {
    char buf[esphome::web_server_idf::AsyncWebServerRequest::URL_BUF_SIZE];
    const auto u = req->url_to(buf);
    return u.size() > 5 && strncmp(u.c_str(), "/api/", 5) == 0;
  }
  // the upload body, in chunks (web server task): into one PSRAM buffer
  void handleBody(esphome::web_server_idf::AsyncWebServerRequest *req, uint8_t *data, size_t len, size_t index,
                  size_t total) override {
    if (index == 0) {
      heap_caps_free(this->body_);
      this->body_ = (uint8_t *) heap_caps_malloc(total, MALLOC_CAP_SPIRAM);
      this->body_size_ = this->body_ ? total : 0;
      this->body_got_ = 0;
    }
    if (this->body_ != nullptr && index + len <= this->body_size_) {
      memcpy(this->body_ + index, data, len);
      this->body_got_ += len;
    }
  }
  void handleRequest(esphome::web_server_idf::AsyncWebServerRequest *req) override {
    char buf[esphome::web_server_idf::AsyncWebServerRequest::URL_BUF_SIZE];
    const std::string u(req->url_to(buf).c_str());
    // a body left over from a request cut short (the web server then never calls us) or not
    // complete is dropped: only a body received whole in this request counts
    uint8_t *body = this->body_;
    const size_t size = this->body_size_;
    const bool whole = body != nullptr && this->body_got_ == size && size == req->contentLength();
    this->body_ = nullptr;
    this->body_size_ = 0;
    this->body_got_ = 0;
    if (!whole) {
      heap_caps_free(body);
      body = nullptr;
    }
#ifdef LP_HTTP_TOKEN
    auto tok = req->get_header("X-Token");
    if (!tok.has_value() || tok.value() != LP_HTTP_TOKEN) {
      heap_caps_free(body);
      req->send(401, "application/json", "{\"ok\":false,\"error\":\"token\"}");
      return;
    }
#endif
    const bool post = req->method() == HTTP_POST;
    char op = 0;
    if (u == "/api/status")
      op = 's';
    else if (u == "/api/list")
      op = 'l';
    else if (u == "/api/upload" && post)
      op = 'u';
    else if (u == "/api/play" && post)
      op = 'p';
    else if (u == "/api/delete" && post)
      op = 'd';
    else if (u == "/api/flags" && post)
      op = 'f';
    if (op == 0 || (op == 'u' && body == nullptr) || api_q == nullptr) {
      heap_caps_free(body);
      req->send(op == 'u' ? 413 : 404, "application/json",
                op == 'u' ? "{\"ok\":false,\"error\":\"no whole body (Content-Type: application/octet-stream), or no memory for it\"}"
                          : "{\"ok\":false,\"error\":\"unknown call\"}");
      return;
    }
    auto *c = new ApiCmd();
    c->op = op;
    c->name = req->arg("name");
    c->set = req->arg("set");
    c->clear = req->arg("clear");
    c->body = body;
    c->size = size;
    c->done = xSemaphoreCreateBinary();
    if (xQueueSend(api_q, &c, pdMS_TO_TICKS(1000)) != pdTRUE) {
      heap_caps_free(body);
      vSemaphoreDelete(c->done);
      delete c;
      req->send(503, "application/json", "{\"ok\":false,\"error\":\"busy\"}");
      return;
    }
    if (xSemaphoreTake(c->done, pdMS_TO_TICKS(120000)) != pdTRUE) {
      std::unique_lock<std::mutex> lk(api_mx);
      if (xSemaphoreTake(c->done, 0) != pdTRUE) {   // still not done: http_poll frees it later
        c->abandoned = true;
        req->send(503, "application/json", "{\"ok\":false,\"error\":\"timeout\"}");
        return;
      }
      // finished just now (between the wait and the lock): answer it normally
    }
    req->send(c->code, "application/json", c->reply.c_str());
    heap_caps_free(c->body);
    vSemaphoreDelete(c->done);
    delete c;
  }

 private:
  uint8_t *body_ = nullptr;
  size_t body_size_ = 0, body_got_ = 0;
};

inline void http_start() {
  auto *ws = esphome::web_server_base::global_web_server_base;
  if (ws == nullptr)
    return;
  if (api_q == nullptr)
    api_q = xQueueCreate(4, sizeof(ApiCmd *));
  ws->init();  // the captive portal's server, kept running in normal mode too
  ws->add_handler(new ApiHandler());
}

// ---------------------------------------------------------------- clips (sprites on a path)
// where the sprite is at t ms: the path (straight between points, eased in-out on request)
// plus the wobbles; then the sprite is drawn into an N-pixel RGBA buffer - snapped to whole
// pixels, or spread over the neighbours (bilinear by pixel centres, like the generators did)
static float clip_buf[MAX_LAYERS + MAX_ACTIVE][N][4];   // r g b in 8.8 like px16, a 0..1
static float clip_buf2[MAX_LAYERS][N][4];               // the variant a layer crossfades from (LD12)

inline void clip_pos(const ClipRec &c, uint32_t t, float &x, float &y) {
  int k = 0;
  while (k + 1 < c.npts && t >= c.pts[k + 1].t)
    k++;
  const ClipPt &a = c.pts[k];
  x = a.x / 64.f;
  y = a.y / 64.f;
  if (k + 1 < c.npts) {
    const ClipPt &b = c.pts[k + 1];
    float u = b.t > a.t ? (float) (t - a.t) / (b.t - a.t) : 1.f;
    u = std::max(0.f, std::min(1.f, u));
    if (c.flags & CLIP_INOUT)
      u = u * u * (3.f - 2.f * u);
    x += (b.x - a.x) / 64.f * u;
    y += (b.y - a.y) / 64.f * u;
  }
  for (int i = 0; i < c.nwob; i++) {
    const ClipWob &w = c.wob[i];
    const float v = w.amp / 64.f * sinf(6.2832f * ((float) (t % w.period) / w.period + w.phase / 65536.f));
    (w.axis ? y : x) += v;
  }
}

// a snapped sprite with CLIP_TRAIL (owner 2026-11-22: between whole-pixel steps and smoothing):
// where it stood before its last step it leaves a trace - the sprite at 1/3 that fades to 0
// over min(200 ms, 60 % of its step time), only on pixels the sprite itself does not cover
inline bool clip_last_step(const ClipRec &c, uint32_t t, int &px, int &py, uint32_t &age, uint32_t &interval) {
  float x, y;
  clip_pos(c, t, x, y);
  const int cx = (int) roundf(x), cy = (int) roundf(y);
  uint32_t first = 0;
  for (uint32_t d = 20; d <= 600 && d <= t; d += 20) {
    clip_pos(c, t - d, x, y);
    const int ax = (int) roundf(x), ay = (int) roundf(y);
    if (!first) {
      if (ax != cx || ay != cy) {
        first = d;
        px = ax;
        py = ay;
      }
    } else if (ax != px || ay != py) {
      interval = d - first;
      age = first;
      return true;
    }
  }
  if (!first)
    return false;
  age = first;
  interval = 600;
  return true;
}

inline void clip_render(int ci, uint32_t t, float (*out)[4]) {
  memset(out, 0, sizeof(float) * N * 4);
  const ClipRec &c = clips[ci];
  const SpriteRec &sp = sprs[c.sprite];
  float x, y;
  clip_pos(c, t, x, y);
  const int ph = c.phase_ms && sp.phases > 1 ? (t / c.phase_ms) % sp.phases : 0;
  const uint8_t *pp = spr_px + sp.offset + (size_t) ph * sp.w * sp.h * 4;
  const bool snap = c.flags & CLIP_SNAP, flip = c.flags & CLIP_FLIP;
  if (snap) {
    x = roundf(x);
    y = roundf(y);
  }
  const int x0 = (int) floorf(x), y0 = (int) floorf(y);
  const float fx = x - x0, fy = y - y0;
  float fa = 1.f;                                   // fade in / out (leaves, bubbles, a flurry)
  if (c.fade_in && t < c.fade_in)
    fa = (float) t / c.fade_in;
  const uint32_t dur = c.pts[c.npts - 1].t;
  if (c.fade_out && t + c.fade_out > dur)
    fa = std::min(fa, t >= dur ? 0.f : (float) (dur - t) / c.fade_out);
  for (int sy = 0; sy < sp.h; sy++)
    for (int sx = 0; sx < sp.w; sx++) {
      const uint8_t *q = pp + (sy * sp.w + (flip ? sp.w - 1 - sx : sx)) * 4;
      if (q[3] == 0)
        continue;
      const float a = q[3] / 255.f * fa;
      for (int dy = 0; dy < 2; dy++)
        for (int dx = 0; dx < 2; dx++) {
          const float wgt = (dx ? fx : 1 - fx) * (dy ? fy : 1 - fy) * a;
          if (wgt <= 0.f)
            continue;
          const int X = x0 + sx + dx, Y = y0 + sy + dy;
          if (X < 0 || X >= W || Y < 0 || Y >= H)
            continue;
          const int p = Y * W + X;
          for (int k = 0; k < 3; k++)
            out[p][k] += q[k] * 256.f * wgt;   // premultiplied
          out[p][3] += wgt;
        }
    }
  for (int p = 0; p < N; p++)
    if (out[p][3] > 0.f) {
      for (int k = 0; k < 3; k++)
        out[p][k] /= out[p][3];
      out[p][3] = std::min(1.f, out[p][3]);
    }
  int tx, ty;
  uint32_t age, interval;
  if (snap && (c.flags & CLIP_TRAIL) && clip_last_step(c, t, tx, ty, age, interval)) {
    const float life = std::min(200.f, .6f * interval);
    if (age < life) {
      const float ta = (1.f / 3.f) * (1.f - age / life) * fa;
      const int tph = c.phase_ms && sp.phases > 1 ? ((t - age) / c.phase_ms) % sp.phases : 0;
      const uint8_t *tp = spr_px + sp.offset + (size_t) tph * sp.w * sp.h * 4;
      for (int sy = 0; sy < sp.h; sy++)
        for (int sx = 0; sx < sp.w; sx++) {
          const uint8_t *q = tp + (sy * sp.w + (flip ? sp.w - 1 - sx : sx)) * 4;
          const int X = tx + sx, Y = ty + sy;
          if (q[3] == 0 || X < 0 || X >= W || Y < 0 || Y >= H)
            continue;
          const int p = Y * W + X;
          if (out[p][3] > 0.f)
            continue;                      // the sprite itself is there: no trace under it
          for (int k = 0; k < 3; k++)
            out[p][k] = q[k] * 256.f;
          out[p][3] = q[3] / 255.f * ta;
        }
    }
  }
}

// ---------------------------------------------------------------- render

inline int32_t px16(int f, int x, int y, int c) {  // 8.8 fixed
  if (x < 0 || x >= W || y < 0 || y >= H)
    return 0;
  return (int32_t) pix[(size_t) f * STRIDE + N + idx(x, y) * 3 + c] << 8;
}
inline float alpha_of(int f, int x, int y) { return pix[(size_t) f * STRIDE + idx(x, y)] / 255.f; }

inline float ease(float t) { return t * t * (3.f - 2.f * t); }

inline float catmull(float p0, float p1, float p2, float p3, float t) {
  const float t2 = t * t, t3 = t2 * t;
  return 0.5f * ((2.f * p1) + (-p0 + p2) * t + (2.f * p0 - 5.f * p1 + 4.f * p2 - p3) * t2 +
                 (-p0 + 3.f * p1 - 3.f * p2 + p3) * t3);
}

// crosstalk compensation (owner 2026-11-22): on / off and the shares, set from HA every frame
static bool xtalk_on = true;
// two shares (owner 2026-11-22): xt_near - the light a pixel takes from a side neighbour, spread
// over distance by a fixed gauss curve (diagonal ~0.6 of it, 2 px ~0.2; up to 2 px only); xt_refl -
// reflections inside the frame, a share of the whole picture's mean brightness
static float xt_near = .05f, xt_refl = .03f;
static float fin[H][W][3];          // the frame before the compensation and the rounding
static float drv[H][W][3], nxt[H][W][3], blur[H][W][3];   // what to drive; the row blur; the next pass


template<typename Strip> inline void render(esphome::light::AddressableLight &it, Strip *strip) {
  if (hdr == nullptr || strip == nullptr) {
    for (int p = 0; p < it.size(); p++)
      it[p] = esphome::Color::BLACK;
    return;
  }
  uint32_t now = esphome::millis();
  // the effect was not running (light off): the clocks kept going, and the catch-up loops
  // below (64 steps per frame for the base, each layer, each overlay) raced through the missed
  // minutes - a fast flicker for a while after switching on (owner 2026-11-21). Start afresh,
  // like switching to the animation by hand.
  static uint32_t last_render = 0;
  if (!current.empty() && (last_render == 0 || (uint32_t) (now - last_render) > 1000)) {
    const std::string nm = current;
    sw_have = sw_on = false;                              // the last frame is stale: no crossfade
    if (play(nm))
      now = esphome::millis();
    if (hdr == nullptr)
      return;
  }
  last_render = now;
  if (flags_refresh()) {                                  // values changed (HA / HTTP): what no
    apply_values_now(now);                                // longer fits leaves now, with its fade;
    vars_update(false);                                   // variants crossfade at the same moment
  }

  // advance the base
  for (int guard = 0; guard < 64; guard++) {
    const Step nx = ahead.front();
    const uint32_t fade = nx.f == cur_f ? 0 : fade_of(nx.f);
    if ((int32_t) (now - t0) < (int32_t) (hold_cur + fade))
      break;
    if ((seq_end || hold_cur + fade == 0) && nx.f == cur_f) {
      t0 = now;  // finished, or a still frame with no time: keep showing it
      break;
    }
    t0 += hold_cur + fade;
    prev_f = cur_f;
    cur_f = nx.f;
    cur_seg = nx.seg;
    ahead.pop_front();
    hold_cur = hold_of(cur_f);
    fill();
  }
  // layers over the base
  float lt[MAX_LAYERS];
  static uint32_t vis_t = 0;
  const float vstep = std::min(1.f, (uint32_t) (now - vis_t) / 1000.f);   // "when" fades over 1 s
  for (int li = 0; li < MAX_LAYERS; li++)                                     // variants: 1.5 s
    vstate[li].w = std::min(1.f, vstate[li].w + vstep / 1.5f);
  vis_t = now;
  for (int i = 1; i < n_layers; i++) {
    const float target = cond_ok(hdr->layers[i].cond) ? 1.f : 0.f;
    lay[i].vis = lay[i].vis < target ? std::min(target, lay[i].vis + vstep) : std::max(target, lay[i].vis - vstep);
    if (hdr->layers[i].sync) {
      lt[i] = 0.f;                           // set below, from the base
      continue;
    }
    advance_layer(lay[i], now);
    const uint32_t lel = (int32_t) (now - lay[i].t0) > 0 ? now - lay[i].t0 : 0;
    const float tt = (lay[i].fade > 0 && lel > lay[i].hold) ? std::min(1.f, (float) (lel - lay[i].hold) / lay[i].fade) : 0.f;
    lt[i] = hdr->ease == LINEAR ? tt : ease(tt);
  }
  // overlays: start due ones, advance running ones
  if (hdr->counters && hdr->overlays) {   // something missing: due overlays that supply it come sooner
    int c[MAX_CNT];
    counts_now(-1, c);
    const uint8_t need = need_mask(c);
    for (int o = 0; need && o < hdr->overlays; o++)
      if ((ovs[o].cnt & need) && (int32_t) (next_fire[o] - now) > 2000)
        next_fire[o] = now + rnd(1000, 2000);
  }
  for (int o = 0; o < hdr->overlays; o++)
    if ((int32_t) (now - next_fire[o]) >= 0)
      start_overlay(o, now);
  float ot[MAX_ACTIVE];
  for (int i = 0; i < MAX_ACTIVE; i++) {
    ot[i] = 0.f;
    if (!act[i].on)
      continue;
    advance_overlay(act[i], now);
    const uint32_t el = (int32_t) (now - act[i].t0) > 0 ? now - act[i].t0 : 0;
    float t = (act[i].fade > 0 && el > act[i].hold) ? std::min(1.f, (float) (el - act[i].hold) / act[i].fade) : 0.f;
    ot[i] = hdr->ease == LINEAR ? t : ease(t);
  }
  const Step nx = ahead.front();
  const int nf = nx.f;
  const FrameRec &rn = recs[nf];
  const uint32_t fade = nf == cur_f ? 0 : fade_of(nf);
  const uint32_t el = (int32_t) (now - t0) > 0 ? now - t0 : 0;
  float t = 0.f;
  bool tr = false;
  if (fade > 0 && el > hold_cur) {
    t = std::min(1.f, (float) (el - hold_cur) / fade);
    tr = true;
  }
  // brightness: hardware level = max of both, the rest through the colours
  // the brightness scale (owner 2026-11-23): the slider's brightness B (in units of level 1 at
  // full colour) x MOD_RATIO per step of the scene's shift (@level: day +1, night -1, heavy rain
  // -1 ...) and of a flash - an overlay's bri (lightning) lifts the whole picture, nothing is
  // compensated. split(): B -> the hardware level (base, fractional where the colours fill in
  // between levels) and a colour factor below level 1.
  {
    const int tgt = level_target();
    if (tgt != lvl_cur && (uint32_t) (now - lvl_t) >= 300) {
      lvl_cur += tgt > lvl_cur ? 1 : -1;
      lvl_t = now;
    }
  }
  float flash = 0.f;
  for (int i = 0; i < MAX_ACTIVE; i++) {
    if (!act[i].on || (act[i].cur < 0 && act[i].nxt < 0))
      continue;
    const float a = act[i].cur >= 0 ? recs[act[i].cur].bri : 0.f, b = act[i].nxt >= 0 ? recs[act[i].nxt].bri : 0.f;
    flash = std::max(flash, a + (b - a) * ot[i]);
  }
  float base = 0.f, sfac = 0.f;
  if (strip->base_b() > 0.f) {
    int lv;
    const float b = strip->base_b() * powf(strip->mod_ratio(), (float) lvl_cur + flash);
    strip->split(b, lv, sfac);
    base = b < 1.f ? 1.f : lv * sfac;   // >= 1: the level with the fill as a fraction of it
    if (b >= 1.f)
      sfac = 1.f;
  }
  const float la = base ? std::max(1.f, std::min(31.f, base + recs[cur_f].bri)) : 0.f;
  const float lb = base ? std::max(1.f, std::min(31.f, base + rn.bri)) : 0.f;
  int lhw = (int) ceilf((tr ? std::max(la, lb) : la) - 1e-4f);
  // overlays bring their own levels (bri of their frames, e.g. a lightning flash);
  // a transparent end follows the base level
  const float lbase = tr ? la + (lb - la) * t : (float) la;
  float lev_a[MAX_ACTIVE], lev_b[MAX_ACTIVE], llev_a[MAX_LAYERS], llev_b[MAX_LAYERS];
  for (int i = 1; i < n_layers; i++)
    if (hdr->layers[i].sync) {               // front plane: the base's frames, levels and fade
      Layer &l = lay[i];
      const int off = hdr->layers[i].sync - 1;
      l.cur = cur_f + off;
      l.nxt = nf + off;
      l.cur_seg = l.seq_seg = cur_seg;
      lt[i] = tr ? (hdr->ease == LINEAR ? t : ease(t)) : 0.f;
    }
  for (int i = 1; i < n_layers; i++) {
    if (hdr->layers[i].sync) {
      llev_a[i] = la;
      llev_b[i] = lb;
      lhw = std::max(lhw, (int) ceilf((tr ? std::max(la, lb) : la) - 1e-4f));
      continue;
    }
    llev_a[i] = base ? std::max(1.f, std::min(31.f, base + bri_of(lay[i].cur))) : 0.f;
    llev_b[i] = base ? std::max(1.f, std::min(31.f, base + bri_of(lay[i].nxt))) : 0.f;
    if (lay[i].cur <= -2) {  // a clip: draw its sprite for this moment (both variants while switching)
      const uint32_t tc = (uint32_t) (((int32_t) (now - lay[i].t0) > 0 ? now - lay[i].t0 : 0) * lay[i].speed);
      const VarState &vs = vstate[i];
      auto at = [&](int ci) {             // a variant clip keeps the time; past its end it wraps
        const uint32_t d = clip_dur(ci);
        return (vs.cur >= 0 || vs.prev >= 0) && d && tc > d ? tc % d : tc;
      };
      const int c1 = clip_of(lay[i].cur) + vcoff(vs.cur);
      clip_render(c1, at(c1), clip_buf[i]);
      if (vs.w < 1.f && vcoff(vs.prev) != vcoff(vs.cur)) {
        const int c0 = clip_of(lay[i].cur) + vcoff(vs.prev);
        clip_render(c0, at(c0), clip_buf2[i]);
      }
    }
    lhw = std::max(lhw, (int) ceilf(std::max(llev_a[i], lt[i] > 0.f ? llev_b[i] : 0.f) - 1e-4f));
  }
  for (int i = 0; i < MAX_ACTIVE; i++) {
    if (!act[i].on)
      continue;
    lev_a[i] = lbase;               // an overlay's bri is the whole picture's flash (above), not its own
    lev_b[i] = lbase;
    if (act[i].cur <= -2)
      clip_render(clip_of(act[i].cur), (int32_t) (now - act[i].t0) > 0 ? now - act[i].t0 : 0,
                  clip_buf[MAX_LAYERS + i]);
    if (ot[i] > 0.f || act[i].cur >= 0)
      lhw = std::max(lhw, (int) ceilf(std::max(act[i].cur >= 0 ? lev_a[i] : 0.f, ot[i] > 0.f ? lev_b[i] : 0.f) - 1e-4f));
  }
  float swt = 1.f;                                        // switching: 0..1 of the way
  if (sw_on) {
    const uint32_t e = now - sw_t0;
    if (e >= sw_ms) {
      sw_on = false;
    } else {
      swt = (float) e / sw_ms;
      lhw = std::max(lhw, sw_lev);
    }
  }
  strip->set_level_override((uint8_t) lhw);
  const float sa = lhw ? (float) la / lhw : 0.f, sb = lhw ? (float) lb / lhw : 0.f;
  const int n2 = ahead.size() > 1 ? ahead[1].f : nf;
  const int nf_ = nf, n2_ = n2;   // (the base pixel lambda shadows the names with variant offsets)
  frame_no++;
  for (int p = 0; p < it.size() && p < N; p++) {
    const int x = LP_LED_XY[p] % W, y = LP_LED_XY[p] / W;   // the LED's pixel (build.py: layout)
    float vc[3];
    auto base_val = [&](int fo, int c) -> float {      // the base at this pixel, frames shifted by fo
      const int cur_f = ::led_player::cur_f + fo, nf = nf_ + fo, prev_f = ::led_player::prev_f + fo, n2 = n2_ + fo;
      const float a = px16(cur_f, x, y, c) * sa;
      float v = a;
      if (tr) {
        const float b = px16(nf, x, y, c) * sb;
        if (hdr->ease == SPLINE)                         // "smooth"
          v = catmull(px16(prev_f, x, y, c) * sa, a, b, px16(n2, x, y, c) * sb, t);
        else
          v = a + (b - a) * (hdr->ease == INOUT ? ease(t) : t);
      }
      return v;
    };
    {
      const VarState &vs = vstate[0];
      for (int c = 0; c < 3; c++) {
        const float vb = base_val(vfoff(vs.cur), c);
        vc[c] = vs.w >= 1.f ? vb : base_val(vfoff(vs.prev), c) + (vb - base_val(vfoff(vs.prev), c)) * vs.w;
      }
    }
    // layers, then overlays over the base
    for (int oi = 1; oi < n_layers; oi++) {
      const int i = lay_order[oi];
      const Layer &l = lay[i];
      if (l.vis <= 0.f)
        continue;
      const int p_ = idx(x, y);
      const VarState &vs = vstate[i];
      // the layer over vc with the frames / clip buffer of one variant
      auto over = [&](int fo, float (*cb)[4], float *out) {
        const bool ca = l.cur <= -2;
        const int fa = ca ? l.cur : l.cur + fo, fb = l.nxt >= 0 ? l.nxt + fo : -1;
        const float aa = (ca ? cb[p_][3] : alpha_of(fa, x, y)) * l.vis;
        const float ab = (fb >= 0 ? alpha_of(fb, x, y) : 0.f) * l.vis;
        for (int c = 0; c < 3; c++) {
          if (aa == 0.f && (ab == 0.f || lt[i] == 0.f)) {
            out[c] = vc[c];
            continue;
          }
          const float A = vc[c] + ((ca ? cb[p_][c] : px16(fa, x, y, c)) * llev_a[i] / lhw - vc[c]) * aa;
          const float B = fb >= 0 ? vc[c] + (px16(fb, x, y, c) * llev_b[i] / lhw - vc[c]) * ab : vc[c];
          out[c] = A + (B - A) * lt[i];
        }
      };
      float o1[3];
      over(vfoff(vs.cur), clip_buf[i], o1);
      if (vs.w < 1.f) {
        float o0[3];
        over(vfoff(vs.prev), vcoff(vs.prev) != vcoff(vs.cur) ? clip_buf2[i] : clip_buf[i], o0);
        for (int c = 0; c < 3; c++)
          vc[c] = o0[c] + (o1[c] - o0[c]) * vs.w;
      } else {
        for (int c = 0; c < 3; c++)
          vc[c] = o1[c];
      }
    }
    for (int i = 0; i < MAX_ACTIVE; i++) {
      const Inst &o = act[i];
      if (!o.on)
        continue;
      const int p_ = idx(x, y);
      const bool ca = o.cur <= -2;
      const float aa = ca ? clip_buf[MAX_LAYERS + i][p_][3] : (o.cur >= 0 ? alpha_of(o.cur, x, y) : 0.f);
      const float ab = o.nxt >= 0 ? alpha_of(o.nxt, x, y) : 0.f;
      if (aa == 0.f && (ab == 0.f || ot[i] == 0.f))
        continue;
      for (int c = 0; c < 3; c++) {
        const float ac = ca ? clip_buf[MAX_LAYERS + i][p_][c] : (o.cur >= 0 ? px16(o.cur, x, y, c) : 0.f);
        const float A = aa > 0.f ? vc[c] + (ac * lev_a[i] / lhw - vc[c]) * aa : vc[c];
        const float B = ab > 0.f ? vc[c] + (px16(o.nxt, x, y, c) * lev_b[i] / lhw - vc[c]) * ab : vc[c];
        vc[c] = A + (B - A) * ot[i];
      }
    }
    if (sw_on && lhw) {
      const float swk = sw_mix(x, y, p, swt);
      for (int c = 0; c < 3; c++)
        vc[c] = sw_snap[p][c] * sw_lev / lhw * (1.f - swk) + vc[c] * swk;
    }
    for (int c = 0; c < 3; c++)
      sw_last[p][c] = vc[c];
    if (sfac < 1.f)                     // the steps below level 1: the colours scaled down
      for (int c = 0; c < 3; c++)
        vc[c] *= sfac;
    for (int c = 0; c < 3; c++)
      fin[y][x][c] = vc[c];
  }
  // light bleeding over the canvas (owner 2026-11-22): every pixel also shows a share of its
  // neighbours (side, diagonal) and of the whole picture's glow; subtract what will arrive so
  // the canvas shows closer to the intended colour (never below 0 - light can't be taken away)
  // It is a system - a dimmer neighbour bleeds less back: drive = target - K * drive, solved by
  // 3 passes from drive = target, clamped at 0. K = near: xt_near * e^(-(d^2 - 1) / 2) per pixel
  // at distance d, 2 rows around (owner 2026-11-23: the 3rd ring is ~2 % of the neighbours' light; separable: a 5-tap gauss along the rows, then the columns), + reflections:
  // xt_refl * the mean of the picture.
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
  for (int p = 0; p < it.size() && p < N; p++) {
    const int x = LP_LED_XY[p] % W, y = LP_LED_XY[p] / W;
    const float (&src)[3] = xtalk_on ? drv[y][x] : fin[y][x];
    float vc[3] = {src[0], src[1], src[2]};
    // rounded to 8 bits, no dithering (owner 2026-11-23: 25 fps is too slow for temporal
    // dithering - the 16-frame cycle read as a blink, worst at the bottom of the scale)
    uint8_t o8[3];
    for (int c = 0; c < 3; c++) {
      const int32_t v16 = std::max<int32_t>(0, std::min<int32_t>(65535, (int32_t) vc[c] + 128));
      const int v8 = v16 >> 8;
      o8[c] = (uint8_t) v8;
    }
    it[p] = esphome::Color(o8[0], o8[1], o8[2]);
  }
  sw_last_lev = lhw;
  sw_have = true;
}

}  // namespace led_player
