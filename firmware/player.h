// Scene library + player glue for an LED picture (grid, strip and layout from device_config.h).
//
// Library: the raw flash partition "frames" (partitions.csv), memory-mapped (read-only).
//   [0, 8 KB)  directory: magic "LDIR", count, entries {name[32], offset, size}; a copy in RAM
//   [8 KB, …)  scene files (.lps, LPS2: docs/format.md), as uploaded
// Uploads are written into the free space after the files, a removal moves the later files
// down in flash, the directory sector is written last.
//
// Player (2026-11-27, scene format v2): the portable core in components/lp_core (lp::Player) runs
// the scene; this file only feeds it. play() = Player::load(the file's bytes in the map): the core
// copies everything it needs into RAM at load (no pointers into the map stay, so moving the
// library in flash does not touch what plays). Every frame (the "Picture" effect, 25 fps):
// step(elapsed) + render() -> the visible W x H in 8.8 linear RGB + the scene's brightness shift.
// Here: the brightness path (the slider's base x mod_ratio^shift -> the strip's hardware level +
// a colour factor), the switch between scenes (crossfade / wipes from the old one's last frame),
// rounding to 8 bits, the LED order. The same core runs in the emulator (WASM) and tools/lpsim.
#pragma once
#include <vector>
#include <string>
#include <cstring>
#include <cstdint>
#include <cmath>
#include <algorithm>
#include "esp_partition.h"
#include "esp_heap_caps.h"
#include "esp_random.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/queue.h"
#include "freertos/semphr.h"
#include "esphome/core/log.h"
#include "esphome/core/hal.h"
#include "esphome/core/application.h"
#include "esphome/components/light/addressable_light.h"
#include "esphome/components/lp_core/lp_scene.h"
#include "miniz.h"  // esp_rom: tinfl_decompress lives in the chip ROM
#include <mutex>
#include <map>
#include <functional>
#include "esphome/components/web_server_base/web_server_base.h"

namespace led_player {

static const char *const TAG = "led_player";
// the device (grid, LED order, brightness scale): device_config.h written by tools/build.py
#ifndef LP_W
#error "include the generated device_config.h before player.h (tools/build.py does)"
#endif
static const int W = LP_W, H = LP_H, N = LP_N;
static const uint32_t DIR_MAGIC = 0x5249444C;   // "LDIR"
static const size_t DIR_SIZE = 8192;
static const int NAME_LEN = 32;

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
#pragma pack(pop)

static const int MAX_ENTRIES = (DIR_SIZE - sizeof(Dir)) / sizeof(Entry);

// ---------------------------------------------------------------- library

// 2026-11-26 (owner: more frames): no PSRAM mirror of the partition. The directory (8 KB) is kept
// in RAM; the scenes are read straight from flash through a memory map (esp_partition_mmap, the
// flash cache), uploads are written straight into the partition.
// Writing flash invalidates the cache of the written range (esp_flash), the map stays valid.
static uint8_t *lib = nullptr;              // the directory sector, in RAM
static const uint8_t *lib_map = nullptr;    // the whole partition, read-only, memory-mapped
static esp_partition_mmap_handle_t lib_map_h;
static size_t lib_cap = 0;
static size_t stage_size = 0, stage_at = 0; // the upload being written: size, partition offset
static bool stage_ok = false;
static char stage_name[NAME_LEN] = {0};
static const char *stage_err = "no upload started";          // why upload_begin did not start (upload_end reports it)
// result of the last upload for led-picture/led.py: "<seq> <name>: ok, <free> KB free" or an error
static std::string last_status;
static uint32_t upload_seq = 0;
static const size_t SECTOR = 4096;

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
  ESP_LOGI(TAG, "Library: %u scene(s), %u of %u KB", (unsigned) dir()->count,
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
  ESP_LOGI(TAG, "Library saved: %u scene(s), %u KB", (unsigned) dir()->count,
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
  return ok;   // what plays is a copy in RAM (the core copies at load): nothing to re-point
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
  stage_err = "no library (flash partition)";
  if (!init())
    return;
  memset(stage_name, 0, NAME_LEN);
  strncpy(stage_name, name.c_str(), NAME_LEN - 1);
  if (size <= 0) {
    stage_err = "bad size";
    return;
  }
  // the new copy goes next to the old one of the same name (if any): the old one is dropped only
  // in upload_end, after the new one is checked (2026-11-27: never lose a good copy to a bad upload)
  stage_at = used_size();
  if (stage_at + (size_t) size > lib_cap) {
    stage_err = "no space in the library: delete an animation first";
    return;
  }
  if (!clear_from(stage_at, stage_at + size)) {
    ESP_LOGE(TAG, "upload: can't erase flash");
    stage_err = "flash erase failed";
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

// ---------------------------------------------------------------- scene files (LPS2)

// the core's inflate hook: the zlib inflater in the ESP32-S3 ROM (tinfl), as the old player used.
// One decompressor (~11 KB), allocated once before the first load: a clip that starts inflates
// inside step() on the render path, which must not allocate.
static tinfl_decompressor *inflater = nullptr;
inline bool inflater_ready() {
  if (inflater == nullptr)
    inflater = (tinfl_decompressor *) heap_caps_malloc(sizeof(tinfl_decompressor), MALLOC_CAP_8BIT);
  return inflater != nullptr;
}
inline bool rom_inflate(const uint8_t *src, size_t n, uint8_t *dst, size_t dst_len) {
  if (inflater == nullptr)
    return false;
  tinfl_init(inflater);
  size_t in_len = n, out_len = dst_len;
  const tinfl_status st = tinfl_decompress(inflater, src, &in_len, dst, dst, &out_len,
                                           TINFL_FLAG_PARSE_ZLIB_HEADER | TINFL_FLAG_USING_NON_WRAPPING_OUTPUT_BUF);
  return st == TINFL_STATUS_DONE && out_len == dst_len;
}

// the header only: magic, version, the grid it was made for (docs/format.md, 20 bytes)
inline bool check_header(const uint8_t *b, size_t len, std::string &err) {
  if (len < lp::HEADER_SIZE || memcmp(b, "LPS2", 4) != 0) {
    err = "not an LPS2 scene (build it with tools/scenes.py)";
    return false;
  }
  const unsigned version = b[4] | (b[5] << 8);
  if (version != 2) {
    err = "LPS2 version " + std::to_string(version) + ", this firmware reads 2";
    return false;
  }
  if (b[6] != W || b[7] != H) {
    err = "made for " + std::to_string(b[6]) + "x" + std::to_string(b[7]) + ", this picture is " +
          std::to_string(W) + "x" + std::to_string(H);
    return false;
  }
  return true;
}

// the whole file: the header, then a full load on a scratch player (so a broken file never
// replaces a good one)
// Memory (2026-11-27): the core allocates with new / std::vector, and with no exceptions running
// out of memory aborts (a reboot). So what a scene needs is checked before it is allocated, against
// the PSRAM left (the scene that plays stays alive meanwhile): before parsing, the header's raw size
// (the inflated body, one block, plus about as much again for the parsed scene and the modifier pixel
// lists it expands, capped by the core); once parsed, the exact bytes the load and the first render
// allocate (lp::Player::needed: pools, static-run buffers, the clip buffer as its largest block). A
// scene that does not fit is refused, oom = true.
static const size_t MEM_MARGIN = 96 * 1024;   // left for Wi-Fi, the web server, the API
inline bool mem_fits(size_t block, size_t total, std::string &err) {
  const size_t big = heap_caps_get_largest_free_block(MALLOC_CAP_SPIRAM);
  const size_t avail = heap_caps_get_free_size(MALLOC_CAP_SPIRAM);
  if (block + MEM_MARGIN <= big && total + MEM_MARGIN <= avail)
    return true;
  err = "not enough memory: the scene needs " + std::to_string((total + 1023) / 1024) + " KB (one block of " +
        std::to_string((block + 1023) / 1024) + " KB), " + std::to_string(avail / 1024) + " KB free (largest block " +
        std::to_string(big / 1024) + " KB)";
  return false;
}

// header + memory checks + parse into `out` (nothing of the player is touched)
inline bool prepare(const uint8_t *b, size_t len, lp::Scene &out, std::string &err, bool &oom) {
  oom = false;
  if (!check_header(b, len, err))
    return false;
  const size_t raw = b[12] | (b[13] << 8) | (b[14] << 16) | ((size_t) b[15] << 24);
  if (raw > lp::MAX_RAW_SIZE) {
    err = "raw size exceeds the 1 MiB limit";
    return false;
  }
  if (!mem_fits(raw, 2 * raw + 4 * lp::MAX_MOD_PIXELS, err) || !inflater_ready()) {
    if (inflater == nullptr && err.empty())
      err = "not enough memory for the inflater";
    oom = true;
    return false;
  }
  lp::set_inflate(rom_inflate);
  if (!lp::parse_scene(b, len, out, err))
    return false;
  const lp::Player::Needed need = lp::Player::needed(out);
  if (!mem_fits(need.block, need.total, err)) {
    oom = true;
    return false;
  }
  return true;
}

// the whole file: the header, memory, a full parse (so a broken file never replaces a good one)
inline bool check_scene(const uint8_t *b, size_t len, std::string &err, bool *oom = nullptr) {
  lp::Scene s;
  bool o = false;
  const bool ok = prepare(b, len, s, err, o);
  if (oom)
    *oom = o;
  return ok;
}

inline bool upload_end(std::string &err) {
  const bool ok = upload_end_(err);
  stage_ok = false;
  char buf[128];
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
  if (!stage_ok) {
    err = stage_size == 0 ? stage_err : "flash write failed";
    return false;
  }
  // validated from flash before the directory changes (the HA path has had no whole body before)
  if (!check_scene(lib_map + stage_at, stage_size, err))
    return false;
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

static lp::Player player;
static lp::Frame frame;
static bool loaded = false;           // the player holds a scene
static std::string current;

// ---- values (owner 2026-11-18): key=value pairs set from HA (action "flags") or over HTTP
// (/api/flags?set=season=winter,rain&clear=sunny); the scene's conditions and params read them
// (Player::set_value). Kept here as text too: the "Flags" sensor and a new scene get them all.
static std::map<std::string, std::string> vals;     // key -> value, what HA / HTTP set
static std::map<std::string, std::string> pushed;   // what the player has now
static std::mutex flag_mx;
// hand the player what changed since the last push (the caller holds flag_mx)
inline void values_push_() {
  if (!loaded)
    return;
  for (auto &kv : pushed)
    if (!vals.count(kv.first))
      player.clear_value(kv.first);
  for (auto &kv : vals) {
    auto it = pushed.find(kv.first);
    if (it == pushed.end() || it->second != kv.second)
      player.set_value(kv.first, kv.second);
  }
  pushed = vals;
}
inline void values_push() {
  std::lock_guard<std::mutex> lk(flag_mx);
  values_push_();
}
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
  values_push_();
}
inline std::string flags_text() {
  std::lock_guard<std::mutex> lk(flag_mx);
  std::string t;
  for (auto &kv : vals)
    t += (t.empty() ? "" : ",") + kv.first + "=" + kv.second;
  return t.empty() ? std::string("-") : t;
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
static uint8_t sw_kind = SW_FADE;
static uint16_t sw_rank[N];   // uint16: grids over 255 LEDs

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

inline bool play(const std::string &name) {
  if (!init())
    return false;
  int i = find(name);
  if (i < 0) {
    ESP_LOGW(TAG, "No scene '%s'", name.c_str());
    return false;
  }
  const uint8_t *b = data_area() + entries()[i].offset;
  const size_t len = entries()[i].size;
  std::string err;
  bool oom;
  // parsed (and its memory checked) aside: a failure leaves the player as it was
  lp::Scene s;
  if (!prepare(b, len, s, err, oom)) {
    ESP_LOGE(TAG, "'%s': %s", name.c_str(), err.c_str());
    return false;
  }
  player.load_scene(std::move(s));
  player.set_warm_tick([] { esphome::App.feed_wdt(); });   // the warmup (first frame) may outlast the watchdog's patience
  loaded = true;
  {
    std::lock_guard<std::mutex> lk(flag_mx);
    pushed.clear();                    // a new scene starts with no values: give it all of them
    values_push_();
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
  current = name;
  ESP_LOGI(TAG, "Playing '%s': %u layer(s), %u object(s), clip buffer %u KB", name.c_str(),
           (unsigned) player.scene().layers.size(), (unsigned) player.object_count(),
           (unsigned) (player.clip_capacity() / 1024));
  return true;
}

inline bool remove(const std::string &name) {
  if (!init())
    return false;
  int i = find(name);
  if (i < 0)
    return false;
  if (name == current) {
    loaded = false;
    current.clear();
  }
  const bool moved = remove_entry(i);
  return save_dir() && moved;
}

// ---------------------------------------------------------------- HTTP API (docs/http-api.md)
// On the board's web server (port 80), for led.py / flags.py / anything on the LAN:
//   GET /api/status, GET /api/list, POST /api/upload?name=N (body: the .lps file, octet-stream),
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
              ",\"w\":" + std::to_string(W) + ",\"h\":" + std::to_string(H) + ",\"version\":\"LPS2\"" +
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
    bool oom = false;
    if (!check_scene(c.body, c.size, err, &oom)) {
      c.reply = api_err(c, oom ? 413 : 400, err);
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


// ---------------------------------------------------------------- render

// crosstalk compensation (owner 2026-11-22): on / off and the shares (fractions), set from HA
// every frame; the core does the compensation (Player::set_crosstalk, q8 shares)
static bool xtalk_on = true;
static float xt_near = .05f, xt_refl = .03f;

// render time (core step + render + this glue), us: the max of the minute being measured, and
// of the last whole minute (the "Render time" sensor); steady frames only, the frame that loads a scene is not in it
static uint32_t render_us_max = 0, render_us_minute = 0, render_us_t = 0;

template<typename Strip> inline void render(esphome::light::AddressableLight &it, Strip *strip) {
  if (!loaded || strip == nullptr) {
    for (int p = 0; p < it.size(); p++)
      it[p] = esphome::Color::BLACK;
    return;
  }
  const int64_t t_start = esp_timer_get_time();
  uint32_t now = esphome::millis();
  // the effect was not running (light off) for a while: carry on from where the scene stood
  // instead of racing through the missed time, and do not crossfade from the stale last frame
  static uint32_t last_render = 0;
  uint32_t dt = now - last_render;
  if (last_render == 0 || dt > 1000) {
    dt = 0;
    sw_have = sw_on = false;
  }
  last_render = now;
  player.set_crosstalk(xtalk_on, (int) lroundf(xt_near * 256.f), (int) lroundf(xt_refl * 256.f));
  // the first frame of a scene (or after a reseed) also loads it: the core steps the warmup there. That is a
  // load, not a frame: it is logged apart and kept out of the frame time below
  const bool loading = !player.ready();
  player.step(dt);
  player.render(frame);
  if (loading) {
    // the load (the warmup) took real time: the switch and the next frame's dt count from its end, or a load
    // over a second dropped the switch (the next frame saw a gap) and a shorter one ate part of it
    const uint32_t after = esphome::millis();
    sw_t0 += after - now;
    last_render = after;
    now = after;
    ESP_LOGD(TAG, "scene load ms: %u ('%s' warmup %u ms in %u ms steps)",
             (unsigned) ((esp_timer_get_time() - t_start) / 1000), current.c_str(),
             (unsigned) player.scene().warmup_ms, (unsigned) player.scene().warmup_step_ms);
  }
  if (frame.w != W || frame.h != H || frame.px.size() < (size_t) N * 3) {
    for (int p = 0; p < it.size(); p++)
      it[p] = esphome::Color::BLACK;
    return;
  }
  // the brightness scale (owner 2026-11-23): the slider's brightness B (in units of level 1 at
  // full colour) x MOD_RATIO per step of the scene's shift (level_shift_q8 / 256: day +1, night -1,
  // a lightning flash ...; the core fades it). split(): B -> the hardware level (base, fractional
  // where the colours fill in between levels) and a colour factor below level 1.
  float base = 0.f, sfac = 0.f;
  if (strip->base_b() > 0.f) {
    int lv;
    const float b = strip->base_b() * powf(strip->mod_ratio(), frame.level_shift_q8 / 256.f);
    strip->split(b, lv, sfac);
    base = b < 1.f ? 1.f : lv * sfac;   // >= 1: the level with the fill as a fraction of it
    if (b >= 1.f)
      sfac = 1.f;
  }
  const float la = base ? std::max(1.f, std::min(31.f, base)) : 0.f;
  int lhw = (int) ceilf(la - 1e-4f);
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
  const float sa = lhw ? la / lhw : 0.f;
  for (int p = 0; p < it.size() && p < N; p++) {
    const int x = LP_LED_XY[p] % W, y = LP_LED_XY[p] / W;   // the LED's pixel (build.py: layout)
    const uint16_t *src = &frame.px[(size_t) (y * W + x) * 3];
    float vc[3];
    for (int c = 0; c < 3; c++)
      vc[c] = src[c] * sa;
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
    // rounded to 8 bits, no dithering (owner 2026-11-23: 25 fps is too slow for temporal
    // dithering - the 16-frame cycle read as a blink, worst at the bottom of the scale)
    uint8_t o8[3];
    for (int c = 0; c < 3; c++)
      o8[c] = (uint8_t) (std::max<int32_t>(0, std::min<int32_t>(65535, (int32_t) vc[c] + 128)) >> 8);
    it[p] = esphome::Color(o8[0], o8[1], o8[2]);
  }
  sw_last_lev = lhw;
  sw_have = true;
  const uint32_t us = (uint32_t) (esp_timer_get_time() - t_start);
  if (!loading)
    render_us_max = std::max(render_us_max, us);
  if ((uint32_t) (now - render_us_t) >= 60000) {
    render_us_minute = render_us_max;
    ESP_LOGD(TAG, "render us: max %u over the last minute", (unsigned) render_us_max);
    render_us_max = 0;
    render_us_t = now;
  }
}

}  // namespace led_player
