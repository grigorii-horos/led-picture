#include "lp_format.h"

#include <stdio.h>
#include <algorithm>
#include <stdlib.h>
#include <string.h>

namespace lp {

static InflateFn g_inflate = nullptr;
void set_inflate(InflateFn fn) { g_inflate = fn; }
bool inflate_bytes(const uint8_t *src, size_t n, uint8_t *dst, size_t dst_len) {
  return g_inflate && g_inflate(src, n, dst, dst_len);
}

namespace {

uint32_t rd16(const uint8_t *p) { return p[0] | (p[1] << 8); }
uint32_t rd24(const uint8_t *p) { return p[0] | (p[1] << 8) | (p[2] << 16); }
uint32_t rd32(const uint8_t *p) { return p[0] | (p[1] << 8) | (p[2] << 16) | ((uint32_t) p[3] << 24); }

bool fail(std::string &err, const char *msg) {
  err = msg;
  return false;
}

// a param, its ByValue points counted against the scene's cap (a param holds at most 255: what one parse
// allocates is bounded, the cap bounds all of them together)
bool scene_param(Scene &s, const uint8_t *p, size_t n, size_t &used, Param &out, std::string &err) {
  if (!parse_param(p, n, used, out, err)) return false;
  s.points += (uint32_t) out.pts.size();
  if (s.points > MAX_POINTS) return fail(err, "more than 4096 ByValue points");
  return true;
}

bool parse_layr(const uint8_t *p, size_t n, Scene &s, std::string &err) {
  size_t i = 0;
  while (i + 3 <= n) {
    uint8_t kind = p[i];
    size_t len = rd16(p + i + 1);
    i += 3;
    if (i + len > n) return fail(err, "LAYR record overruns section");
    if (kind == 1) {
      if (len < 4 || len == 5) return fail(err, len < 4 ? "LAYR record too short" : "LAYR record: fade_ms cut short");
      if (s.layers.size() >= (size_t) MAX_LAYERS) return fail(err, "more than 64 layers");
      Layer l;
      l.z = (int16_t) rd16(p + i);
      l.cond = (uint16_t) rd16(p + i + 2);
      if (len >= 6) l.fade_ms = (uint16_t) rd16(p + i + 4);
      l.sw = (uint16_t) s.cw();
      l.sh = (uint16_t) s.ch();
      if (len > 6) {
        size_t used = 0, o = 6;
        if (!scene_param(s, p + i + o, len - o, used, l.dy, err)) return false;
        o += used;
        if (o < len) {  // the sheet: param dx, u16 sw, u16 sh, i16 ox, i16 oy (all or none)
          if (!scene_param(s, p + i + o, len - o, used, l.dx, err)) return false;
          o += used;
          if (o + 8 != len) return fail(err, "LAYR sheet fields size mismatch");
          l.sw = (uint16_t) rd16(p + i + o);
          l.sh = (uint16_t) rd16(p + i + o + 2);
          l.ox = (int16_t) rd16(p + i + o + 4);
          l.oy = (int16_t) rd16(p + i + o + 6);
          if (!l.sw || !l.sh || (uint32_t) l.sw * l.sh > MAX_CANVAS_PX) return fail(err, "LAYR sheet: 1 .. 16382 pixels");
        }
      }
      s.layers.push_back(std::move(l));
    } else {
      s.warnings++;  // unknown record kind (a newer format): skipped, counted
    }
    i += len;
  }
  return true;
}

bool parse_maps(const uint8_t *p, size_t n, Scene &s, std::string &err) {
  size_t i = 0;
  while (i + 3 <= n) {
    uint8_t kind = p[i];
    size_t len = rd16(p + i + 1);
    i += 3;
    if (i + len > n) return fail(err, "MAPS record overruns section");
    if (kind == 1) {
      if (len < 1) return fail(err, "MAPS record size does not match the layer's sheet");
      unsigned li = p[i];
      if (li >= s.layers.size()) return fail(err, "MAPS record names an unknown layer");
      const size_t want = (size_t) s.layers[li].sw * s.layers[li].sh * 4;
      if (len != 5 + want) return fail(err, "MAPS record size does not match the layer's sheet");
      MapState m;
      m.cond = (uint16_t) rd16(p + i + 1);
      m.fade_ms = (uint16_t) rd16(p + i + 3);
      m.rgba.assign(p + i + 5, p + i + 5 + want);
      if (s.layers[li].states.size() >= MAX_STATES) return fail(err, "a layer has more than 8 map states");
      s.layers[li].states.push_back(std::move(m));
    } else {
      s.warnings++;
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
    } else {
      s.warnings++;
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
      if (l.vi < 0x80 && l.vi >= s.vals.size()) return fail(err, "COND literal names an unknown value");
      if (l.vi >= 0x80 && l.op == 1) return fail(err, "COND literal: '=' on a variable");  // vars are checked after EVNT
      if (l.op >= 2) {
        if (!parse_q8(l.rhs.c_str(), l.num)) return fail(err, "COND literal: bad number");
      }
      s.lits.push_back(std::move(l));
    } else if (kind == 2) {  // condition: u8 nalts, nalts x (u32 set, u32 clr)
      if (len < 1 || len != 1u + 8u * p[i]) return fail(err, "COND condition size mismatch");
      if (p[i] > COND_OR) return fail(err, "COND condition has more than 4 alternatives");
      if (s.conds.size() >= (size_t) MAX_CONDS) return fail(err, "more than 1024 conditions");
      Cond c;
      c.n = p[i];
      for (int a = 0; a < c.n; a++) {
        c.set[a] = rd32(p + i + 1 + 8 * a);
        c.clr[a] = rd32(p + i + 5 + 8 * a);
        // a bit at or above the literal count names a missing literal; with all 32 literals every bit is one
        // (and a 32-bit shift by 32 is undefined), so the check is skipped then
        if (s.lits.size() < 32 && ((c.set[a] | c.clr[a]) >> s.lits.size()))
          return fail(err, "COND condition uses an unknown literal");
      }
      s.conds.push_back(c);
    } else {
      s.warnings++;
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
      if (s.tints.size() >= (size_t) MAX_TINTS) return fail(err, "more than 64 tints");
      Tint t;
      t.z = (int16_t) rd16(p + i);
      t.cond = (uint16_t) rd16(p + i + 2);
      t.fade_ms = (uint16_t) rd16(p + i + 4);
      memcpy(t.rgba, p + i + 6, 4);
      s.tints.push_back(t);
    } else if (kind == 2) {  // scene brightness
      if (s.brights.size() >= (size_t) MAX_BRIGHTS) return fail(err, "more than 16 brightness records");
      Param pr;
      size_t used = 0;
      if (!scene_param(s, p + i, len, used, pr, err)) return false;
      s.brights.push_back(std::move(pr));
    } else {
      s.warnings++;
    }
    i += len;
  }
  return true;
}

// Target: u8 kind, 0 list (u16 n, n x (u16 x, u16 y)), 1 rect (u16 x, y, w, h), 2 mask (bitset over the
// sheet). All in the layer's sheet (cw x ch here); resolved to sorted unique pixel indices. An unknown kind (a newer
// format) sets `unknown`: the caller skips the whole record.
bool parse_target(const uint8_t *p, size_t n, size_t &used, uint32_t cw, uint32_t ch, std::vector<uint32_t> &px,
                  bool &unknown, std::string &err) {
  unknown = false;
  if (n < 1) return fail(err, "MODS target missing");
  if (p[0] == 0) {
    if (n < 3) return fail(err, "MODS pixel list too short");
    size_t cnt = rd16(p + 1);
    if (n < 3 + cnt * 4) return fail(err, "MODS pixel list overruns record");
    for (size_t k = 0; k < cnt; k++) {
      uint32_t x = rd16(p + 3 + 4 * k), y = rd16(p + 5 + 4 * k);
      if (x >= cw || y >= ch) return fail(err, "MODS pixel outside the layer's sheet");
      px.push_back(y * cw + x);
    }
    used = 3 + cnt * 4;
  } else if (p[0] == 1) {
    if (n < 9) return fail(err, "MODS rect too short");
    uint32_t x = rd16(p + 1), y = rd16(p + 3), w = rd16(p + 5), h = rd16(p + 7);
    if (!w || !h || x + w > cw || y + h > ch) return fail(err, "MODS rect outside the layer's sheet");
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
    unknown = true;
    return true;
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
      if (s.mods.size() >= (size_t) MAX_MODS) return fail(err, "more than 64 modifiers");
      Mod m;
      m.kind = kind;
      m.layer = q[0];
      if (m.layer >= s.layers.size()) return fail(err, "MODS record names an unknown layer");
      bool unknown = false;
      const Layer &ly = s.layers[m.layer];
      if (!parse_target(q + o, len - o, used, ly.sw, ly.sh, m.px, unknown, err)) return false;
      if (unknown) {  // a target kind of a newer format: the modifier is skipped, counted
        s.warnings++;
        i += len;
        continue;
      }
      o += used;
      // each target is at most the sheet; all of them together are capped (per-pixel state is sized from this)
      s.mod_px += (uint32_t) m.px.size();
      if (s.mod_px > MAX_MOD_PIXELS) return fail(err, "more than 65536 modifier pixels in all");
      auto par = [&](Param &dst) {
        if (o >= len) return fail(err, "MODS record too short");
        if (!scene_param(s, q + o, len - o, used, dst, err)) return false;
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
        if (o + 1 == len) {  // optional trailing byte: the axis (a param is never a single byte)
          m.axis = q[o++];
          if (m.axis > 1) return fail(err, "MODS sway: axis 0 (x) or 1 (y)");
        }
      } else {
        if (o >= len) return fail(err, "MODS record too short");
        m.radius = q[o++];
        if (m.radius < 1 || m.radius > MAX_GLOW_RADIUS) return fail(err, "MODS glow: radius 1..4");
        if (!par(m.p[0])) return false;
      }
      if (o != len) return fail(err, "MODS record size mismatch");
      s.mods.push_back(std::move(m));
    } else {
      s.warnings++;  // unknown kind (newer format): skipped, counted
    }
    i += len;
  }
  return true;
}


bool parse_obj(const uint8_t *q, size_t len, Scene &s, std::string &err) {
  const char *tooshort = "OBJS object too short";
  if (len < 21) return fail(err, tooshort);
  if (s.objs.size() >= (size_t) MAX_OBJS) return fail(err, "more than 128 objects");
  Obj o;
  o.spr = q[0];
  o.layer = q[1];
  o.cond = (uint16_t) rd16(q + 2);
  o.fade_ms = (uint16_t) rd16(q + 4);
  o.motion = q[6];
  o.blend = q[7];
  o.group = q[8];
  o.max_alive = q[9];
  o.follow = q[10];
  o.follow_mode = q[11];
  o.dx = (int32_t) rd32(q + 12);
  o.dy = (int32_t) rd32(q + 16);
  size_t nv = q[20], i = 21;
  for (size_t k = 0; k < nv; k++) {
    if (i + 6 > len) return fail(err, tooshort);
    Variant v;
    v.kind = q[i];
    i += 6;
    if (v.kind == 0) v.spr = q[i - 5];
    else if (v.kind == 1) memcpy(v.rgba, q + i - 4, 4);
    else {
      s.warnings++;  // a variant kind of a newer format: left out, the object keeps the others
      continue;
    }
    o.variants.push_back(v);
  }
  if (i >= len) return fail(err, tooshort);
  uint8_t bk = q[i++];
  size_t used = 0;
  auto par = [&](Param &dst) {
    if (i >= len) return fail(err, tooshort);
    if (!scene_param(s, q + i, len - i, used, dst, err)) return false;
    i += used;
    return true;
  };
  auto pts = [&](size_t min) {
    if (i >= len) return fail(err, tooshort);
    size_t n = q[i++];
    if (n < min || i + 8 * n > len || len - i - 8 * n > 1) return fail(err, "OBJS object: bad point list");
    if (len - i - 8 * n == 1) o.group2 = q[len - 1];  // optional trailing byte: the second group
    for (size_t k = 0; k < n; k++, i += 8) o.pts.push_back({(int32_t) rd32(q + i), (int32_t) rd32(q + i + 4)});
    return true;
  };
  if (bk == B_STILL) {
    if (i + 8 != len && i + 9 != len) return fail(err, "OBJS Still size mismatch");
    if (i + 9 == len) o.group2 = q[len - 1];
    o.pts.push_back({(int32_t) rd32(q + i), (int32_t) rd32(q + i + 4)});
    o.behav = B_STILL;
  } else if (bk == B_PASS) {
    if (i >= len) return fail(err, tooshort);
    uint8_t fl = q[i++];
    o.dir_any = fl & 1;
    o.flip = fl & 2;
    o.speed_spawn = fl & 4;
    o.flip_y = fl & 8;
    if (!par(o.speed) || !par(o.pause) || !pts(2)) return false;
    o.behav = B_PASS;
  } else if (bk == B_HOVER) {
    if (!par(o.speed) || !par(o.dwell) || !par(o.leave) || !par(o.away) || !pts(1)) return false;
    o.behav = B_HOVER;
  } else {
    o.behav = B_NONE;  // unknown behaviour: the object keeps its index, never spawns
    s.warnings++;
  }
  if (o.max_alive < 1 || o.max_alive > MAX_ALIVE) return fail(err, "OBJS object: max_alive 1..32");
  s.objs.push_back(std::move(o));
  return true;
}

// A fixed anchor is clamped to the line layer's sheet plus LINE_SLACK pixels around it, an object offset to the
// canvas size plus the slack either way: a line is drawn pixel by pixel, so a far anchor must not cost millions of steps.
void parse_anchor(const uint8_t *q, const Scene &s, unsigned layer, Anchor &a) {
  a.kind = q[0];
  a.obj = q[1];
  a.x = (int32_t) rd32(q + 2);
  a.y = (int32_t) rd32(q + 6);
  if (a.kind > 1) return;  // a newer anchor kind: the caller skips the line
  const int32_t S = LINE_SLACK * 256, cw = s.cw() * 256, ch = s.ch() * 256;
  if (a.kind == 0) {
    // an unknown layer is refused later (check_refs): the canvas then
    const int32_t sw = layer < s.layers.size() ? s.layers[layer].sw * 256 : cw;
    const int32_t sh = layer < s.layers.size() ? s.layers[layer].sh * 256 : ch;
    a.x = std::max(-S, std::min(a.x, sw + S));
    a.y = std::max(-S, std::min(a.y, sh + S));
  } else {
    a.x = std::max(-cw - S, std::min(a.x, cw + S));
    a.y = std::max(-ch - S, std::min(a.y, ch + S));
  }
}

bool parse_objs(const uint8_t *p, size_t n, Scene &s, std::string &err) {
  size_t i = 0;
  while (i + 3 <= n) {
    uint8_t kind = p[i];
    size_t len = rd16(p + i + 1);
    i += 3;
    if (i + len > n) return fail(err, "OBJS record overruns section");
    const uint8_t *q = p + i;
    if (kind == 1) {  // sprite: u8 phases, u16 phase_ms, u8 w, u8 h, rgba
      if (len < 5) return fail(err, "OBJS sprite too short");
      Sprite sp;
      sp.nph = q[0];
      sp.phase_ms = (uint16_t) rd16(q + 1);
      sp.w = q[3];
      sp.h = q[4];
      if (!sp.nph || !sp.w || !sp.h || len != 5u + 4u * sp.nph * sp.w * sp.h) return fail(err, "OBJS sprite size mismatch");
      if (s.sprites.size() >= (size_t) MAX_SPRITES) return fail(err, "more than 128 sprites");
      sp.rgba.assign(q + 5, q + len);
      s.sprites.push_back(std::move(sp));
    } else if (kind == 2) {  // group: param max
      if (s.groups.size() >= (size_t) MAX_GROUPS) return fail(err, "more than 32 groups");
      Group g;
      size_t used = 0;
      if (!scene_param(s, q, len, used, g.max, err)) return false;
      if (used < len) {  // optional second param: the minimum (an old file has none: 0)
        size_t u2 = 0;
        if (!scene_param(s, q + used, len - used, u2, g.min, err)) return false;
        if (used + u2 != len) return fail(err, "OBJS group size mismatch");
      }
      s.groups.push_back(std::move(g));
    } else if (kind == 3) {
      if (!parse_obj(q, len, s, err)) return false;
    } else if (kind == 4) {  // line: u8 layer, anchor a (10 bytes), anchor b, rgba
      if (len != 1 + 10 + 10 + 4) return fail(err, "OBJS line size mismatch");
      if (s.lines.size() >= (size_t) MAX_LINES) return fail(err, "more than 64 lines");
      Line l;
      l.layer = q[0];
      parse_anchor(q + 1, s, l.layer, l.a);
      parse_anchor(q + 11, s, l.layer, l.b);
      memcpy(l.rgba, q + 21, 4);
      if (l.a.kind > 1 || l.b.kind > 1) s.warnings++;  // a newer anchor kind: the line is skipped, counted
      else s.lines.push_back(l);
    } else {
      s.warnings++;  // unknown record kind: skipped, counted
    }
    i += len;
  }
  return true;
}

bool parse_psrc(const uint8_t *q, size_t len, Scene &s, std::string &err) {
  const char *tooshort = "PART source too short";
  if (len < 31) return fail(err, tooshort);
  if (s.psrcs.size() >= (size_t) MAX_PSRCS) return fail(err, "more than 32 particle sources");
  PSrc o;
  o.area = q[0];
  o.blend = q[1];
  o.motion = q[2];
  o.max_alive = q[3];
  o.follow = q[4];
  o.cond = (uint16_t) rd16(q + 5);
  o.dx = (int32_t) rd32(q + 7);
  o.dy = (int32_t) rd32(q + 11);
  o.rx = (uint16_t) rd16(q + 15);
  o.ry = (uint16_t) rd16(q + 17);
  o.rw = (uint16_t) rd16(q + 19);
  o.rh = (uint16_t) rd16(q + 21);
  o.melt_ms = (uint16_t) rd16(q + 23);
  o.relaunch_vi = q[25];
  o.relaunch_thr = (int32_t) rd32(q + 26);
  o.ncol = q[30];
  if (o.ncol < 1 || o.ncol > MAX_PART_COLOURS) return fail(err, "PART source: 1..8 colours");
  size_t i = 31;
  if (i + 4u * o.ncol > len) return fail(err, tooshort);
  memcpy(o.col, q + i, 4u * o.ncol);
  i += 4u * o.ncol;
  size_t used = 0;
  for (Param *pr : {&o.rate, &o.velocity, &o.drift, &o.wobble, &o.life, &o.lie_ms}) {
    if (i >= len) return fail(err, tooshort);
    if (!scene_param(s, q + i, len - i, used, *pr, err)) return false;
    i += used;
  }
  if (i >= len) return fail(err, tooshort);
  size_t np = q[i++];
  if (np < 1 || np > (size_t) MAX_PLANES) return fail(err, "PART source: 1..8 planes");
  if (i + 17 * np > len) return fail(err, "PART source size mismatch");
  for (size_t k = 0; k < np; k++, i += 17) {
    Plane pl;
    pl.layer = q[i];
    pl.share = (uint16_t) rd16(q + i + 1);
    pl.surface = q[i + 3];
    pl.scatter = q[i + 4];
    pl.size = (int32_t) rd32(q + i + 5);
    pl.speed = (int32_t) rd32(q + i + 9);
    pl.bright = (int32_t) rd32(q + i + 13);
    if (pl.scatter > 1) return fail(err, "PART plane: unknown landing mode");
    if (!pl.share) return fail(err, "PART plane: share 0");
    if (pl.size < 0 || pl.speed < 0 || pl.bright < 0) return fail(err, "PART plane: negative multiplier");
    o.share_total += pl.share;
    o.planes.push_back(pl);
  }
  // optional tail: param fade_in [, param relaunch velocity] [, u8 axis] (a param is never a single byte)
  if (i < len && len - i != 1) {
    if (!scene_param(s, q + i, len - i, used, o.fade_in, err)) return false;
    i += used;
  }
  if (i < len && len - i != 1) {
    if (!scene_param(s, q + i, len - i, used, o.rvel, err)) return false;
    i += used;
    o.has_rvel = true;
  }
  if (i + 1 == len) {
    o.axis = q[i++];
    if (o.axis > 1) return fail(err, "PART source: axis 0 (vertical) or 1 (horizontal)");
  }
  if (i != len) return fail(err, "PART source size mismatch");
  s.psrcs.push_back(std::move(o));
  return true;
}

bool parse_part(const uint8_t *p, size_t n, Scene &s, std::string &err) {
  size_t i = 0;
  const size_t cbytes = ((size_t) s.cw() * s.ch() + 7) / 8;
  while (i + 3 <= n) {
    uint8_t kind = p[i];
    size_t len = rd16(p + i + 1);
    i += 3;
    if (i + len > n) return fail(err, "PART record overruns section");
    if (kind == 1) {  // surface: u16 max_lying, bitset over its sheet [, u16 w, u16 h] (absent: the canvas)
      Surface sf;
      sf.w = (uint16_t) s.cw();
      sf.h = (uint16_t) s.ch();
      if (len != 2 + cbytes) {
        if (len < 6) return fail(err, "PART surface size does not match its sheet");
        sf.w = (uint16_t) rd16(p + i + len - 4);
        sf.h = (uint16_t) rd16(p + i + len - 2);
        if (!sf.w || !sf.h || (uint32_t) sf.w * sf.h > MAX_CANVAS_PX) return fail(err, "PART surface: sheet 1 .. 16382 pixels");
        if (len != 2 + ((size_t) sf.w * sf.h + 7) / 8 + 4) return fail(err, "PART surface size does not match its sheet");
      }
      const size_t bytes = ((size_t) sf.w * sf.h + 7) / 8;
      sf.max_lying = (uint16_t) rd16(p + i);
      if (sf.max_lying < 1 || sf.max_lying > MAX_LYING) return fail(err, "PART surface: max_lying 1..255");
      sf.bits.assign(p + i + 2, p + i + 2 + bytes);
      if (s.surfs.size() >= (size_t) MAX_SURFS) return fail(err, "more than 16 surfaces");
      s.surfs.push_back(std::move(sf));
    } else if (kind == 2) {
      if (!parse_psrc(p + i, len, s, err)) return false;
    } else {
      s.warnings++;
    }
    i += len;
  }
  return true;
}

bool parse_evnt(const uint8_t *p, size_t n, Scene &s, std::string &err) {
  size_t i = 0;
  while (i + 3 <= n) {
    uint8_t kind = p[i];
    size_t len = rd16(p + i + 1);
    i += 3;
    if (i + len > n) return fail(err, "EVNT record overruns section");
    if (kind == 1) {  // variable: i32 rest, name
      if (len < 5) return fail(err, "EVNT variable too short");
      if (s.vars.size() >= (size_t) MAX_VARS) return fail(err, "more than 32 variables");
      Var v;
      v.rest = (int32_t) rd32(p + i);
      v.name.assign((const char *) p + i + 4, len - 4);
      s.vars.push_back(std::move(v));
    } else if (kind == 2) {  // event: u16 cond, u8 var, i32 to, u32 every lo/hi, rise, hold lo/hi, fall, chance
                             // [, u8 flags, u8 group, u16 weight]
      if (len != 35 && len != 39) return fail(err, "EVNT event size mismatch");
      if (s.events.size() >= (size_t) MAX_EVENTS) return fail(err, "more than 64 events");
      Event e;
      e.cond = (uint16_t) rd16(p + i);
      e.var = p[i + 2];
      e.to = (int32_t) rd32(p + i + 3);
      uint32_t *f[7] = {&e.every_lo, &e.every_hi, &e.rise_ms, &e.hold_lo, &e.hold_hi, &e.fall_ms, &e.chance};
      for (int k = 0; k < 7; k++) *f[k] = rd32(p + i + 7 + 4 * k);
      for (int k = 0; k < 6; k++)
        if (*f[k] > MAX_EVENT_MS) return fail(err, "event duration over a day");
      if (e.every_lo > e.every_hi || e.hold_lo > e.hold_hi) return fail(err, "event range lo above hi");
      if (e.chance > 65536) e.chance = 65536;
      if (len == 39) {
        e.from_end = p[i + 35] & 1;
        e.in_turn = p[i + 35] >> 1 & 1;
        e.no_repeat = p[i + 35] >> 2 & 3;
        if (e.no_repeat > 2) return fail(err, "event no_repeat above 2");
        e.group = p[i + 36];
        uint32_t w = rd16(p + i + 37);
        if (!w || w > 255) return fail(err, "event weight not 1..255");
        e.weight = (uint8_t) w;
      }
      s.events.push_back(e);
    } else {
      s.warnings++;
    }
    i += len;
  }
  return true;
}

bool parse_clip(const uint8_t *p, size_t n, Scene &s, std::string &err) {
  size_t i = 0;
  while (i + 3 <= n) {
    uint8_t kind = p[i];
    size_t len = rd16(p + i + 1);
    i += 3;
    if (i + len > n) return fail(err, "CLIP record overruns section");
    if (kind == 1) {  // u8 layer, u16 cond, u8 mode, u32 every lo / hi, u16 frame_ms, u16 nframes, u32 usize, zlib
      if (len < 20) return fail(err, "CLIP record too short");
      if (s.clips.size() >= (size_t) MAX_CLIPS) return fail(err, "more than 16 clips");
      Clip c;
      c.layer = p[i];
      c.cond = (uint16_t) rd16(p + i + 1);
      c.mode = p[i + 3];
      c.every_lo = rd32(p + i + 4);
      c.every_hi = rd32(p + i + 8);
      c.frame_ms = (uint16_t) rd16(p + i + 12);
      c.nframes = (uint16_t) rd16(p + i + 14);
      c.usize = rd32(p + i + 16);
      if (c.layer >= s.layers.size()) return fail(err, "CLIP names a missing layer");
      if (c.mode > CLIP_EVERY) return fail(err, "CLIP: unknown play mode");
      if (!c.nframes || !c.frame_ms) return fail(err, "CLIP: no frames or frame_ms 0");
      if (c.every_lo > c.every_hi || c.every_hi > MAX_EVENT_MS) return fail(err, "CLIP: bad every range");
      const Layer &ly = s.layers[c.layer];
      if ((uint64_t) c.usize != (uint64_t) c.nframes * ly.sw * ly.sh * 4 || c.usize > MAX_CLIP_BYTES)
        return fail(err, "CLIP size does not match the layer's sheet");
      c.z.assign(p + i + 20, p + i + len);
      s.max_clip_bytes = std::max(s.max_clip_bytes, c.usize);
      s.clips.push_back(std::move(c));
    } else {
      s.warnings++;
    }
    i += len;
  }
  return true;
}

bool parse_scen(const uint8_t *p, size_t n, Scene &s, std::string &err) {
  size_t i = 0;
  while (i + 3 <= n) {
    uint8_t kind = p[i];
    size_t len = rd16(p + i + 1);
    i += 3;
    if (i + len > n) return fail(err, "SCEN record overruns section");
    if (kind == 1) {  // warmup_ms
      if (len != 4) return fail(err, "SCEN warmup size mismatch");
      s.warmup_ms = std::min<uint32_t>(rd32(p + i), MAX_WARMUP_MS);
    } else if (kind == 2) {  // warmup_step_ms
      if (len != 2) return fail(err, "SCEN warmup step size mismatch");
      s.warmup_step_ms = std::max<uint32_t>(1, std::min<uint32_t>(rd16(p + i), MAX_WARMUP_STEP_MS));
    } else {
      s.warnings++;
    }
    i += len;
  }
  return true;
}

bool check_refs(Scene &s, std::string &err) {
  auto bad = [&](uint16_t c) { return c != NO_COND && c >= s.conds.size(); };
  auto badp = [&](const Param &p) { return p.kind == 1 && p.vi >= s.vals.size(); };
  for (auto &l : s.layers) {
    if (bad(l.cond)) return fail(err, "layer names an unknown condition");
    if (badp(l.dy) || badp(l.dx)) return fail(err, "layer param names an unknown value");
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
  for (auto &g : s.groups)
    if (badp(g.max) || badp(g.min)) return fail(err, "group param names an unknown value");
  for (size_t oi = 0; oi < s.objs.size(); oi++) {
    const Obj &o = s.objs[oi];
    if (o.spr >= s.sprites.size()) return fail(err, "object names an unknown sprite");
    if (o.layer >= s.layers.size()) return fail(err, "object names an unknown layer");
    if (bad(o.cond)) return fail(err, "object names an unknown condition");
    if (o.motion > MOTION_TRAIL || o.blend > BLEND_SHADE) return fail(err, "object: unknown motion or blend");
    if (o.group != NO_IDX && o.group >= s.groups.size()) return fail(err, "object names an unknown group");
    if (o.group2 != NO_IDX && (o.group == NO_IDX || o.group2 >= s.groups.size() || o.group2 == o.group))
      return fail(err, "object names a second group that is unknown, the same, or has no first");
    for (auto &v : o.variants)
      if (v.kind == 0 && v.spr >= s.sprites.size()) return fail(err, "object variant names an unknown sprite");
    if (o.follow_mode > FOLLOW_LINK) return fail(err, "object: unknown follow mode");
    if (o.follow_mode != FOLLOW_NONE) {
      if (o.follow >= oi) return fail(err, "object follows an object that is not defined before it");
      if (o.max_alive != s.objs[o.follow].max_alive) return fail(err, "object and its parent differ in max_alive");
    }
    for (const Param *p : {&o.speed, &o.pause, &o.dwell, &o.leave, &o.away})
      if (badp(*p)) return fail(err, "object param names an unknown value");
  }
  for (auto &l : s.lines) {
    if (l.layer >= s.layers.size()) return fail(err, "line names an unknown layer");
    for (const Anchor *a : {&l.a, &l.b})
      if (a->kind == 1 && a->obj >= s.objs.size()) return fail(err, "line names an unknown object");
  }
  for (const PSrc &o : s.psrcs) {
    if (o.area > AREA_ATTACH || o.blend > BLEND_LIGHT || o.motion > MOTION_SNAP)
      return fail(err, "particle source: unknown area, blend or motion");
    if (o.max_alive < 1 || o.max_alive > MAX_PART_ALIVE) return fail(err, "particle source: max_alive 1..64");
    if (bad(o.cond)) return fail(err, "particle source names an unknown condition");
    if (o.area == AREA_ATTACH && o.follow >= s.objs.size()) return fail(err, "particle source attaches to an unknown object");
    if (o.area == AREA_RECT && !(o.rw && o.rh)) return fail(err, "particle source: rect outside the sheet");
    if (o.relaunch_vi != NO_IDX && (o.relaunch_vi < 0x80 ? o.relaunch_vi >= s.vals.size() : o.relaunch_vi - 0x80u >= s.vars.size()))
      return fail(err, "particle source relaunch names an unknown value");
    for (const Param *p : {&o.rate, &o.velocity, &o.drift, &o.wobble, &o.life, &o.lie_ms, &o.fade_in, &o.rvel})
      if (badp(*p)) return fail(err, "particle source param names an unknown value");
    for (const Plane &pl : o.planes) {
      if (pl.layer >= s.layers.size()) return fail(err, "particle plane names an unknown layer");
      if (pl.surface != NO_IDX && pl.surface >= s.surfs.size()) return fail(err, "particle plane names an unknown surface");
      const Layer &ly = s.layers[pl.layer];
      if (pl.surface != NO_IDX && (s.surfs[pl.surface].w != ly.sw || s.surfs[pl.surface].h != ly.sh))
        return fail(err, "particle plane: its layer's sheet differs from its surface");
      // a rect area is in the sheet of every plane
      if (o.area == AREA_RECT && (o.rx + o.rw > ly.sw || o.ry + o.rh > ly.sh))
        return fail(err, "particle source: rect outside the sheet");
    }
  }
  for (auto &l : s.lits)
    if (l.vi >= 0x80 && l.vi - 0x80u >= s.vars.size()) return fail(err, "COND literal names an unknown variable");
  for (auto &c : s.clips)
    if (bad(c.cond)) return fail(err, "clip names an unknown condition");
  for (auto &e : s.events) {
    if (e.var >= s.vars.size()) return fail(err, "event names an unknown variable");
    if (bad(e.cond)) return fail(err, "event names an unknown condition");
  }
  // variable params must name a declared variable; fading ByValue params get a slot in traversal order
  bool ok = true;
  int slots = 0;
  for_each_param(s, [&](Param &p) {
    if (p.kind == 3 && p.vi >= s.vars.size()) ok = false;
    p.slot = -1;
    if (p.kind == 1 && p.fade_ms > 0) p.slot = (int16_t) (slots < MAX_FADES ? slots++ : (ok = false, -1));
  });
  if (!ok) return fail(err, "param names an unknown variable (or more than 64 fading params)");
  // the sheet path mixes only the columns under the window plus how far a sideways sway can bring a pixel in
  auto amax = [&](const Param &p) -> int64_t {  // the largest |value| the param can take (q8)
    auto ab = [](int64_t v) { return v < 0 ? -v : v; };
    if (p.kind == 0) return ab(p.c);
    if (p.kind == 2) return std::max(ab(p.lo), ab(p.hi));
    if (p.kind == 3) {  // linear in the variable, which stays between its rest and the highest `to` of its events
      int64_t lo = s.vars[p.vi].rest, hi = lo;
      for (const Event &e : s.events)
        if (e.var == p.vi) hi = std::max<int64_t>(hi, e.to);
      return std::max(ab(p.offset + (lo * p.scale >> 8)), ab(p.offset + (hi * p.scale >> 8)));
    }
    int64_t m = 0;  // by value: one of its points, or 0 (no match)
    for (const Param::Pt &pt : p.pts) m = std::max(m, ab(pt.res));
    return m;
  };
  for (const Mod &m : s.mods) {
    if (m.kind != MOD_SWAY || m.axis != 0) continue;
    Layer &l = s.layers[m.layer];
    int64_t pad = (amax(m.p[0]) + 255) / 256 + 1;
    l.xpad = (int32_t) std::min<int64_t>(l.sw, std::max<int64_t>(l.xpad, pad));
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
  if (s.margin > MAX_MARGIN) return fail(err, "margin over 8");
  if ((uint32_t) s.cw() * s.ch() > MAX_CANVAS_PX) return fail(err, "canvas over 16382 pixels ((w+2m) x (h+2m))");
  if (raw > MAX_RAW_SIZE) return fail(err, "raw size exceeds the 1 MiB limit");
  if (!g_inflate) return fail(err, "no inflate function installed");
  std::vector<uint8_t> body(raw);
  if (raw && !g_inflate(data + HEADER_SIZE, len - HEADER_SIZE, body.data(), raw))
    return fail(err, "zlib body is corrupt");

  size_t i = 0;
  // the writer orders sections VALS, COND, LAYR, MAPS, FX (each needs the earlier ones): one pass (MODS and OBJS after LAYR, they name layers)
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
    } else if (tag == TAG_OBJS) {
      if (!parse_objs(&body[i], n, s, err)) return false;
    } else if (tag == TAG_PART) {
      if (!parse_part(&body[i], n, s, err)) return false;
    } else if (tag == TAG_EVNT) {
      if (!parse_evnt(&body[i], n, s, err)) return false;
    } else if (tag == TAG_CLIP) {
      if (!parse_clip(&body[i], n, s, err)) return false;
    } else if (tag == TAG_SCEN) {
      if (!parse_scen(&body[i], n, s, err)) return false;
    } else if (tag == TAG_LAYR) {
      if (!parse_layr(&body[i], n, s, err)) return false;
    } else if (tag == TAG_MAPS) {
      if (!parse_maps(&body[i], n, s, err)) return false;
    } else {
      s.warnings++;  // a section of a newer format: skipped, counted
    }
    i += n;
  }
  if (!check_refs(s, err)) return false;
  out = std::move(s);
  return true;
}

}  // namespace lp
