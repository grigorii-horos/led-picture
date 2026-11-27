// Values, literals, conditions and parameters. No platform headers, no allocation after load.
// Semantics ported from the old player (firmware/player.h lit_true/cond_ok): see docs/format.md.
#pragma once
#include <stddef.h>
#include <stdint.h>

#include <string>
#include <vector>

namespace lp {

enum : int { MAX_VALS = 64, VAL_LEN = 24, MAX_LITS = 32, COND_OR = 4, MAX_STATES = 8 };
enum : uint16_t { NO_COND_ID = 0xFFFF };

// op: 0 truthy ("key": value == "true"), 1 "key=a|b", 2 <, 3 >, 4 <=, 5 >=
struct Lit {
  uint8_t op = 0, vi = 0;
  std::string rhs;  // text after the operator
  int64_t num = 0;  // parsed rhs for ops 2..5, q8 (value * 256)
};

struct Cond {
  uint8_t n = 0;  // alternatives; 0 = always
  uint32_t set[COND_OR] = {0, 0, 0, 0}, clr[COND_OR] = {0, 0, 0, 0};  // bits over the literal table
};

// A parameter: a constant, ByValue(key, points) or Range(lo, hi). Results in 8.8 fixed (value * 256).
// A Range is drawn per pixel (per modifier) at load by whoever owns the random stream; eval_param
// alone, with nothing to draw for, gives its midpoint.
struct Param {
  struct Pt { int32_t key = 0; std::string skey; int32_t res = 0; };
  uint8_t kind = 0;  // 0 constant, 1 by value, 2 range
  int32_t c = 0;     // constant (q8)
  int32_t lo = 0, hi = 0;  // range bounds (q8), lo <= hi
  uint8_t vi = 0;
  bool str = false;  // string keys (exact match, no match = 0); else numeric keys (q8, ascending)
  std::vector<Pt> pts;
};

// Locale-free decimal parser: [-+]digits[.digits] (at most 9 integer digits) -> q8, rounded half away
// from zero. Returns false for anything else. All numeric comparisons and params use this q8 value.
bool parse_q8(const char *s, int64_t &out);

// Fixed table of values, sized once at load. Unknown keys are not stored: they are counted.
class Values {
 public:
  void init(const std::vector<std::string> &names);
  // returns true when the stored value changed; unknown / too long keys and values: counted, ignored
  bool set(const char *k, const char *v);
  bool clear(const char *k);
  unsigned ignored() const { return ignored_; }
  int size() const { return n_; }
  bool lit_true(const Lit &l) const;
  bool get_q8(int vi, int64_t &out) const;  // numeric value as q8
  const char *get_str(int vi) const { return slot_[vi].set ? slot_[vi].str : nullptr; }

 private:
  struct Slot { bool set = false, isnum = false; int64_t num = 0; char str[VAL_LEN]; };
  std::vector<std::string> names_;
  std::vector<Slot> slot_;
  int n_ = 0;
  unsigned ignored_ = 0;
};

uint32_t lit_mask(const Values &v, const std::vector<Lit> &lits);
bool cond_ok(const std::vector<Cond> &conds, uint16_t id, uint32_t mask);
int32_t eval_param(const Param &p, const Values &v);  // q8

// Parse one param at p (n bytes left); `used` = bytes consumed.
bool parse_param(const uint8_t *p, size_t n, size_t &used, Param &out, std::string &err);

}  // namespace lp
