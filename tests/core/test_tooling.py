"""Task 9b: tools/scenes.py (build, watch, serve, sheet), Scene.lint(), Scene.cost()."""
import json
import textwrap
import threading
import time
import urllib.request

import pytest
from PIL import Image

import scene as scene_mod
from scene import Scene, ByValue, Range, Plane, Still, Pass
from .lpshelper import ROOT


def load_tool(name):
    import importlib.util
    spec = importlib.util.spec_from_file_location(name, ROOT / "tools" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod

GEN = textwrap.dedent("""
    from scene import Scene

    def scene():
        sc = Scene(4, 3, seed=1)
        sc.layer("sky").state([(60, 60, {b}, 255)] * 12)
        return sc
""")


@pytest.fixture(scope="module")
def scenes():
    return load_tool("scenes")


def gendir(tmp_path, blue=80):
    g = tmp_path / "gen" / "4x3"
    g.mkdir(parents=True)
    (g / "demo.py").write_text(GEN.format(b=blue))
    (g / "old.py").write_text("import ledlib\nprint('old generator must not run')\ndef scene(p):\n    return p\n")
    return tmp_path / "gen", tmp_path / "out"


def weather_scene():
    sc = Scene(3, 2)
    base = sc.layer("base")
    for season in ("spring", "summer"):
        for time_ in ("day", "night"):
            base.state([(50 + 20 * (season == "summer"), 80 + 60 * (time_ == "day"), 70, 255)] * 6,
                       when=f"season={season}+time={time_}")
    sc.layer("fog", z=5, when="weather>1").state([(200, 200, 200, 255)] * 6)
    return sc


# --- build -----------------------------------------------------------------------------------------

def test_build_new_style_only(tmp_path, scenes):
    gen, out = gendir(tmp_path)
    res = scenes.build(gen, out)
    assert [r.name for r in res if r.path] == ["demo"]
    assert (out / "4x3" / "demo.lps").read_bytes()[:4] == b"LPS2"
    assert any(r.name == "old" and r.skipped for r in res)
    assert not (out / "4x3" / "old.lps").exists()


# --- sheet ------------------------------------------------------------------------------------------

def test_sheet_every_combination(tmp_path, scenes, lpsim):
    p = tmp_path / "w.lps"
    weather_scene().write(p)
    axes = scenes.sheet_axes(p, {"weather": [0, 2, 4]})
    assert axes["strings"] == {"season": ["spring", "summer"], "time": ["day", "night"]}
    out = tmp_path / "sheet.png"
    n = scenes.sheet(p, out, ms=1000, nums={"weather": [0, 2, 4]}, lpsim=lpsim.exe)
    assert n == 2 * 2 * 3
    im = Image.open(out)
    assert im.width > 3 * 3 and im.height > 2 * 4          # a grid larger than one frame


# --- lint -------------------------------------------------------------------------------------------

def codes(sc):
    return {c for c, _, _ in sc.lint()}


def test_lint_clean_scene():
    sc = Scene(4, 4)
    sc.layer("a").state([(120, 90, 60, 255)] * 16)
    assert sc.lint() == []


def test_lint_pure_white_and_dark():
    sc = Scene(4, 4)
    px = [(120, 90, 60, 255)] * 16
    px[5] = (255, 255, 255, 255)
    px[6] = (10, 5, 5, 255)
    sc.layer("a").state(px)
    sp = sc.sprite([[[(255, 255, 255, 255)]]])
    assert {"white", "dark"} <= codes(sc)
    w = [x for x in sc.lint() if x[0] == "white"]
    assert any("layer 'a'" in x[2] for x in w) and any("sprite" in x[2] for x in w)


def test_lint_half_pixel_line():
    sc = Scene(6, 5)
    px = [(0, 0, 0, 0)] * 30
    for y in range(1, 4):                       # a vertical line between columns 2 and 3
        px[y * 6 + 2] = px[y * 6 + 3] = (180, 140, 90, 128)
    sc.layer("d", z=3).state(px)
    assert "halfpixel" in codes(sc)
    sc2 = Scene(6, 5)
    px = [(0, 0, 0, 0)] * 30
    for y in range(1, 4):
        px[y * 6 + 2] = (180, 140, 90, 255)     # one whole pixel wide: fine
    sc2.layer("d", z=3).state(px)
    assert "halfpixel" not in codes(sc2)


def test_lint_pools():
    sc = Scene(8, 8)
    base = sc.layer("l")
    base.state([(120, 90, 60, 255)] * 64)
    sp = sc.sprite([[[(200, 100, 50, 255)]]])
    sc.obj(sp, base, Pass([(-2, 2), (10, 2)], speed=3), max_alive=20)
    sc.particles([(200, 200, 200, 255)], [Plane(base)], rate=5, max_alive=30)
    assert {"objpool"} == codes(sc)
    sc.psrcs[0] = bytes([sc.psrcs[0][0], sc.psrcs[0][1], sc.psrcs[0][2], 65]) + sc.psrcs[0][4:]
    assert "partpool" in codes(sc)


# --- cost -------------------------------------------------------------------------------------------

def test_cost_monotonic_in_particles():
    def mk(n, n_src=1):
        sc = Scene(13, 11)
        l = sc.layer("l")
        l.state([(120, 90, 60, 255)] * 143)
        for _ in range(n_src):
            sc.particles([(200, 200, 200, 255)], [Plane(l)], rate=5, max_alive=n)
        return sc
    c = [mk(n).cost() for n in (1, 8, 32, 64)]
    assert c == sorted(c) and len(set(c)) == 4
    assert mk(8, 2).cost() > mk(8, 1).cost()


def test_cost_features_add():
    sc = Scene(13, 11)
    l = sc.layer("l")
    l.state([(120, 90, 60, 255)] * 143)
    base = sc.cost()
    assert base > 0
    l.flicker([(1, 1), (2, 2)], strength=0.3)
    withmod = sc.cost()
    assert withmod > base
    sc.layer("l2", z=2).state([(0, 0, 0, 0)] * 143)
    assert sc.cost() > withmod
    assert sc.cost(crosstalk=True) > sc.cost()


# --- watch / serve ----------------------------------------------------------------------------------

def test_watch_rebuilds_within_2s(tmp_path, scenes):
    gen, out = gendir(tmp_path, blue=80)
    w = scenes.Watcher(gen, out, interval=0.1)
    w.build_all()
    first = (out / "4x3" / "demo.lps").read_bytes()
    t = threading.Thread(target=w.run, daemon=True)
    t.start()
    try:
        time.sleep(0.3)
        g = gen / "4x3" / "demo.py"
        g.write_text(GEN.format(b=200))
        t0 = time.time()
        while time.time() - t0 < 2 and (out / "4x3" / "demo.lps").read_bytes() == first:
            time.sleep(0.05)
        assert (out / "4x3" / "demo.lps").read_bytes() != first
        assert time.time() - t0 < 2
        assert w.version >= 2
    finally:
        w.stop()
        t.join(2)


def test_serve_cors_and_changes(tmp_path, scenes):
    gen, out = gendir(tmp_path)
    w = scenes.Watcher(gen, out, interval=0.1)
    w.build_all()
    srv = scenes.serve(w, 0)
    port = srv.server_address[1]
    try:
        r = urllib.request.urlopen(f"http://127.0.0.1:{port}/4x3/demo.lps")
        assert r.headers["Access-Control-Allow-Origin"] == "*"
        assert r.read()[:4] == b"LPS2"
        v0 = json.load(urllib.request.urlopen(f"http://127.0.0.1:{port}/changes"))
        (gen / "4x3" / "demo.py").write_text(GEN.format(b=222))
        w.poll_once()
        r = urllib.request.urlopen(f"http://127.0.0.1:{port}/changes")
        assert r.headers["Access-Control-Allow-Origin"] == "*"
        v1 = json.load(r)
        assert v1["version"] > v0["version"]
        assert v1["scenes"]["4x3/demo"] == v1["version"]
        # long poll: answers at once when `since` is behind
        t0 = time.time()
        json.load(urllib.request.urlopen(f"http://127.0.0.1:{port}/changes?since={v0['version']}"))
        assert time.time() - t0 < 1
    finally:
        srv.shutdown()


def test_serve_refuses_paths_outside_its_dirs(tmp_path, scenes):
    """/emulator/<rel> and the scenes dir must never serve a file outside emulator/ or the output dir: raw `..`,
    URL-encoded `%2e%2e`, absolute paths and directories all answer 404; only GET of files is served."""
    import http.client
    gen, out = gendir(tmp_path)
    w = scenes.Watcher(gen, out, interval=0.1)
    w.build_all()
    (tmp_path / "secret.txt").write_text("secret")
    srv = scenes.serve(w, 0)
    port = srv.server_address[1]

    def get(path, method="GET"):
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        c.putrequest(method, path, skip_accept_encoding=True)   # sent verbatim: no client-side normalisation
        c.endheaders()
        r = c.getresponse()
        body = r.read()
        c.close()
        return r.status, body

    try:
        bad = ["/emulator/../secrets.example.yaml", "/emulator/../../../../../../etc/passwd",
               "/emulator/%2e%2e/secrets.example.yaml", "/emulator/%2E%2E/%2e%2e/%2e%2e/etc/passwd",
               "/emulator/..%2fsecrets.example.yaml", "/emulator//etc/passwd", "/emulator/%2fetc%2fpasswd",
               "/../secret.txt", "/%2e%2e/secret.txt", "/..%2fsecret.txt", "//etc/passwd", "/%2fetc%2fpasswd",
               "/4x3/../../secret.txt", "/4x3/", "/4x3", "/emulator/../emulator/../secrets.example.yaml"]
        for p in bad:
            status, body = get(p)
            assert status == 404, (p, status)
            assert b"secret" not in body and b"root:" not in body, p
        assert get("/emulator/")[0] == 200
        assert get("/emulator")[0] == 200
        status, body = get("/emulator/index.html")
        assert status == 200 and b"<" in body
        status, body = get("/emulator/lp.js")
        assert status == 200
        status, body = get("/4x3/demo.lps")
        assert status == 200 and body[:4] == b"LPS2"
        assert get("/changes?since=-1")[0] == 200
        assert get("/4x3/demo.lps", "POST")[0] in (404, 405, 501)
        assert get("/4x3/demo.lps", "PUT")[0] in (404, 405, 501)
    finally:
        srv.shutdown()
