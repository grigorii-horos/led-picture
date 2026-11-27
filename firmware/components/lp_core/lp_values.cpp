#include "lp_values.h"

#include <string.h>

namespace lp {

void Values::init(const std::vector<std::string> &names) {
  names_ = names;
  n_ = (int) names.size();
  slot_.assign(names.size(), Slot());
  for (auto &s : slot_) s.str[0] = 0;
  ignored_ = 0;
}

bool parse_q8(const char *s, int64_t &out) {
  bool neg = false;
  if (*s == '-' || *s == '+') neg = *s++ == '-';
  int64_t ip = 0;
  int nd = 0;
  for (; *s >= '0' && *s <= '9'; s++, nd++) {
    if (nd >= 9) return false;
    ip = ip * 10 + (*s - '0');
  }
  if (!nd) return false;
  int64_t fr = 0, den = 1;  // up to 6 fractional digits are significant
  if (*s == '.') {
    s++;
    int fd = 0;
    if (!(*s >= '0' && *s <= '9')) return false;
    for (; *s >= '0' && *s <= '9'; s++, fd++)
      if (fd < 6) { fr = fr * 10 + (*s - '0'); den *= 10; }
  }
  if (*s) return false;
  int64_t q = ip * 256 + (fr * 256 * 2 + den) / (den * 2);
  out = neg ? -q : q;
  return true;
}

bool Values::set(const char *k, const char *v) {
  int vi = -1;
  for (int i = 0; i < n_; i++)
    if (names_[i] == k) { vi = i; break; }
  if (vi < 0 || strlen(v) >= VAL_LEN) { ignored_++; return false; }
  Slot &s = slot_[vi];
  if (s.set && !strcmp(s.str, v)) return false;
  strcpy(s.str, v);
  s.set = true;
  s.isnum = parse_q8(v, s.num);
  return true;
}

bool Values::clear(const char *k) {
  for (int i = 0; i < n_; i++)
    if (names_[i] == k) {
      bool was = slot_[i].set;
      slot_[i].set = false;
      slot_[i].str[0] = 0;
      return was;
    }
  return false;
}

bool Values::get_q8(int vi, int64_t &out) const {
  if (vi < 0 || vi >= n_ || !slot_[vi].set || !slot_[vi].isnum) return false;
  out = slot_[vi].num;
  return true;
}

// Same rules as the old player: a missing value, or a non-numeric one in a comparison, is false.
bool Values::lit_true(const Lit &l) const {
  if (l.vi >= 0x80) {  // a scene variable: always numeric (q8)
    size_t k = l.vi - 0x80u;
    if (k >= var_.size() || l.op == 1) return false;
    int64_t v = var_[k], r = l.num;
    if (l.op == 0) return v != 0;
    return l.op == 2 ? v < r : l.op == 3 ? v > r : l.op == 4 ? v <= r : v >= r;
  }
  if (l.vi >= n_) return false;
  const Slot &s = slot_[l.vi];
  if (l.op == 0) return s.set && !strcmp(s.str, "true");
  if (!s.set) return false;
  if (l.op == 1) {
    size_t a = 0, vl = strlen(s.str);
    while (a <= l.rhs.size()) {
      size_t b = l.rhs.find('|', a);
      if (b == std::string::npos) b = l.rhs.size();
      if (b - a == vl && l.rhs.compare(a, b - a, s.str) == 0) return true;
      a = b + 1;
    }
    return false;
  }
  if (!s.isnum) return false;
  int64_t v = s.num, r = l.num;
  return l.op == 2 ? v < r : l.op == 3 ? v > r : l.op == 4 ? v <= r : v >= r;
}

uint32_t lit_mask(const Values &v, const std::vector<Lit> &lits) {
  uint32_t m = 0;
  for (size_t i = 0; i < lits.size() && i < MAX_LITS; i++)
    if (v.lit_true(lits[i])) m |= 1u << i;
  return m;
}

bool cond_ok(const std::vector<Cond> &conds, uint16_t id, uint32_t mask) {
  if (id == NO_COND_ID || id >= conds.size()) return true;
  const Cond &c = conds[id];
  if (!c.n) return true;
  for (int i = 0; i < c.n && i < COND_OR; i++)
    if ((mask & c.set[i]) == c.set[i] && !(mask & c.clr[i])) return true;
  return false;
}

// ByValue: numeric keys interpolate linearly and clamp at the ends (a missing or non-numeric value
// takes the first point); string keys match exactly, no match (or no value) = 0.
int32_t eval_raw(const Param &p, const Values &v) {
  if (p.kind == 0) return p.c;
  if (p.kind == 3) return (int32_t) (p.offset + ((int64_t) v.var(p.vi) * p.scale >> 8));
  if (p.kind == 2) return (int32_t) (((int64_t) p.lo + p.hi) / 2);
  if (p.pts.empty()) return 0;
  if (p.str) {
    const char *s = v.get_str(p.vi);
    if (!s) return 0;
    for (auto &pt : p.pts)
      if (pt.skey == s) return pt.res;
    return 0;
  }
  int64_t k;
  if (!v.get_q8(p.vi, k)) return p.pts[0].res;
  if (k <= p.pts.front().key) return p.pts.front().res;
  if (k >= p.pts.back().key) return p.pts.back().res;
  for (size_t i = 1; i < p.pts.size(); i++) {
    const auto &a = p.pts[i - 1], &b = p.pts[i];
    if (k <= b.key) {
      int64_t span = (int64_t) b.key - a.key;
      if (span <= 0) return b.res;
      return (int32_t) (a.res + ((int64_t) (b.res - a.res) * (k - a.key)) / span);
    }
  }
  return p.pts.back().res;
}

int32_t eval_param(const Param &p, const Values &v) {
  if (p.kind == 1 && p.slot >= 0) return v.fade_value(p);
  return eval_raw(p, v);
}

void Values::init_vars(const std::vector<Var> &vars) {
  var_.clear();
  var_.reserve(vars.size());   // exact: Player::needed() counts vars.size() entries
  for (auto &x : vars) var_.push_back(x.rest);
}

bool Values::set_var(int i, int32_t q8) {
  if (i < 0 || i >= (int) var_.size() || var_[i] == q8) return false;
  var_[i] = q8;
  var_moved_ |= 1u << i;
  return true;
}

bool Values::get_ref_q8(uint8_t ref, int64_t &out) const {
  if (ref < 0x80) return get_q8(ref, out);
  if (ref == 0xFF || ref - 0x80 >= (int) var_.size()) return false;
  out = var_[ref - 0x80];
  return true;
}

size_t Values::bytes(const std::vector<std::string> &names, size_t nvars, size_t nfades) {
  size_t b = names.size() * (sizeof(std::string) + sizeof(Slot)) + nvars * sizeof(int32_t) +
             nfades * (sizeof(const Param *) + sizeof(Fade));
  for (const std::string &n : names)
    if (n.size() > 15) b += n.size() + 1;  // a copy past the small-string buffer (15 chars: libstdc++) is on the heap
  return b;
}

void Values::init_fades(const std::vector<const Param *> &params) {
  fparams_ = params;
  fade_.assign(params.size(), Fade());
}

int32_t Values::fade_value(const Param &p) const {
  if (p.slot < 0 || p.slot >= (int) fade_.size()) return eval_raw(p, *this);
  Fade &f = fade_[p.slot];
  if (!f.init) {
    f.cur = f.goal = f.from = eval_raw(p, *this);
    f.init = true;
  }
  return f.cur;
}

// A change of the target restarts a linear move from where the result is now; it takes fade_ms.
bool Values::advance(uint32_t dt) {
  bool changed = false;
  fade_moved_ = 0;
  for (size_t i = 0; i < fparams_.size(); i++) {
    const Param &p = *fparams_[i];
    Fade &f = fade_[i];
    int32_t tgt = eval_raw(p, *this);
    if (!f.init) {
      f.cur = f.goal = f.from = tgt;
      f.init = true;
      continue;
    }
    if (tgt != f.goal) { f.from = f.cur; f.goal = tgt; f.el = 0; }
    if (f.cur == f.goal) continue;
    f.el = f.el + dt > 0x7FFFFFFF ? 0x7FFFFFFF : f.el + dt;
    int32_t nv = f.el >= p.fade_ms ? f.goal : (int32_t) (f.from + (int64_t) (f.goal - f.from) * f.el / p.fade_ms);
    if (nv != f.cur) { f.cur = nv; changed = true; fade_moved_ |= 1ull << i; }
  }
  return changed;
}

static uint32_t rd32(const uint8_t *p) { return p[0] | (p[1] << 8) | (p[2] << 16) | ((uint32_t) p[3] << 24); }

bool parse_param(const uint8_t *p, size_t n, size_t &used, Param &out, std::string &err) {
  if (n < 1) { err = "param: empty"; return false; }
  Param r;
  r.kind = p[0];
  size_t i = 1;
  if (r.kind == 0) {
    if (n < 5) { err = "param: constant too short"; return false; }
    r.c = (int32_t) rd32(p + 1);
    used = 5;
    out = std::move(r);
    return true;
  }
  if (r.kind == 2) {
    if (n < 9) { err = "param: range too short"; return false; }
    r.lo = (int32_t) rd32(p + 1);
    r.hi = (int32_t) rd32(p + 5);
    if (r.lo > r.hi) { err = "param: range lo above hi"; return false; }
    used = 9;
    out = std::move(r);
    return true;
  }
  if (r.kind == 3) {
    if (n < 10) { err = "param: by-variable too short"; return false; }
    r.vi = p[1];
    r.scale = (int32_t) rd32(p + 2);
    r.offset = (int32_t) rd32(p + 6);
    used = 10;
    out = std::move(r);
    return true;
  }
  size_t b = 1;  // kind 1: value, mode, n at p[b..]; kind 4 = kind 1 with a u16 fade_ms first
  if (r.kind == 4) {
    if (n < 3) { err = "param: by-value too short"; return false; }
    r.fade_ms = (uint16_t) (p[1] | (p[2] << 8));
    r.kind = 1;
    b = 3;
  } else if (r.kind != 1) { err = "param: unknown kind"; return false; }
  if (n < b + 3) { err = "param: by-value too short"; return false; }
  r.vi = p[b];
  r.str = p[b + 1] != 0;
  size_t cnt = p[b + 2];
  i = b + 3;
  for (size_t k = 0; k < cnt; k++) {
    Param::Pt pt;
    if (r.str) {
      if (i >= n || i + 1 + p[i] + 4 > n) { err = "param: string point overruns"; return false; }
      size_t l = p[i];
      pt.skey.assign((const char *) p + i + 1, l);
      i += 1 + l;
    } else {
      if (i + 4 > n) { err = "param: point overruns"; return false; }
      pt.key = (int32_t) rd32(p + i);
      i += 4;
    }
    if (i + 4 > n) { err = "param: point overruns"; return false; }
    pt.res = (int32_t) rd32(p + i);
    i += 4;
    r.pts.push_back(std::move(pt));
  }
  used = i;
  out = std::move(r);
  return true;
}

}  // namespace lp
