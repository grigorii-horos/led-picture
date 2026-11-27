#include "lp_format.h"

#include <stdio.h>
#include <stdlib.h>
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
      if (len >= 6) l.fade_ms = (uint16_t) rd16(p + i + 4);
      if (len > 6) {
        size_t used = 0;
        if (!parse_param(p + i + 6, len - 6, used, l.dy, err)) return false;
      }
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
      if (s.layers[li].states.size() >= MAX_STATES) return fail(err, "a layer has more than 8 map states");
      s.layers[li].states.push_back(std::move(m));
    }
    i += len;
  }
  return true;
}

bool parse_vals(const uint8_t *p, size_t n, Scene &s, std::string &err) {
  size_t i = 0;
  while (i + 3 <= n) {
    uint8_t kind = p[i];
    size_t len = rd16(p + i + 1);
    i += 3;
    if (i + len > n) return fail(err, "VALS record overruns section");
    if (kind == 1) {
      if (s.vals.size() >= (size_t) MAX_VALS) return fail(err, "more than 64 values");
      s.vals.emplace_back((const char *) p + i, len);
    }
    i += len;
  }
  return true;
}

bool parse_cond(const uint8_t *p, size_t n, Scene &s, std::string &err) {
  size_t i = 0;
  while (i + 3 <= n) {
    uint8_t kind = p[i];
    size_t len = rd16(p + i + 1);
    i += 3;
    if (i + len > n) return fail(err, "COND record overruns section");
    if (kind == 1) {  // literal: u8 op, u8 value, rhs text
      if (len < 2) return fail(err, "COND literal too short");
      if (s.lits.size() >= (size_t) MAX_LITS) return fail(err, "more than 32 literals");
      Lit l;
      l.op = p[i];
      l.vi = p[i + 1];
      l.rhs.assign((const char *) p + i + 2, len - 2);
      if (l.op > 5) return fail(err, "COND literal: unknown operator");
      if (l.vi >= s.vals.size()) return fail(err, "COND literal names an unknown value");
      if (l.op >= 2) {
        char *end = nullptr;
        l.num = strtof(l.rhs.c_str(), &end);
        if (end == l.rhs.c_str() || *end) return fail(err, "COND literal: bad number");
      }
      s.lits.push_back(std::move(l));
    } else if (kind == 2) {  // condition: u8 nalts, nalts x (u32 set, u32 clr)
      if (len < 1 || len != 1u + 8u * p[i]) return fail(err, "COND condition size mismatch");
      if (p[i] > COND_OR) return fail(err, "COND condition has more than 4 alternatives");
      Cond c;
      c.n = p[i];
      for (int a = 0; a < c.n; a++) {
        c.set[a] = rd32(p + i + 1 + 8 * a);
        c.clr[a] = rd32(p + i + 5 + 8 * a);
        if (s.lits.size() < 32 && ((c.set[a] | c.clr[a]) >> s.lits.size()))
          return fail(err, "COND condition uses an unknown literal");
      }
      s.conds.push_back(c);
    }
    i += len;
  }
  return true;
}

bool parse_fx(const uint8_t *p, size_t n, Scene &s, std::string &err) {
  size_t i = 0;
  while (i + 3 <= n) {
    uint8_t kind = p[i];
    size_t len = rd16(p + i + 1);
    i += 3;
    if (i + len > n) return fail(err, "FX record overruns section");
    if (kind == 1) {  // tint: i16 z, u16 cond, u16 fade_ms, rgba
      if (len != 10) return fail(err, "FX tint size mismatch");
      Tint t;
      t.z = (int16_t) rd16(p + i);
      t.cond = (uint16_t) rd16(p + i + 2);
      t.fade_ms = (uint16_t) rd16(p + i + 4);
      memcpy(t.rgba, p + i + 6, 4);
      s.tints.push_back(t);
    } else if (kind == 2) {  // scene brightness
      Param pr;
      size_t used = 0;
      if (!parse_param(p + i, len, used, pr, err)) return false;
      s.brights.push_back(std::move(pr));
    }
    i += len;
  }
  return true;
}

bool check_refs(const Scene &s, std::string &err) {
  auto bad = [&](uint16_t c) { return c != NO_COND && c >= s.conds.size(); };
  auto badp = [&](const Param &p) { return p.kind == 1 && p.vi >= s.vals.size(); };
  for (auto &l : s.layers) {
    if (bad(l.cond)) return fail(err, "layer names an unknown condition");
    if (badp(l.dy)) return fail(err, "layer param names an unknown value");
    for (auto &m : l.states)
      if (bad(m.cond)) return fail(err, "map state names an unknown condition");
  }
  for (auto &t : s.tints)
    if (bad(t.cond)) return fail(err, "tint names an unknown condition");
  for (auto &b : s.brights)
    if (badp(b)) return fail(err, "brightness names an unknown value");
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
  // the writer orders sections VALS, COND, LAYR, MAPS, FX (each needs the earlier ones): one pass
  while (i < raw) {
    if (i + 4 > raw) return fail(err, "truncated section header at end of body");
    uint8_t tag = body[i];
    size_t n = rd24(&body[i + 1]);
    i += 4;
    if (i + n > raw) return fail(err, "section overruns body");
    if (tag == TAG_VALS) {
      if (!parse_vals(&body[i], n, s, err)) return false;
    } else if (tag == TAG_COND) {
      if (!parse_cond(&body[i], n, s, err)) return false;
    } else if (tag == TAG_FX) {
      if (!parse_fx(&body[i], n, s, err)) return false;
    } else if (tag == TAG_LAYR) {
      if (!parse_layr(&body[i], n, s, err)) return false;
    } else if (tag == TAG_MAPS) {
      if (!parse_maps(&body[i], n, s, err)) return false;
    }  // other tags: later tasks; unknown tags: skipped
    i += n;
  }
  if (!check_refs(s, err)) return false;
  out = std::move(s);
  return true;
}

}  // namespace lp
