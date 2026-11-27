// LPS2 reader. Layout: docs/format.md. No platform headers; inflate is pluggable.
#pragma once
#include <stddef.h>
#include <stdint.h>

#include <string>
#include <vector>

namespace lp {

// Inflate a zlib stream (RFC1950) of `n` bytes into exactly `dst_len` bytes. Host: zlib,
// firmware: ROM tinfl. Returns false on error.
typedef bool (*InflateFn)(const uint8_t *src, size_t n, uint8_t *dst, size_t dst_len);
void set_inflate(InflateFn fn);

enum : uint8_t {
  TAG_VALS = 1, TAG_COND = 2, TAG_LAYR = 3, TAG_MAPS = 4,
};

enum : uint16_t { NO_COND = 0xFFFF };

static const size_t HEADER_SIZE = 20;
static const uint32_t MAX_RAW_SIZE = 1u << 20;  // refuse bigger inflated bodies

struct MapState {
  uint16_t cond;
  uint16_t fade_ms;
  std::vector<uint8_t> rgba;  // canvas (W+2m) x (H+2m) x 4
};

struct Layer {
  int16_t z;
  uint16_t cond;
  std::vector<MapState> states;
};

struct Scene {
  int w = 0, h = 0, margin = 2;
  uint32_t seed = 0;
  std::vector<Layer> layers;
  int cw() const { return w + 2 * margin; }
  int ch() const { return h + 2 * margin; }
};

// Parse a whole file. On failure returns false and fills `err`.
bool parse_scene(const uint8_t *data, size_t len, Scene &out, std::string &err);

}  // namespace lp
