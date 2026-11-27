#include "lp_format.h"

#include <stdio.h>
#include <algorithm>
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
        if (!parse_q8(l.rhs.c_str(), l.num)) return fail(err, "COND literal: bad number");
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

// Target: u8 kind, 0 list (u16 n, n x (u16 x, u16 y)), 1 rect (u16 x, y, w, h), 2 mask (bitset over the
// canvas). All canvas coordinates; resolved to sorted unique pixel indices.
bool parse_target(const uint8_t *p, size_t n, size_t &used, const Scene &s, std::vector<uint32_t> &px,
                  std::string &err) {
  if (n < 1) return fail(err, "MODS target missing");
  const uint32_t cw = s.cw(), ch = s.ch();
  if (p[0] == 0) {
    if (n < 3) return fail(err, "MODS pixel list too short");
    size_t cnt = rd16(p + 1);
    if (n < 3 + cnt * 4) return fail(err, "MODS pixel list overruns record");
    for (size_t k = 0; k < cnt; k++) {
      uint32_t x = rd16(p + 3 + 4 * k), y = rd16(p + 5 + 4 * k);
      if (x >= cw || y >= ch) return fail(err, "MODS pixel outside the canvas");
      px.push_back(y * cw + x);
    }
    used = 3 + cnt * 4;
  } else if (p[0] == 1) {
    if (n < 9) return fail(err, "MODS rect too short");
    uint32_t x = rd16(p + 1), y = rd16(p + 3), w = rd16(p + 5), h = rd16(p + 7);
    if (!w || !h || x + w > cw || y + h > ch) return fail(err, "MODS rect outside the canvas");
    for (uint32_t yy = y; yy < y + h; yy++)
      for (uint32_t xx = x; xx < x + w; xx++) px.push_back(yy * cw + xx);
    used = 9;
  } else if (p[0] == 2) {
    size_t bytes = ((size_t) cw * ch + 7) / 8;
    if (n < 1 + bytes) return fail(err, "MODS mask too short");
    for (size_t i = 0; i < (size_t) cw * ch; i++)
      if (p[1 + (i >> 3)] & (1u << (i & 7))) px.push_back((uint32_t) i);
    used = 1 + bytes;
  } else {
    return fail(err, "MODS unknown target kind");
  }
  std::sort(px.begin(), px.end());
  px.erase(std::unique(px.begin(), px.end()), px.end());
  if (px.empty()) return fail(err, "MODS modifier targets no pixels");
  return true;
}

bool parse_mods(const uint8_t *p, size_t n, Scene &s, std::string &err) {
  size_t i = 0;
  while (i + 3 <= n) {
    uint8_t kind = p[i];
    size_t len = rd16(p + i + 1);
    i += 3;
    if (i + len > n) return fail(err, "MODS record overruns section");
    if (kind >= MOD_FLICKER && kind <= MOD_GLOW) {
      const uint8_t *q = p + i;
      size_t o = 1, used = 0;
      if (len < 2) return fail(err, "MODS record too short");
      Mod m;
      m.kind = kind;
      m.layer = q[0];
      if (m.layer >= s.layers.size()) return fail(err, "MODS record names an unknown layer");
      if (!parse_target(q + o, len - o, used, s, m.px, err)) return false;
      o += used;
      auto par = [&](Param &dst) {
        if (o >= len) return fail(err, "MODS record too short");
        if (!parse_param(q + o, len - o, used, dst, err)) return false;
        o += used;
        return true;
      };
      auto rgba = [&](int at) {
        if (o + 4 > len) return fail(err, "MODS record too short");
        memcpy(m.col + 4 * at, q + o, 4);
        o += 4;
        return true;
      };
      if (kind == MOD_FLICKER) {
        if (o >= len) return fail(err, "MODS record too short");
        m.mode = q[o++];
        if (m.mode == 0) {
          if (!par(m.p[0])) return false;
        } else if (m.mode == 1) {
          if (o >= len) return fail(err, "MODS record too short");
          m.ncol = q[o++];
          if (m.ncol < 1 || m.ncol > MAX_FLICKER_COLOURS) return fail(err, "MODS flicker: 1..8 colours");
          for (int k = 0; k < m.ncol; k++)
            if (!rgba(k)) return false;
        } else {
          return fail(err, "MODS flicker: unknown mode");
        }
        if (!par(m.p[1])) return false;
      } else if (kind == MOD_BLINK) {
        if (!par(m.p[0]) || !par(m.p[1]) || !par(m.p[2])) return false;
      } else if (kind == MOD_WAVE) {
        if (o >= len) return fail(err, "MODS record too short");
        m.dir = q[o++];
        if (m.dir > 3) return fail(err, "MODS wave: unknown direction");
        if (!par(m.p[0]) || !par(m.p[1])) return false;
        if (o >= len) return fail(err, "MODS record too short");
        m.mode = q[o++];
        if (m.mode == 0) {
          if (!par(m.p[2])) return false;
        } else if (m.mode == 1) {
          m.ncol = 1;
          if (!rgba(0)) return false;
        } else {
          return fail(err, "MODS wave: unknown mode");
        }
      } else if (kind == MOD_SWAY) {
        if (!par(m.p[0]) || !par(m.p[1])) return false;
      } else {
        if (o >= len) return fail(err, "MODS record too short");
        m.radius = q[o++];
        if (m.radius < 1 || m.radius > MAX_GLOW_RADIUS) return fail(err, "MODS glow: radius 1..4");
        if (!par(m.p[0])) return false;
      }
      if (o != len) return fail(err, "MODS record size mismatch");
      s.mods.push_back(std::move(m));
    }  // unknown kind: skipped (newer format)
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
  for (auto &m : s.mods)
    for (auto &p : m.p)
      if (badp(p)) return fail(err, "modifier param names an unknown value");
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
  // the writer orders sections VALS, COND, LAYR, MAPS, FX (each needs the earlier ones): one pass (MODS after LAYR, it names layers)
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
    } else if (tag == TAG_MODS) {
      if (!parse_mods(&body[i], n, s, err)) return false;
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
