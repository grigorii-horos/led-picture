// lpsim: host simulator for the LPS2 scene core (same sources as the firmware).
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <zlib.h>

#include <algorithm>
#include <new>
#include <string>
#include <vector>

#include "lp_scene.h"

// Live heap bytes (every operator new / delete), for --needed: what a load really allocates.
static size_t g_live = 0;
static void *count_new(size_t n) {
  char *b = (char *) malloc(n + 16);
  if (!b) return nullptr;
  *(size_t *) b = n;
  g_live += n;
  return b + 16;
}
static void count_delete(void *p) {
  if (!p) return;
  char *b = (char *) p - 16;
  g_live -= *(size_t *) b;
  free(b);
}
void *operator new(size_t n) {
  void *p = count_new(n);
  if (!p) throw std::bad_alloc();
  return p;
}
void *operator new[](size_t n) { return operator new(n); }
void *operator new(size_t n, const std::nothrow_t &) noexcept { return count_new(n); }
void *operator new[](size_t n, const std::nothrow_t &) noexcept { return count_new(n); }
void operator delete(void *p) noexcept { count_delete(p); }
void operator delete[](void *p) noexcept { count_delete(p); }
void operator delete(void *p, size_t) noexcept { count_delete(p); }
void operator delete[](void *p, size_t) noexcept { count_delete(p); }
void operator delete(void *p, const std::nothrow_t &) noexcept { count_delete(p); }
void operator delete[](void *p, const std::nothrow_t &) noexcept { count_delete(p); }

static unsigned g_inflates = 0;  // inflate calls so far (the trace's "inflates": a clip unpacks only when it starts)
static bool host_inflate(const uint8_t *src, size_t n, uint8_t *dst, size_t dst_len) {
  g_inflates++;
  uLongf out = dst_len;
  return uncompress(dst, &out, src, n) == Z_OK && out == dst_len;
}

static void usage(FILE *f) {
  fprintf(f,
          "Usage: lpsim scene.lps [--seed N] [--set k=v ...] [--set-at MS:k=v ...] [--ms T]\n"
          "             [--every MS] [--step MS] [--out DIR] [--trace] [--pstats] [--no-cache]\n"
          "             [--crosstalk on|off|on,NEAR,REFL]   (shares as fractions, default 0.05,0.03)\n"
          "       lpsim scene.lps --needed [--no-load]   (bytes the load needs; measured unless --no-load)\n"
          "       lpsim --rng SEED INDEX PURPOSE N\n");
}

// Particle diagnostics, one JSON line per output step: per source alive / lying counts, counters, the spawn
// column histogram (canvas columns), per-plane spawn counts, flying particles [x, y, plane] (q8) and lying ones
// [cell x, cell y, plane, state (1 lying, 2 melting), landing seq], both in the sheet of the plane's layer.
static void print_pstats(uint64_t t, const lp::Player &p) {
  const lp::PartRT &rt = p.parts();
  printf("{\"pt\":%llu,\"objs\":[", (unsigned long long) t);
  for (size_t i = 0; i < p.object_count(); i++) printf(i ? ",%u" : "%u", p.object_alive(i));
  printf("],\"p\":[");
  for (size_t i = 0; i < rt.src.size(); i++) {
    const lp::SrcRT &r = rt.src[i];
    printf("%s{\"alive\":%u,\"lying\":%u,\"spawned\":%u,\"landed\":%u,\"absorbed\":%u,\"died\":%u,\"relaunched\":%u,\"peak\":%u,\"hx\":[",
           i ? "," : "", lp::parts_alive(r), lp::parts_lying(rt, i), r.spawned, r.landed, r.absorbed, r.died, r.relaunched, r.peak);
    for (size_t k = 0; k < r.hist.size(); k++) printf(k ? ",%u" : "%u", r.hist[k]);
    printf("],\"ps\":[");
    for (size_t k = 0; k < r.pspawn.size(); k++) printf(k ? ",%u" : "%u", r.pspawn[k]);
    printf("],\"fl\":[");
    bool first = true;
    for (const lp::Part &q : r.p) {
      if (!q.alive) continue;
      int32_t x, y;  // in the sheet of the particle's plane
      lp::part_xy(p.scene().psrcs[i], q, x, y);
      printf("%s[%d,%d,%u]", first ? "" : ",", x, y, q.plane);
      first = false;
    }
    printf("],\"ly\":[");
    first = true;
    for (const lp::SurfRT &sf : rt.surf)
      for (const lp::Lying &l : sf.pool) {
        if (l.state == lp::LY_FREE || l.src != i) continue;
        printf("%s[%d,%d,%u,%u,%u]", first ? "" : ",", l.x, l.y, l.plane, l.state, l.seq);
        first = false;
      }
    printf("]}");
  }
  printf("],\"sp\":[");
  for (size_t i = 0; i < rt.surf.size(); i++) {
    unsigned n = 0;
    for (const lp::Lying &l : rt.surf[i].pool) n += l.state != lp::LY_FREE;
    printf("%s[%u,%u]", i ? "," : "", rt.surf[i].peak, n);
  }
  printf("]}\n");
}

struct SetAt { uint64_t t; std::string k, v; bool applied; };

int main(int argc, char **argv) {
  if (argc >= 6 && !strcmp(argv[1], "--rng")) {
    lp::Rng r = lp::stream(strtoul(argv[2], 0, 0), strtoul(argv[3], 0, 0), strtoul(argv[4], 0, 0));
    for (long i = 0, n = atol(argv[5]); i < n; i++) printf("%u\n", r.next());
    return 0;
  }
  const char *path = nullptr, *outdir = nullptr;
  bool have_seed = false, trace = false, cache = true, pstats = false, xt_on = false, want_needed = false, no_load = false;
  int xt_near = 13, xt_refl = 8;
  // the simulated clock is 64-bit (a run may go past the 49.7 days of the player's u32 millisecond clock)
  uint32_t seed = 0, step = 0;
  uint64_t total = 0, every = 40;
  std::vector<std::pair<std::string, std::string>> sets;
  std::vector<SetAt> sets_at;
  for (int i = 1; i < argc; i++) {
    std::string a = argv[i];
    auto need = [&]() -> const char * {
      if (i + 1 >= argc) { usage(stderr); exit(2); }
      return argv[++i];
    };
    if (a == "-h") { usage(stdout); return 0; }
    else if (a == "--seed") { seed = strtoul(need(), 0, 0); have_seed = true; }
    else if (a == "--ms") total = strtoull(need(), 0, 0);
    else if (a == "--every") every = std::max(1ull, strtoull(need(), 0, 0));
    else if (a == "--out") outdir = need();
    else if (a == "--trace") trace = true;
    else if (a == "--pstats") pstats = true;
    else if (a == "--step") step = std::max(1ul, strtoul(need(), 0, 0));
    else if (a == "--no-cache") cache = false;
    else if (a == "--needed") want_needed = true;
    else if (a == "--no-load") no_load = true;
    else if (a == "--crosstalk") {
      std::string v = need();
      xt_on = v.compare(0, 2, "on") == 0;
      if (!xt_on && v != "off") { usage(stderr); return 2; }
      size_t c1 = v.find(',');
      if (xt_on && c1 != std::string::npos) {
        size_t c2 = v.find(',', c1 + 1);
        if (c2 == std::string::npos) { usage(stderr); return 2; }
        xt_near = (int) (atof(v.substr(c1 + 1, c2 - c1 - 1).c_str()) * 256 + 0.5);
        xt_refl = (int) (atof(v.substr(c2 + 1).c_str()) * 256 + 0.5);
      }
    }
    else if (a == "--set" || a == "--set-at") {
      std::string kv = need();
      uint64_t t = 0;
      if (a == "--set-at") {
        size_t c = kv.find(':');
        if (c == std::string::npos) { usage(stderr); return 2; }
        t = strtoull(kv.substr(0, c).c_str(), 0, 0);
        kv = kv.substr(c + 1);
      }
      size_t e = kv.find('=');
      if (e == std::string::npos) { usage(stderr); return 2; }
      if (a == "--set") sets.push_back({kv.substr(0, e), kv.substr(e + 1)});
      else sets_at.push_back({t, kv.substr(0, e), kv.substr(e + 1), false});
    } else if (a[0] != '-' && !path) path = argv[i];
    else { fprintf(stderr, "lpsim: unknown argument '%s'\n", argv[i]); usage(stderr); return 2; }
  }
  if (!path) { usage(stderr); return 2; }
  if (!outdir && !pstats) trace = true;
  if (!step) step = (uint32_t) std::min<uint64_t>(every, 0xFFFFFFFFu);

  FILE *f = fopen(path, "rb");
  if (!f) { fprintf(stderr, "lpsim: cannot open %s\n", path); return 2; }
  std::vector<uint8_t> data;
  uint8_t buf[4096];
  size_t n;
  while ((n = fread(buf, 1, sizeof buf, f)) > 0) data.insert(data.end(), buf, buf + n);
  fclose(f);

  lp::set_inflate(host_inflate);
  std::string err;
  if (want_needed) {
    lp::Scene sc;
    if (!lp::parse_scene(data.data(), data.size(), sc, err)) {
      fprintf(stderr, "lpsim: %s: %s\n", path, err.c_str());
      return 2;
    }
    const lp::Player::Needed n = lp::Player::needed(sc);
    printf("{\"needed\":%zu,\"block\":%zu", n.total, n.block);
    if (!no_load) {
      const size_t before = g_live;
      lp::Player q;
      q.load_scene(std::move(sc));
      lp::Frame fr;
      q.render(fr);
      printf(",\"measured\":%zu", g_live - before);
    }
    printf("}\n");
    return 0;
  }
  lp::Player p;
  if (!p.load(data.data(), data.size(), err)) {
    fprintf(stderr, "lpsim: %s: %s\n", path, err.c_str());
    return 2;
  }
  if (have_seed) p.reseed(seed);
  p.set_cache_enabled(cache);
  p.set_crosstalk(xt_on, xt_near, xt_refl);
  for (auto &kv : sets) p.set_value(kv.first, kv.second);

  lp::Frame fr;
  int idx = 0;
  for (uint64_t t = 0; t <= total; t += every, idx++) {
    for (auto &s : sets_at)
      if (!s.applied && s.t <= t) { p.set_value(s.k, s.v); s.applied = true; }
    p.render(fr);
    if (trace) {
      printf("{\"t\":%llu,\"rebuilds\":%u,\"clipmem\":%u,\"clipcap\":%u,\"inflates\":%u,\"level\":%d,\"ignored\":%u,\"warnings\":%u,\"objs\":[", (unsigned long long) t, p.cache_rebuilds(), p.clip_mem(), p.clip_capacity(), g_inflates, fr.level_shift_q8, p.ignored_sets(), p.warnings());
      for (size_t i = 0; i < p.object_count(); i++) printf(i ? ",%u" : "%u", p.object_alive(i));
      printf("],\"vars\":[");
      for (int i = 0; i < p.var_count(); i++) printf(i ? ",%d" : "%d", p.var_q8(i));
      printf("],\"px\":[");
      for (size_t i = 0; i < fr.px.size(); i++) printf(i ? ",%u" : "%u", fr.px[i]);
      printf("]}\n");
    }
    if (outdir) {
      char name[512];
      snprintf(name, sizeof name, "%s/frame_%05d.ppm", outdir, idx);
      FILE *o = fopen(name, "wb");
      if (!o) { fprintf(stderr, "lpsim: cannot write %s\n", name); return 2; }
      fprintf(o, "P6\n%d %d\n255\n", fr.w, fr.h);
      for (uint16_t v : fr.px) fputc(std::min(255, (v + 128) >> 8), o);
      fclose(o);
    }
    if (pstats) print_pstats(t, p);
    for (uint64_t d = 0; d < every; d += step) p.step((uint32_t) std::min<uint64_t>(step, every - d));
  }
  return 0;
}
