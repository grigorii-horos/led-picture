// C ABI of the scene core for the browser emulator (and the node parity test).
// Built by emulator/build.sh from the same sources as the firmware and lpsim; zlib comes from emscripten's port.
#include <stdint.h>
#include <string.h>
#include <zlib.h>

#include <memory>
#include <set>
#include <string>

#include "lp_scene.h"

namespace {

bool wasm_inflate(const uint8_t *src, size_t n, uint8_t *dst, size_t dst_len) {
  uLongf out = dst_len;
  return uncompress(dst, &out, src, n) == Z_OK && out == dst_len;
}

std::unique_ptr<lp::Player> player;
lp::Frame frame;
std::string last_error, keys_json;
bool xt_on = false;
int xt_near = 13, xt_refl = 8;

void json_str(std::string &o, const std::string &s) {
  o += '"';
  for (char c : s) {
    if (c == '"' || c == '\\') { o += '\\'; o += c; }
    else if ((unsigned char) c < 0x20) o += ' ';
    else o += c;
  }
  o += '"';
}

}  // namespace

extern "C" {

void lp_new() {
  lp::set_inflate(wasm_inflate);
  player.reset(new lp::Player());
  frame = lp::Frame();
  keys_json = "[]";
  last_error.clear();
}

// 0 = ok. On an error the previous scene keeps playing; lp_error() says what was wrong.
int lp_load(const uint8_t *data, size_t len) {
  lp::set_inflate(wasm_inflate);
  std::unique_ptr<lp::Player> np(new lp::Player());
  std::string err;
  if (!np->load(data, len, err)) {
    last_error = err.empty() ? "load failed" : err;
    return 1;
  }
  np->set_crosstalk(xt_on, xt_near, xt_refl);
  player = std::move(np);
  frame = lp::Frame();
  last_error.clear();

  // value names and the literal options the scene's conditions name: [{"key":..,"vals":[..],"num":bool}]
  const lp::Scene &sc = player->scene();
  std::string j = "[";
  for (size_t vi = 0; vi < sc.vals.size(); vi++) {
    std::set<std::string> opts;
    bool num = false;
    for (const lp::Lit &l : sc.lits) {
      if (l.vi != vi) continue;
      if (l.op == 0) { opts.insert("true"); opts.insert("false"); }
      else if (l.op == 1) {
        size_t a = 0;
        for (;;) {
          size_t b = l.rhs.find('|', a);
          opts.insert(l.rhs.substr(a, b == std::string::npos ? b : b - a));
          if (b == std::string::npos) break;
          a = b + 1;
        }
      } else num = true;
    }
    if (vi) j += ',';
    j += "{\"key\":";
    json_str(j, sc.vals[vi]);
    j += ",\"num\":";
    j += num ? "true" : "false";
    j += ",\"vals\":[";
    bool first = true;
    for (const std::string &o : opts) {
      if (!first) j += ',';
      first = false;
      json_str(j, o);
    }
    j += "]}";
  }
  keys_json = j + "]";
  return 0;
}

const char *lp_error() { return last_error.c_str(); }
const char *lp_value_keys() { return keys_json.c_str(); }
void lp_set(const char *k, const char *v) { if (player) player->set_value(k, v); }
void lp_clear(const char *k) { if (player) player->clear_value(k); }
void lp_step(uint32_t ms) { if (player) player->step(ms); }
void lp_reseed(uint32_t seed) { if (player) player->reseed(seed); }
void lp_set_crosstalk(int on, int near_q8, int refl_q8) {
  xt_on = on != 0; xt_near = near_q8; xt_refl = refl_q8;
  if (player) player->set_crosstalk(xt_on, xt_near, xt_refl);
}
const uint16_t *lp_render() {
  if (!player) return nullptr;
  player->render(frame);
  return frame.px.data();
}
int lp_level_q8() { return frame.level_shift_q8; }
int lp_w() { return frame.w ? frame.w : (player ? player->scene().w : 0); }
int lp_h() { return frame.h ? frame.h : (player ? player->scene().h : 0); }
uint32_t lp_time_ms() { return player ? player->time_ms() : 0; }

}
