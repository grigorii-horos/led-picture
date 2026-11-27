// Values, literals, conditions and parameters. No platform headers, no allocation after load.
// Semantics ported from the old player (firmware/player.h lit_true/cond_ok): see docs/format.md.
#pragma once
#include <stddef.h>
#include <stdint.h>

#include <string>
#include <vector>

namespace lp {

enum : int { MAX_VALS = 64, VAL_LEN = 24, MAX_LITS = 32, COND_OR = 4, MAX_STATES = 8, MAX_VARS = 32, MAX_FADES = 64 };
enum : uint16_t { NO_COND_ID = 0xFFFF };

// op: 0 truthy ("key": value == "true"), 1 "key=a|b", 2 <, 3 >, 4 <=, 5 >=
// vi: 0..0x7F a value; 0x80 + n the scene variable n (ops 0, 2..5: op 0 = not 0, comparisons on its q8)
struct Lit {
  uint8_t op = 0, vi = 0;
  std::string rhs;  // text after the operator
  int64_t num = 0;  // parsed rhs for ops 2..5, q8 (value * 256)
};

struct Cond {
  uint8_t n = 0;  // alternatives; 0 = always
  uint32_t set[COND_OR] = {0, 0, 0, 0}, clr[COND_OR] = {0, 0, 0, 0};  // bits over the literal table
};

// A parameter: a constant, ByValue(key, points[, fade_ms]), Range(lo, hi) or ByVar(var, scale, offset).
// Results in 8.8 fixed (value * 256).
// A Range is drawn per pixel (per modifier) at load by whoever owns the random stream; eval_param
// alone, with nothing to draw for, gives its midpoint.
struct Param {
  struct Pt { int32_t key = 0; std::string skey; int32_t res = 0; };
  uint8_t kind = 0;  // 0 constant, 1 by value, 2 range, 3 by variable
  int32_t c = 0;     // constant (q8)
  int32_t lo = 0, hi = 0;  // range bounds (q8), lo <= hi
  uint8_t vi = 0;  // value index (kind 1) or variable index (kind 3)
  int32_t scale = 256, offset = 0;  // kind 3: offset + var * scale (q8)
  uint16_t fade_ms = 0;  // kind 1: a change of the target moves the result linearly over this long
  int16_t slot = -1;     // kind 1 with fade_ms: index in the Values fade table
  bool str = false;  // string keys (exact match, no match = 0); else numeric keys (q8, ascending)
  std::vector<Pt> pts;
};

// Locale-free decimal parser: [-+]digits[.digits] (at most 9 integer digits) -> q8, rounded half away
// from zero. Returns false for anything else. All numeric comparisons and params use this q8 value.
bool parse_q8(const char *s, int64_t &out);

// A scene variable: raised and lowered by events, never set from outside.
struct Var { std::string name; int32_t rest = 0; };  // rest: q8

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

  // Variables (events write them each step) and fade slots of ByValue params (all sized at load).
  void init_vars(const std::vector<Var> &vars);
  int var_count() const { return (int) var_.size(); }
  int32_t var(int i) const { return i >= 0 && i < (int) var_.size() ? var_[i] : 0; }
  bool set_var(int i, int32_t q8);
  // a source reference: 0..0x7F a value (numeric), 0x80..0xFE a variable
  bool get_ref_q8(uint8_t ref, int64_t &out) const;
  void init_fades(const std::vector<const Param *> &params);  // index = Param::slot
  // the bytes init, init_vars and init_fades allocate for these names / counts
  static size_t bytes(const std::vector<std::string> &names, size_t nvars, size_t nfades);
  bool advance(uint32_t dt_ms);  // move the fades toward their targets; true when any result changed
  // which variables were set to a new value / which fade slots moved: bit masks, so a consumer can tell
  // whether a change touches what it cached (the variable mask is cleared by the consumer)
  uint32_t vars_moved() const { return var_moved_; }
  void clear_vars_moved() { var_moved_ = 0; }
  uint64_t fades_moved() const { return fade_moved_; }
  int32_t fade_value(const Param &p) const;

 private:
  struct Slot { bool set = false, isnum = false; int64_t num = 0; char str[VAL_LEN]; };
  std::vector<std::string> names_;
  std::vector<Slot> slot_;
  struct Fade { bool init = false; int32_t cur = 0, from = 0, goal = 0; uint32_t el = 0; };
  std::vector<int32_t> var_;
  std::vector<const Param *> fparams_;
  mutable std::vector<Fade> fade_;
  uint32_t var_moved_ = 0;
  uint64_t fade_moved_ = 0;
  int n_ = 0;
  unsigned ignored_ = 0;
};

uint32_t lit_mask(const Values &v, const std::vector<Lit> &lits);
bool cond_ok(const std::vector<Cond> &conds, uint16_t id, uint32_t mask);
int32_t eval_param(const Param &p, const Values &v);  // q8, through the fade when the param has one
int32_t eval_raw(const Param &p, const Values &v);    // q8, the target without the fade

// Parse one param at p (n bytes left); `used` = bytes consumed.
bool parse_param(const uint8_t *p, size_t n, size_t &used, Param &out, std::string &err);

}  // namespace lp
