#include "lp_format.h"

#include <stdio.h>
#include <string.h>

namespace lp {

static InflateFn g_inflate = nullptr;
void set_inflate(InflateFn fn) { g_inflate = fn; }

namespace {

uint32_t rd16(const uint8_t *p) { return p[0] | (p[1] << 8); }
uint32_t rd24(const uint8_t *p) { return p[0] | (p[1] << 8) | (p[2] << 16); }
uint32_t rd32(const uint8_t *p) { return p[0] | (p[1] << 8) | (p[2] << 16) | ((uint32_t) p[3] << 24); }

bool fail(std::string &err, const char *msg) {
  err = msg;
  return false;
}

bool parse_layr(const uint8_t *p, size_t n, Scene &s, std::string &err) {
  size_t i = 0;
  while (i + 3 <= n) {
    uint8_t kind = p[i];
    size_t len = rd16(p + i + 1);
    i += 3;
    if (i + len > n) return fail(err, "LAYR record overruns section");
    if (kind == 1) {
      if (len < 4) return fail(err, "LAYR record too short");
      Layer l;
      l.z = (int16_t) rd16(p + i);
      l.cond = (uint16_t) rd16(p + i + 2);
      s.layers.push_back(std::move(l));
    }  // unknown kind: skipped (newer format)
    i += len;
  }
  return true;
}

bool parse_maps(const uint8_t *p, size_t n, Scene &s, std::string &err) {
  size_t i = 0;
  size_t want = (size_t) s.cw() * s.ch() * 4;
  while (i + 3 <= n) {
    uint8_t kind = p[i];
    size_t len = rd16(p + i + 1);
    i += 3;
    if (i + len > n) return fail(err, "MAPS record overruns section");
    if (kind == 1) {
      if (len != 5 + want) return fail(err, "MAPS record size does not match canvas");
      unsigned li = p[i];
      if (li >= s.layers.size()) return fail(err, "MAPS record names an unknown layer");
      MapState m;
      m.cond = (uint16_t) rd16(p + i + 1);
      m.fade_ms = (uint16_t) rd16(p + i + 3);
      m.rgba.assign(p + i + 5, p + i + 5 + want);
      s.layers[li].states.push_back(std::move(m));
    }
    i += len;
  }
  return true;
}

}  // namespace

bool parse_scene(const uint8_t *data, size_t len, Scene &out, std::string &err) {
  if (len < 4 || memcmp(data, "LPS2", 4) != 0) {
    char m[96];
    unsigned char c[4] = {0, 0, 0, 0};
    for (size_t k = 0; k < 4 && k < len; k++) c[k] = (data[k] >= 32 && data[k] < 127) ? data[k] : '?';
    snprintf(m, sizeof m, "bad magic '%c%c%c%c' (expected 'LPS2')", c[0], c[1], c[2], c[3]);
    err = m;
    return false;
  }
  if (len < HEADER_SIZE) return fail(err, "file shorter than the header");
  unsigned version = rd16(data + 4);
  if (version != 2) {
    char m[64];
    snprintf(m, sizeof m, "unsupported version %u", version);
    err = m;
    return false;
  }
  Scene s;
  s.w = data[6];
  s.h = data[7];
  s.seed = rd32(data + 8);
  uint32_t raw = rd32(data + 12);
  s.margin = data[16];
  if (s.w == 0 || s.h == 0) return fail(err, "zero scene size");
  if (raw > MAX_RAW_SIZE) return fail(err, "raw size exceeds the 1 MiB limit");
  if (!g_inflate) return fail(err, "no inflate function installed");
  std::vector<uint8_t> body(raw);
  if (raw && !g_inflate(data + HEADER_SIZE, len - HEADER_SIZE, body.data(), raw))
    return fail(err, "zlib body is corrupt");

  size_t i = 0;
  // sections: MAPS needs LAYR first; the writer orders them, so one pass is enough
  while (i < raw) {
    if (i + 4 > raw) return fail(err, "truncated section header at end of body");
    uint8_t tag = body[i];
    size_t n = rd24(&body[i + 1]);
    i += 4;
    if (i + n > raw) return fail(err, "section overruns body");
    if (tag == TAG_LAYR) {
      if (!parse_layr(&body[i], n, s, err)) return false;
    } else if (tag == TAG_MAPS) {
      if (!parse_maps(&body[i], n, s, err)) return false;
    }  // other tags: later tasks; unknown tags: skipped
    i += n;
  }
  out = std::move(s);
  return true;
}

}  // namespace lp
