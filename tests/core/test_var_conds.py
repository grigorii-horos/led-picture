"""Task 11b: conditions read scene variables as well as values (`when='flash>0'`), at every site that takes a
`when` (layers, map states, tints, objects, particle sources, clips, events). docs/format.md, COND."""
import struct
import zlib

import pytest

from scene import Scene, Range, Rect, Plane, Still

FULL = 255 * 256


def write(tmp_path, sc, name="v.lps"):
    p = tmp_path / name
    sc.write(p)
    return p


def flashing(w=3, h=1, seed=1):
    """a variable `f` that is 1 for 500 ms every second (first firing at 1000 ms), 0 otherwise"""
    sc = Scene(w, h, seed=seed)
    sc.var("f", 0)
    sc.event(every_ms=1000, var="f", to=1, rise_ms=0, hold=500, fall_ms=0)
    return sc


def on_off(tr, fn):
    """fn(frame) at moments well inside an 'f = 1' window and an 'f = 0' window"""
    by = {f["t"]: f for f in tr}
    return [fn(by[t]) for t in (1300, 2300)], [fn(by[t]) for t in (600, 1800, 2800)]


def red(f, x=0):
    return f["px"][x * 3]


def test_layer_condition_on_a_variable(tmp_path, lpsim):
    sc = flashing()
    sc.layer("l", when="f>0", fade_ms=0).state([(255, 0, 0, 255)] * 3)
    p = write(tmp_path, sc)
    tr = lpsim.trace(p, "--ms", 3000, "--every", 20)
    on, off = on_off(tr, red)
    assert all(v == FULL for v in on) and all(v == 0 for v in off)
    assert [f["px"] for f in tr] == [f["px"] for f in lpsim.trace(p, "--ms", 3000, "--every", 20, "--no-cache")]


def test_map_state_and_negation_on_a_variable(tmp_path, lpsim):
    sc = flashing()
    L = sc.layer("l")
    L.state([(255, 0, 0, 255)] * 3, when="f>=0.5", fade_ms=0)
    L.state([(0, 0, 255, 255)] * 3, when="!f>0", fade_ms=0)
    tr = lpsim.trace(write(tmp_path, sc), "--ms", 3000, "--every", 20)
    on, off = on_off(tr, lambda f: (f["px"][0], f["px"][2]))
    assert all(v == (FULL, 0) for v in on) and all(v == (0, FULL) for v in off)


def test_tint_condition_on_a_bare_variable_name(tmp_path, lpsim):
    sc = flashing()
    sc.layer("l").state([(0, 0, 0, 255)] * 3)
    sc.tint((255, 0, 0, 255), when="f", z=5, fade_ms=0)        # a bare name: the variable is not 0
    tr = lpsim.trace(write(tmp_path, sc), "--ms", 3000, "--every", 20)
    on, off = on_off(tr, red)
    assert all(v == FULL for v in on) and all(v == 0 for v in off)


def test_object_condition_on_a_variable(tmp_path, lpsim):
    sc = flashing()
    sc.obj(sc.sprite([[[(255, 0, 0, 255)]]]), sc.layer("l"), Still((1, 0)), when="f>0", fade_ms=0)
    tr = lpsim.trace(write(tmp_path, sc), "--ms", 3000, "--every", 20)
    on, off = on_off(tr, lambda f: red(f, 1))
    assert all(v == FULL for v in on) and all(v == 0 for v in off)


def test_particle_source_condition_on_a_variable(tmp_path, lpsim):
    sc = flashing(w=5, h=5)
    L = sc.layer("l")
    sc.particles([(255, 255, 255, 255)], [Plane(L)], rate=20, velocity=10, area=Rect(0, 0, 5, 1), max_alive=64,
                 when="f>0")
    st = {f["pt"]: f["p"][0]["spawned"] for f in lpsim.pstats(write(tmp_path, sc), "--ms", 3000, "--every", 20)}
    assert st[980] == 0                                                  # nothing before the first firing
    assert st[1500] - st[1000] >= 8                                     # 20/s while f = 1
    assert st[2000] - st[1540] == 0                                     # none while f = 0


def test_clip_condition_on_a_variable(tmp_path, lpsim):
    sc = flashing()
    top = sc.layer("fx")
    sc.clip([[(255, 0, 0, 255)] * 3, [(0, 255, 0, 255)] * 3], 100, top, when="f>0", loop=True)
    tr = lpsim.trace(write(tmp_path, sc), "--ms", 3000, "--every", 20)
    on, off = on_off(tr, lambda f: f["clipmem"])
    assert all(v > 0 for v in on) and all(v == 0 for v in off)


def test_event_condition_on_another_variable(tmp_path, lpsim):
    sc = flashing()
    sc.layer("l").state([(0, 0, 0, 255)] * 3)
    sc.var("g", 0)
    sc.event(every_ms=100, var="g", to=1, rise_ms=0, hold=40, fall_ms=0, when="f>0")
    tr = lpsim.trace(write(tmp_path, sc), "--ms", 3000, "--every", 20)
    g = {f["t"]: f["vars"][1] for f in tr}
    assert all(g[t] == 0 for t in g if t < 1000)                         # counts down only while f > 0
    assert any(g[t] for t in g if 1000 <= t < 1500)
    assert all(g[t] == 0 for t in g if 1700 <= t < 2000)


def test_writer_variable_literals():
    sc = flashing()
    with pytest.raises(ValueError, match="variable"):
        sc.layer("x", when="f=1")                                        # '=' compares strings: not for a variable
    sc.layer("y", when="f>0.5+!f>=1")
    recs = sc._lit_recs
    assert recs[0][:2] == bytes([3, 0x80]) and recs[1][:2] == bytes([5, 0x80])


def test_core_rejects_a_literal_naming_an_unknown_variable(tmp_path, lpsim):
    sc = flashing()
    sc.layer("l", when="f>0").state([(0, 0, 0, 255)] * 3)
    raw = bytearray(write(tmp_path, sc).read_bytes())
    body = bytearray(zlib.decompress(bytes(raw[20:])))
    pat = b"\x03\x80" + b"0"
    assert body.count(pat) == 1
    body = body.replace(pat, b"\x03\x85" + b"0")
    bad = bytes(raw[:12]) + struct.pack("<I", len(body)) + bytes(raw[16:20]) + zlib.compress(bytes(body))
    (tmp_path / "bad.lps").write_bytes(bad)
    r = lpsim(tmp_path / "bad.lps", "--ms", 0, check=False)
    assert r.returncode == 2 and "variable" in r.stderr


def test_sheet_literals_leave_variables_out(tmp_path):
    from .test_tooling import load_tool
    sc = flashing()
    sc.layer("l", when="f>0+season=winter").state([(0, 0, 0, 255)] * 3)
    assert load_tool("scenes").scene_literals(write(tmp_path, sc)) == [("season", "=", "winter")]
