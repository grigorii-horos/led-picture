#!/usr/bin/env python3
"""Scene tooling: build, hot reload, check sheet.

  scenes.py build [NAME ...] [--watch] [--serve [PORT]] [--upload PROFILE]
      Runs the new-style generators (generators/<WxH>/<name>.py with `def scene() -> Scene`) into
      .build/scenes/<WxH>/<name>.lps and prints lint warnings and the estimated cost per scene. Old-style
      generators (no scene() without arguments) are skipped with a note and never executed.
      --watch   rebuild a scene when its generator is saved (polls modification times)
      --serve   serve .build/scenes over http on 127.0.0.1 (CORS open) with GET /changes[?since=N] for the
                emulator's "live" field (emulator opened from file:// polls it, then reloads the open scene)
      --upload  with --watch (and once after a plain build) upload every rebuilt scene to the picture of the
                device profile PROFILE through tools/board.py (raw bytes, as before)
  scenes.py sheet NAME|FILE.lps [--ms 5000] [--sheet-num weather=0,2,4] [--out sheet.png]
      One PNG: a cell per combination of the scene's string values (from the VALS/COND literals, key=a|b)
      x the listed numeric samples, each the frame --ms after setting those values, labelled. It runs the
      host simulator tools/lpsim per cell and composes with Pillow (so lpsim itself stays simple).
Only the standard library, plus Pillow for `sheet`."""
import argparse
import ast
import importlib.util
import itertools
import json
import subprocess
import sys
import tempfile
import threading
import time
import zlib
from dataclasses import dataclass, field
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "tools" / "lib"))
DEFAULT_GEN, DEFAULT_OUT = ROOT / "generators", ROOT / ".build" / "scenes"
DEFAULT_PORT = 8765


@dataclass
class Result:
    name: str
    size: str
    path: Path = None
    skipped: str = ""
    error: str = ""
    lint: list = field(default_factory=list)
    cost: float = 0.0


def is_new_style(py):
    """a generator exposing `def scene()` at module level (checked on the source: old ones are never run)"""
    try:
        tree = ast.parse(Path(py).read_text())
    except SyntaxError:
        return True            # let the build report the syntax error
    return any(isinstance(n, ast.FunctionDef) and n.name == "scene"
               and len(n.args.args) <= len(n.args.defaults) for n in tree.body)   # old ones: scene(p) of a frame


def generators(gen_dir, names=()):
    out = []
    for py in sorted(Path(gen_dir).glob("*/*.py")):
        if py.name.startswith("_") or (names and py.stem not in names):
            continue
        out.append(py)
    return out


def build_one(py, out_dir):
    py = Path(py)
    r = Result(py.stem, py.parent.name)
    if not is_new_style(py):
        r.skipped = "old-style generator (no scene() without arguments), left alone"
        return r
    try:
        spec = importlib.util.spec_from_file_location(f"_gen_{py.parent.name}_{py.stem}", py)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        sc = mod.scene()
        dest = Path(out_dir) / py.parent.name / f"{py.stem}.lps"
        dest.parent.mkdir(parents=True, exist_ok=True)
        sc.write(dest)
        r.path, r.lint, r.cost = dest, sc.lint(), sc.cost()
    except Exception as e:      # a broken generator must not stop a watch
        r.error = f"{type(e).__name__}: {e}"
    return r


def build(gen_dir=DEFAULT_GEN, out_dir=DEFAULT_OUT, names=()):
    return [build_one(py, out_dir) for py in generators(gen_dir, names)]


def report(r, file=None):
    file = file or sys.stdout
    tag = f"{r.size}/{r.name}"
    if r.skipped:
        print(f"{tag}: skipped, {r.skipped}", file=file)
    elif r.error:
        print(f"{tag}: ERROR {r.error}", file=file)
    else:
        print(f"{tag}: {r.path.stat().st_size} bytes, ~{r.cost:.0f} us/frame (estimate)", file=file)
        for code, msg, where in r.lint:
            print(f"  warning [{code}] {where}: {msg}", file=file)


class Watcher:
    """Builds generators, keeps a version counter bumped on every successful rebuild and the version of each scene."""

    def __init__(self, gen_dir, out_dir, names=(), interval=0.3, on_built=None):
        self.gen_dir, self.out_dir, self.names, self.interval = Path(gen_dir), Path(out_dir), names, interval
        self.on_built = on_built
        self.version, self.scenes, self._mtimes = 0, {}, {}
        self.cond = threading.Condition()
        self._stop = threading.Event()

    def _stamp(self, py):
        return py.stat().st_mtime_ns

    def _rebuild(self, py):
        r = build_one(py, self.out_dir)
        report(r)
        if r.path:
            with self.cond:
                self.version += 1
                self.scenes[f"{r.size}/{r.name}"] = self.version
                self.cond.notify_all()
            if self.on_built:
                try:
                    self.on_built(r)
                except Exception as e:
                    print(f"{r.size}/{r.name}: upload failed: {e}", file=sys.stderr)
        return r

    def build_all(self):
        out = []
        for py in generators(self.gen_dir, self.names):
            self._mtimes[py] = self._stamp(py)
            out.append(self._rebuild(py))
        return out

    def poll_once(self):
        """rebuild every generator whose file changed (or appeared) since the last look"""
        for py in generators(self.gen_dir, self.names):
            try:
                st = self._stamp(py)
            except OSError:
                continue
            if self._mtimes.get(py) != st:
                self._mtimes[py] = st
                self._rebuild(py)

    def run(self):
        while not self._stop.wait(self.interval):
            self.poll_once()

    def stop(self):
        self._stop.set()

    def wait_newer(self, since, timeout):
        with self.cond:
            self.cond.wait_for(lambda: self.version > since, timeout)
            return {"version": self.version, "scenes": dict(self.scenes)}


def serve(watcher, port=DEFAULT_PORT, host="127.0.0.1"):
    """http server in a thread: the built scenes as static files + GET /changes[?since=N] (answers at once when the
    version is above N, else waits up to 15 s; the emulator polls it). Returns the server (.shutdown() stops it)."""
    out = watcher.out_dir
    out.mkdir(parents=True, exist_ok=True)

    emu = (ROOT / "emulator").resolve()
    out_root = out.resolve()

    def resolve(urlpath):
        """the file a request path names, or None: only regular files inside emulator/ (/emulator/...) or the output
        dir, after URL-decoding and resolving `..` and symlinks; a directory gives its index.html or nothing"""
        u = unquote(urlparse(urlpath).path)
        if u == "/emulator" or u.startswith("/emulator/"):
            base, rel = emu, u[len("/emulator"):]
        else:
            base, rel = out_root, u
        rel = rel.lstrip("/")
        if "\0" in rel or Path(rel).is_absolute():
            return None
        p = (base / rel).resolve()
        if not p.is_relative_to(base):
            return None
        if p.is_dir():
            p = p / "index.html" if (base is emu and p == emu) else None
        return p if p is not None and p.is_file() else None

    class H(SimpleHTTPRequestHandler):
        def __init__(self, *a, **k):
            super().__init__(*a, directory=str(out_root), **k)

        def translate_path(self, path):
            # /emulator/... is the emulator itself, so other devices on the LAN open the page from here; anything
            # outside emulator/ and the output dir (`..`, %2e%2e, absolute paths) maps to nothing, so it is a 404
            p = resolve(path)
            return str(p) if p else ""

        def list_directory(self, path):
            self.send_error(404)
            return None

        def send_head(self):
            if not resolve(self.path):
                self.send_error(404)
                return None
            return super().send_head()

        def do_HEAD(self):
            self.send_error(405)

        def end_headers(self):
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Cache-Control", "no-store")
            super().end_headers()

        def do_GET(self):
            u = urlparse(self.path)
            if u.path == "/changes":
                since = int(parse_qs(u.query).get("since", ["-1"])[0])
                body = json.dumps(watcher.wait_newer(since, 15)).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            else:
                super().do_GET()

        def log_message(self, *a):
            pass

    srv = ThreadingHTTPServer((host, port), H)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


# --- the check sheet ----------------------------------------------------------------------------------

_OP_NAMES = {0: "", 1: "=", 2: "<", 3: ">", 4: "<=", 5: ">="}


def scene_literals(path):
    """[(key, op, rhs)] of the VALS/COND literals of a .lps file (the ones on values; literals on variables are
    left out)"""
    data = Path(path).read_bytes()
    if data[:4] != b"LPS2":
        raise ValueError(f"{path}: not an LPS2 scene")
    body = zlib.decompress(data[20:])
    vals, lits, i = [], [], 0
    while i < len(body):
        tag, n = body[i], int.from_bytes(body[i + 1:i + 4], "little")
        sec, i = body[i + 4:i + 4 + n], i + 4 + n
        j = 0
        while tag in (1, 2) and j < len(sec):
            kind, ln = sec[j], int.from_bytes(sec[j + 1:j + 3], "little")
            rec, j = sec[j + 3:j + 3 + ln], j + 3 + ln
            if tag == 1:
                vals.append(rec.decode())
            elif kind == 1 and rec[1] < 0x80:      # 0x80 + n: a scene variable, not set from outside
                lits.append((vals[rec[1]], _OP_NAMES[rec[0]], rec[2:].decode()))
    return lits


def sheet_axes(path, nums=None):
    """{'strings': {key: [values]} from the key=a|b literals, 'nums': nums}"""
    strings = {}
    for key, op, rhs in scene_literals(path):
        if op == "=":
            for v in rhs.split("|"):
                if v not in strings.setdefault(key, []):
                    strings[key].append(v)
    return {"strings": strings, "nums": dict(nums or {})}


def lpsim_exe():
    exe = ROOT / "tools" / "lpsim" / "lpsim"
    if not exe.exists():
        subprocess.run(["make", "-s"], cwd=exe.parent, check=True)
    return exe


def _frame(exe, path, sets, ms, seed):
    with tempfile.TemporaryDirectory() as d:
        args = [str(exe), str(path), "--ms", str(ms), "--every", str(max(ms, 1)), "--step", "40", "--out", d,
                "--seed", str(seed)]   # 40 ms steps as on the board (the step defaults to --every)
        for k, v in sets:
            args += ["--set", f"{k}={v}"]
        r = subprocess.run(args, capture_output=True, text=True)
        if r.returncode:
            raise RuntimeError(f"lpsim failed: {r.stderr.strip()}")
        from PIL import Image
        last = sorted(Path(d).glob("frame_*.ppm"))[-1]
        return Image.open(last).convert("RGB")


def sheet(path, out, ms=5000, nums=None, seed=1, cell=14, lpsim=None):
    """Write the check sheet PNG, return the number of cells. Columns = the numeric samples (or, without any, the last
    string key), rows = the other string keys; every cell labelled by row and column."""
    from PIL import Image, ImageDraw, ImageFont
    axes = sheet_axes(path, nums)
    exe = lpsim or lpsim_exe()
    skeys, nkeys = list(axes["strings"]), list(axes["nums"])
    col_keys = nkeys if nkeys else skeys[-1:]
    row_keys = [k for k in skeys if k not in col_keys]

    def vals(keys):
        pools = [[(k, v) for v in (axes["strings"].get(k) or axes["nums"][k])] for k in keys]
        return list(itertools.product(*pools)) or [()]
    cols, rows = vals(col_keys), vals(row_keys)
    label = lambda combo: " ".join(f"{k}={v}" for k, v in combo) or "-"
    font = ImageFont.load_default()
    probe = ImageDraw.Draw(Image.new("RGB", (1, 1)))
    lw = int(max(probe.textlength(label(r), font=font) for r in rows)) + 8
    lh, pad = 14, 4
    frames = {}
    for r_i, row in enumerate(rows):
        for c_i, col in enumerate(cols):
            frames[r_i, c_i] = _frame(exe, path, list(row) + list(col), ms, seed)
    fw, fh = next(iter(frames.values())).size
    cw, ch = fw * cell, fh * cell
    cw = max(cw, int(max(probe.textlength(label(c), font=font) for c in cols)) + 4)
    img = Image.new("RGB", (lw + len(cols) * (cw + pad), lh + len(rows) * (ch + pad)), (24, 24, 28))
    d = ImageDraw.Draw(img)
    for c_i, col in enumerate(cols):
        d.text((lw + c_i * (cw + pad), 1), label(col), fill=(230, 230, 230), font=font)
    for r_i, row in enumerate(rows):
        y = lh + r_i * (ch + pad)
        d.text((2, y + 2), label(row), fill=(230, 230, 230), font=font)
        for c_i in range(len(cols)):
            img.paste(frames[r_i, c_i].resize((fw * cell, fh * cell), Image.NEAREST), (lw + c_i * (cw + pad), y))
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    img.save(out)
    return len(rows) * len(cols)


# --- command line -------------------------------------------------------------------------------------

def find_scene(name, out_dir):
    p = Path(name)
    if p.suffix == ".lps" and p.is_file():
        return p
    hits = sorted(Path(out_dir).glob(f"*/{name}.lps"))
    if not hits:
        raise SystemExit(f"scenes.py: no built scene {name!r} in {out_dir} (run `scenes.py build {name}`)")
    return hits[0]


def uploader(profile):
    import led
    board = led.board_from(argparse.Namespace(host=None, profile=profile))

    def up(r):
        free = board.upload(r.name, r.path.read_bytes())
        print(f"{r.size}/{r.name}: uploaded to {board.host} ({free} KB free)")
    return up


def main(argv=None):
    ap = argparse.ArgumentParser(description="scene tooling", formatter_class=argparse.RawDescriptionHelpFormatter,
                                 epilog=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("names", nargs="*")
    b.add_argument("--watch", action="store_true")
    b.add_argument("--serve", nargs="?", const=DEFAULT_PORT, type=int, metavar="PORT")
    b.add_argument("--bind", default="127.0.0.1", metavar="HOST",
                   help="address to serve on; 0.0.0.0 = the whole LAN (the emulator page is at /emulator/)")
    b.add_argument("--upload", metavar="PROFILE")
    b.add_argument("--gen-dir", default=str(DEFAULT_GEN))
    b.add_argument("--out-dir", default=str(DEFAULT_OUT))
    s = sub.add_parser("sheet")
    s.add_argument("name")
    s.add_argument("--ms", type=int, default=5000)
    s.add_argument("--sheet-num", action="append", default=[], metavar="KEY=A,B,C")
    s.add_argument("--out", default="sheet.png")
    s.add_argument("--seed", type=int, default=1)
    s.add_argument("--out-dir", default=str(DEFAULT_OUT))
    a = ap.parse_args(argv)
    if a.cmd == "sheet":
        nums = {}
        for spec in a.sheet_num:
            k, _, v = spec.partition("=")
            nums[k] = [x for x in v.split(",") if x]
        n = sheet(find_scene(a.name, a.out_dir), a.out, a.ms, nums, a.seed)
        print(f"{a.out}: {n} cells")
        return 0
    w = Watcher(a.gen_dir, a.out_dir, a.names, on_built=uploader(a.upload) if a.upload and a.watch else None)
    results = w.build_all()
    if a.upload and not a.watch:
        up = uploader(a.upload)
        for r in results:
            if r.path:
                up(r)
    if a.serve is not None:
        srv = serve(w, a.serve, a.bind)
        print(f"serving {a.out_dir} on http://{a.bind}:{srv.server_address[1]}/ (changes: /changes, emulator: /emulator/)")
    if a.watch or a.serve is not None:
        print("watching generators, Ctrl+C to stop")
        try:
            w.run()
        except KeyboardInterrupt:
            pass
    return 1 if any(r.error for r in results) else 0


if __name__ == "__main__":
    sys.exit(main())
