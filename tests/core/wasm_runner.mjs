// Runs the wasm core on a .lps and prints one JSON line per output step, like `lpsim --trace`:
//   node wasm_runner.mjs lp.js scene.lps [--seed N] [--set k=v] [--set-at MS:k=v] [--ms T] [--every MS]
import { createRequire } from "node:module";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

const [, , lpjs, scene, ...args] = process.argv;
let seed = null, total = 0, every = 40;
const sets = [], setsAt = [];
for (let i = 0; i < args.length; i++) {
  const a = args[i];
  if (a === "--seed") seed = Number(args[++i]);
  else if (a === "--ms") total = Number(args[++i]);
  else if (a === "--every") every = Number(args[++i]);
  else if (a === "--set" || a === "--set-at") {
    let kv = args[++i], t = 0;
    if (a === "--set-at") { const c = kv.indexOf(":"); t = Number(kv.slice(0, c)); kv = kv.slice(c + 1); }
    const e = kv.indexOf("=");
    (a === "--set" ? sets : setsAt).push({ t, k: kv.slice(0, e), v: kv.slice(e + 1), done: false });
  } else { console.error("unknown argument " + a); process.exit(2); }
}

const lp = await createRequire(import.meta.url)(resolve(lpjs))();
const c = (n, r, a) => lp.cwrap(n, r, a);
const f = {
  new: c("lp_new", null, []), load: c("lp_load", "number", ["number", "number"]), error: c("lp_error", "string", []),
  set: c("lp_set", null, ["string", "string"]), step: c("lp_step", null, ["number"]), render: c("lp_render", "number", []),
  level: c("lp_level_q8", "number", []), w: c("lp_w", "number", []), h: c("lp_h", "number", []), reseed: c("lp_reseed", null, ["number"]),
};
const bytes = readFileSync(scene);
const ptr = lp._malloc(bytes.length);
lp.HEAPU8.set(bytes, ptr);
f.new();
if (f.load(ptr, bytes.length) !== 0) { console.error("load: " + f.error()); process.exit(2); }
lp._free(ptr);
if (seed !== null) f.reseed(seed);
for (const s of sets) f.set(s.k, s.v);
for (let t = 0; t <= total; t += every) {
  for (const s of setsAt) if (!s.done && s.t <= t) { f.set(s.k, s.v); s.done = true; }
  const p = f.render(), n = f.w() * f.h() * 3;
  const px = Array.from(lp.HEAPU16.subarray(p >> 1, (p >> 1) + n));
  console.log(JSON.stringify({ t, level: f.level(), px }));
  f.step(every);
}
