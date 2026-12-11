"""Hostile files: parser caps (margin, canvas, record counts, modifier pixels, line anchors), the exact memory a
scene needs before it is allocated, and forward compatibility (unknown kinds / tags skipped and counted)."""
import json
import resource
import struct
import subprocess
import time
import zlib

import pytest

from scene import Scene, Still, Pass, Hover, Rect, Mask, Range, ByValue
from .lpshelper import make_lps, solid

W1 = (255, 255, 255, 255)
AS_LIMIT = 512 << 20          # the simulator runs under this address-space limit: a huge allocation fails loudly


def _limit():
    resource.setrlimit(resource.RLIMIT_AS, (AS_LIMIT, AS_LIMIT))


def run(lpsim, path, *args, timeout=20):
    return subprocess.run([str(lpsim.exe), str(path), *map(str, args)], capture_output=True, text=True,
                          preexec_fn=_limit, timeout=timeout)


def refused(lpsim, path, words):
    r = run(lpsim, path)
    assert r.returncode == 2, (r.returncode, r.stderr)
    assert words in r.stderr, r.stderr
    assert "bad_alloc" not in r.stderr and "terminate" not in r.stderr


def sections(data):
    body = zlib.decompress(data[20:])
    out, i = [], 0
    while i < len(body):
        tag, n = body[i], int.from_bytes(body[i + 1:i + 4], "little")
        out.append([tag, bytearray(body[i + 4:i + 4 + n])])
        i += 4 + n
    return out


def assemble(data, secs, margin=None):
    body = b"".join(bytes([t]) + len(p).to_bytes(3, "little") + bytes(p) for t, p in secs)
    head = bytearray(data[:20])
    head[12:16] = struct.pack("<I", len(body))
    if margin is not None:
        head[16] = margin
    return bytes(head) + zlib.compress(body)


def rec(kind, payload):
    return bytes([kind]) + struct.pack("<H", len(payload)) + payload


def records(p):
    out, j = [], 0
    while j < len(p):
        k, ln = p[j], int.from_bytes(p[j + 1:j + 3], "little")
        out.append((j, k, ln))
        j += 3 + ln
    return out


def dot():
    return [[[W1]]]


# --- caps ------------------------------------------------------------------------------------------------

def test_huge_margin_refused(tmp_path, lpsim):
    sc = Scene(4, 3, seed=1)
    sc.layer("a").state([W1] * (4 * 3))
    data = sc.write(tmp_path / "ok.lps")
    bad = bytearray(data)
    bad[16] = 200
    (tmp_path / "m.lps").write_bytes(bytes(bad))
    refused(lpsim, tmp_path / "m.lps", "margin")
    with pytest.raises(ValueError, match="margin"):
        Scene(4, 3, margin=9)
    Scene(4, 3, margin=8)


def test_huge_canvas_refused(tmp_path, lpsim):
    # no MAPS record checks the canvas here: the header alone asks for 255 x 255
    data = make_lps(1, 1, [], margin=0)
    bad = bytearray(data)
    bad[6] = bad[7] = 255
    (tmp_path / "c.lps").write_bytes(bytes(bad))
    refused(lpsim, tmp_path / "c.lps", "canvas")
    with pytest.raises(ValueError, match="canvas"):
        Scene(200, 200, margin=0)


def test_many_layers_refused(tmp_path, lpsim):
    layers = [(i, solid(1, 1, (i, 0, 0, 255))) for i in range(65)]
    (tmp_path / "l.lps").write_bytes(make_lps(1, 1, layers))
    refused(lpsim, tmp_path / "l.lps", "layers")
    (tmp_path / "l64.lps").write_bytes(make_lps(1, 1, layers[:64]))
    assert run(lpsim, tmp_path / "l64.lps").returncode == 0
    sc = Scene(1, 1)
    for i in range(64):
        sc.layer(f"l{i}")
    with pytest.raises(ValueError, match="layers"):
        sc.layer("one too many")


@pytest.mark.parametrize("what,make,words", [
    ("tints", lambda sc, i: sc.tint((0, 0, 0, 10)), "tints"),
    ("mods", lambda sc, i: sc.layers[0].blink((0, 0), 100, 100), "modifiers"),
    ("sprites", lambda sc, i: sc.sprite(dot()), "sprites"),
    ("groups", lambda sc, i: sc.group(f"g{i}", 1), "groups"),
    ("brights", lambda sc, i: sc.brightness(0), "brightness"),
])
def test_record_counts_capped_in_the_writer(what, make, words):
    from scene import LIMITS
    sc = Scene(2, 2)
    sc.layer("a").state([W1] * 4)
    for i in range(LIMITS[what]):
        make(sc, i)
    with pytest.raises(ValueError, match=words):
        make(sc, LIMITS[what])


def _dup_records(data, tag, kind, total):
    """repeat the first record of `kind` in section `tag` until there are `total` of them"""
    secs = sections(data)
    for s in secs:
        if s[0] == tag:
            for j, k, ln in records(s[1]):
                if k == kind:
                    r = bytes(s[1][j:j + 3 + ln])
                    have = sum(1 for _, kk, _ in records(s[1]) if kk == kind)
                    s[1] += r * (total - have)
                    break
    return assemble(data, secs)


@pytest.mark.parametrize("tag,kind,cap,words", [
    (5, 1, 64, "tints"), (6, 2, 64, "modifiers"), (7, 1, 128, "sprites"), (7, 2, 32, "groups"),
    (7, 3, 128, "objects"), (7, 4, 64, "lines"), (8, 2, 32, "particle sources"), (8, 1, 16, "surfaces"),
    (5, 2, 16, "brightness"),
])
def test_record_counts_capped_in_the_core(tmp_path, lpsim, tag, kind, cap, words):
    sc = Scene(4, 3, seed=1)
    a = sc.layer("a")
    a.state([W1] * 12)
    a.blink((0, 0), 100, 100)
    sc.tint((0, 0, 0, 10))
    sc.brightness(0)
    sc.group("g", 1)
    o = sc.obj(sc.sprite(dot()), a, Still((1, 1)))
    sc.line(o, (2, 2), W1, a)
    surf = sc.surface(Rect(0, 2, 4, 1), 4)
    sc.particles([W1], [sc_plane(a, surf)], rate=1)
    data = sc.write(tmp_path / "ok.lps")
    assert run(lpsim, tmp_path / "ok.lps").returncode == 0
    (tmp_path / "at.lps").write_bytes(_dup_records(data, tag, kind, cap))
    r = run(lpsim, tmp_path / "at.lps")
    assert r.returncode == 0, r.stderr
    (tmp_path / "over.lps").write_bytes(_dup_records(data, tag, kind, cap + 1))
    refused(lpsim, tmp_path / "over.lps", words)


def sc_plane(layer, surf):
    from scene import Plane
    return Plane(layer, surface=surf)


def test_modifier_pixels_capped(tmp_path, lpsim):
    # 64 full-canvas masks on a 125 x 125 canvas: about a million targeted pixels, far over the total cap
    sc = Scene(121, 121, margin=2, seed=1)
    a = sc.layer("a")
    a.blink(Mask([True] * (125 * 125)), 100, 100)
    data = sc.write(tmp_path / "ok.lps")
    (tmp_path / "many.lps").write_bytes(_dup_records(data, 6, 2, 64))
    refused(lpsim, tmp_path / "many.lps", "modifier pixels")


def test_far_line_anchors_are_clamped(tmp_path, lpsim):
    sc = Scene(4, 3, seed=1)
    a = sc.layer("a")
    sc.line((0, 0), (3, 2), W1, a)
    data = sc.write(tmp_path / "ok.lps")
    secs = sections(data)
    for s in secs:
        if s[0] == 7:
            j, k, ln = records(s[1])[0]
            q = j + 3
            # anchor b: fixed at (2^31 - 1, 2^31 - 1) q8, about 8 million pixels away
            s[1][q + 11 + 2:q + 11 + 10] = struct.pack("<ii", 0x7FFFFFFF, 0x7FFFFFFF)
    (tmp_path / "far.lps").write_bytes(assemble(data, secs))
    t0 = time.time()
    r = run(lpsim, tmp_path / "far.lps", "--ms", 2000, "--every", 1, timeout=30)   # unclamped: ~16e9 steps
    assert r.returncode == 0, r.stderr
    assert time.time() - t0 < 3
    with pytest.raises(ValueError, match="anchor"):
        sc.line((0, 0), (1000, 0), W1, a)


# --- the memory a scene needs ----------------------------------------------------------------------------

def needed(lpsim, path):
    r = run(lpsim, path, "--needed")
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def test_needed_bytes_match_what_load_allocates(tmp_path, lpsim):
    from .parity_scenes import SCENES
    for name, (make, _) in SCENES.items():
        p = tmp_path / f"{name}.lps"
        make().write(p)
        n = needed(lpsim, p)
        # measured: bytes the load and the first render allocate (counted by lpsim's allocator hook)
        assert n["measured"] <= n["needed"] <= n["measured"] * 1.05 + 4096, (name, n)
        assert 0 < n["block"] <= n["needed"]


def test_needed_bytes_known_before_allocation(tmp_path, lpsim):
    # a legal but heavy scene: big canvas, a full-canvas flicker on many layers. lpsim --needed parses only
    sc = Scene(121, 121, margin=2, seed=1)
    for i in range(4):
        sc.layer(f"l{i}").flicker(Mask([True] * (121 * 121)), strength=0.5)
    sc.write(tmp_path / "big.lps")
    r = run(lpsim, tmp_path / "big.lps", "--needed", "--no-load")
    assert r.returncode == 0, r.stderr
    n = json.loads(r.stdout)
    assert n["needed"] > 2 << 20 and "measured" not in n   # MBs: what the firmware compares with its free PSRAM


# --- forward compatibility: unknown kinds and tags are skipped and counted ---------------------------------

def every_section(tmp_path):
    """a scene that writes all eleven sections"""
    from scene import Plane
    sc = Scene(4, 3, seed=5)
    bg = sc.layer("bg")
    bg.state([(10, 20, 30, 255)] * 12)
    bg.state([(40, 0, 0, 255)] * 12, when="season=winter")
    a = sc.layer("a")
    a.state([(0, 0, 0, 0)] * 12)
    a.blink((1, 1), 300, 300)
    sc.tint((0, 0, 40, 60), when="time=night")
    sc.brightness(0)
    o = sc.obj(sc.sprite(dot()), a, Still((2, 1)), variants=[(255, 0, 0)])
    sc.line(o, (0, 2), (0, 255, 0, 255), a)
    surf = sc.surface(Rect(0, 2, 4, 1), 4)
    sc.particles([W1], [Plane(a, surface=surf)], rate=2)
    sc.warmup(500)
    sc.var("v", 0)
    sc.event(every_ms=700, var="v", to=1, rise_ms=50, hold=100, fall_ms=50)
    fx = sc.layer("fx", z=9)
    sc.clip([[(255, 0, 0, 255) if i == k else (0, 0, 0, 0) for i in range(12)] for k in range(2)], 100, fx,
            loop=True)
    p = tmp_path / "all.lps"
    data = sc.write(p)
    assert sorted(t for t, _ in sections(data)) == list(range(1, 12))
    return data


def frames(lpsim, path):
    r = run(lpsim, path, "--ms", 2000, "--every", 100, "--trace")
    assert r.returncode == 0, r.stderr
    tr = [json.loads(l) for l in r.stdout.splitlines()]
    return tr, [(f["px"], f["level"], f["objs"], f["vars"]) for f in tr]


@pytest.mark.parametrize("tag", range(1, 12))
def test_unknown_record_kind_skipped_and_counted(tmp_path, lpsim, tag):
    data = every_section(tmp_path)
    clean, want = frames(lpsim, tmp_path / "all.lps")
    assert clean[0]["warnings"] == 0
    secs = sections(data)
    for s in secs:
        if s[0] == tag:
            s[1] += rec(99, b"future")
    (tmp_path / "x.lps").write_bytes(assemble(data, secs))
    tr, got = frames(lpsim, tmp_path / "x.lps")
    assert tr[0]["warnings"] == 1
    assert got == want


def test_unknown_section_tag_skipped_and_counted(tmp_path, lpsim):
    data = every_section(tmp_path)
    _, want = frames(lpsim, tmp_path / "all.lps")
    secs = sections(data)
    secs.insert(3, [200, bytearray(rec(1, b"from the future"))])
    secs.append([77, bytearray(b"")])
    (tmp_path / "x.lps").write_bytes(assemble(data, secs))
    tr, got = frames(lpsim, tmp_path / "x.lps")
    assert tr[0]["warnings"] == 2
    assert got == want


def _patch_first(data, tag, kind, fn):
    secs = sections(data)
    for s in secs:
        if s[0] == tag:
            for j, k, ln in records(s[1]):
                if k == kind:
                    fn(s[1], j + 3, ln)
                    break
    return assemble(data, secs)


def test_unknown_variant_kind_skipped(tmp_path, lpsim):
    sc = Scene(4, 1, seed=1)
    a = sc.layer("a")
    sc.obj(sc.sprite(dot()), a, Still((1, 0)), variants=[(255, 0, 0), (0, 0, 255)])
    data = sc.write(tmp_path / "v.lps")

    def bad_variant(b, q, ln):
        b[q + 21] = 9                     # the first variant's kind (after the 21-byte object head)
    (tmp_path / "x.lps").write_bytes(_patch_first(data, 7, 3, bad_variant))
    tr, _ = frames(lpsim, tmp_path / "x.lps")
    assert tr[0]["warnings"] == 1
    px = tr[-1]["px"]
    assert px[3:6] == [0, 0, 255 * 256]   # only the known (blue) variant is left


def test_unknown_target_and_anchor_kind_skip_their_record(tmp_path, lpsim):
    sc = Scene(4, 3, seed=1)
    a = sc.layer("a")
    a.state([W1] * 12)
    a.blink((1, 1), 300, 300)
    o = sc.obj(sc.sprite(dot()), a, Still((2, 1)))
    sc.line(o, (0, 2), (0, 255, 0, 255), a)
    data = sc.write(tmp_path / "t.lps")

    def bad_target(b, q, ln):
        b[q + 1] = 9                      # after u8 layer: the target kind
    (tmp_path / "x.lps").write_bytes(_patch_first(data, 6, 2, bad_target))
    tr, _ = frames(lpsim, tmp_path / "x.lps")
    assert tr[0]["warnings"] == 1

    def bad_anchor(b, q, ln):
        b[q + 1] = 9                      # after u8 layer: anchor a's kind
    (tmp_path / "y.lps").write_bytes(_patch_first(data, 7, 4, bad_anchor))
    tr, _ = frames(lpsim, tmp_path / "y.lps")
    assert tr[0]["warnings"] == 1


# --- a long run: the player's millisecond clock wraps (u32, 49.7 days) ----------------------------------------

def test_past_2_32_ms_frames_stay_sane(tmp_path, lpsim):
    from scene import Plane, Pass
    sc = Scene(6, 4, seed=3)
    bg = sc.layer("bg")
    bg.state([(10, 20, 30, 255)] * 24)
    bg.blink((0, 0), 300, 300)
    a = sc.layer("a")
    sc.obj(sc.sprite([[[W1]], [[(255, 0, 0, 255)]]], 250), a, Still((1, 1)))
    sc.obj(sc.sprite(dot()), a, Pass([(-3, 2), (9, 2)], speed=4, pause=Range(100, 2000)), max_alive=3)
    surf = sc.surface(Rect(0, 3, 6, 1), 4)
    sc.particles([W1], [Plane(a, surface=surf)], rate=3, velocity=8, lie_ms=Range(500, 2000), max_alive=16)
    sc.var("v", 0)
    sc.event(every_ms=3000, var="v", to=1, rise_ms=100, hold=200, fall_ms=100)
    sc.brightness(ByValue("x", {0: 0, 1: 1}, fade_ms=500))
    fx = sc.layer("fx", z=9)
    sc.clip([[(0, 255, 0, 255) if i == k else (0, 0, 0, 0) for i in range(24)] for k in range(2)], 100, fx,
            loop=True)
    sc.write(tmp_path / "long.lps")
    total = (1 << 32) + (1 << 28)              # past the wrap of a u32 millisecond clock
    every = 1 << 27
    r = run(lpsim, tmp_path / "long.lps", "--ms", total, "--every", every, "--step", 10000, "--trace",
            "--set-at", f"{(1 << 32) + 1000}:x=1", timeout=120)
    assert r.returncode == 0, r.stderr
    tr = [json.loads(l) for l in r.stdout.splitlines()]
    assert len(tr) == total // every + 1 and tr[-1]["t"] == total   # the simulator's own clock does not wrap
    for f in tr:
        assert f["objs"][0] == 1 and f["objs"][1] <= 3
        px = f["px"]
        assert len(px) == 6 * 4 * 3 and max(px) > 0                   # the background is there
    assert tr[-1]["level"] == 256                                      # a value set after the wrap still acts
    r = run(lpsim, tmp_path / "long.lps", "--ms", total, "--every", every, "--step", 10000, "--pstats", timeout=120)
    assert r.returncode == 0, r.stderr
    for f in map(json.loads, r.stdout.splitlines()):
        assert f["p"][0]["alive"] <= 16 and f["p"][0]["lying"] <= 4 + 8   # pools bounded (max_lying + slack)


# --- caps found in review (2026-12): conditions, ByValue points, fading params counted over the whole scene -----

def test_conditions_capped_in_the_core(tmp_path, lpsim):
    # a COND record is 4 bytes in the file and a few dozen in memory: uncapped, a 1 KB upload asked for ~14 MB
    sc = Scene(4, 3, seed=1)
    sc.layer("a", when="x").state([W1] * 12)
    data = sc.write(tmp_path / "ok.lps")
    (tmp_path / "at.lps").write_bytes(_dup_records(data, 2, 2, 1024))
    r = run(lpsim, tmp_path / "at.lps")
    assert r.returncode == 0, r.stderr
    (tmp_path / "over.lps").write_bytes(_dup_records(data, 2, 2, 1025))
    refused(lpsim, tmp_path / "over.lps", "conditions")


def test_conditions_capped_in_the_writer():
    from scene import LIMITS
    sc = Scene(2, 2)
    whens = [f"l{i}+!l{j}" for i in range(32) for j in range(32) if i != j] + \
        [f"l{i}+l{j}" for i in range(32) for j in range(i + 1, 32)]
    for w in whens[:LIMITS["conds"]]:
        sc._cond(w)
    with pytest.raises(ValueError, match="conditions"):
        sc._cond(whens[LIMITS["conds"]])


def _points_scene(groups):
    sc = Scene(2, 2, seed=1)
    sc.layer("a").state([W1] * 4)
    for i in range(groups):
        sc.group(f"g{i}", ByValue("x", {k: 1 for k in range(255)}))
    return sc


def test_byvalue_points_capped_in_the_core(tmp_path, lpsim, monkeypatch):
    import scene
    _points_scene(16).write(tmp_path / "at.lps")   # 16 x 255 = 4080 points
    assert run(lpsim, tmp_path / "at.lps").returncode == 0
    monkeypatch.setitem(scene.LIMITS, "points", 1 << 20)
    _points_scene(17).write(tmp_path / "over.lps")
    refused(lpsim, tmp_path / "over.lps", "ByValue points")


def test_byvalue_points_capped_in_the_writer(tmp_path):
    _points_scene(16).write(tmp_path / "at.lps")
    with pytest.raises(ValueError, match="ByValue points"):
        _points_scene(17).write(tmp_path / "over.lps")


def test_fading_params_counted_over_the_whole_scene(tmp_path):
    # modifier params are encoded while the scene is built, layer params in write(): both count against one cap
    from scene import MAX_FADES
    sc = Scene(2, 2, seed=1)
    a = sc.layer("a", dy=ByValue("x", {0: 0, 1: 1}, fade_ms=100))
    a.state([W1] * 4)
    for _ in range(MAX_FADES):
        a.flicker((0, 0), strength=ByValue("x", {0: 0, 1: 1}, fade_ms=100))
    with pytest.raises(ValueError, match="fade_ms"):
        sc.write(tmp_path / "f.lps")


def test_write_twice_counts_the_same(tmp_path):
    sc = _points_scene(16)
    assert sc.write(tmp_path / "a.lps") == sc.write(tmp_path / "b.lps")


# --- extreme values found in review (2026-12): full-width ranges, int32 differences ------------------------------

def test_full_int32_range_does_not_divide_by_zero(tmp_path, lpsim):
    # Range(lo, hi) spanning all of int32 (q8): hi - lo + 1 wrapped to 0 and the draw took next() % 0
    lo, hi = -8388608, (2 ** 31 - 1) / 256   # q8 INT32_MIN .. INT32_MAX
    sc = Scene(9, 1, seed=1)
    sc.obj(sc.sprite(dot(), 100), sc.layer("a"),
           Hover([(2, 0), (6, 0)], speed=30, dwell=Range(100, 100), leave_chance=Range(lo, hi)))
    sc.write(tmp_path / "h.lps")
    r = run(lpsim, tmp_path / "h.lps", "--ms", 5000)
    assert r.returncode == 0, (r.returncode, r.stderr)
    sc = Scene(4, 3, seed=1)
    a = sc.layer("a")
    sc.particles([W1], [sc_plane(a, None)], rate=20, velocity=Range(lo, hi), life=500)
    sc.write(tmp_path / "p.lps")
    r = run(lpsim, tmp_path / "p.lps", "--ms", 3000)
    assert r.returncode == 0, (r.returncode, r.stderr)


def test_byvalue_between_far_points(tmp_path, lpsim):
    # b.res - a.res overflowed int32 before it was widened: halfway between -5e6 and 5e6 gave about -8.4e6 px
    sc = Scene(4, 3, seed=1)
    sc.layer("a", dy=ByValue("k", {0: -5e6, 1: 5e6})).state([W1] * 12)
    sc.write(tmp_path / "d.lps")
    tr = lpsim.trace(tmp_path / "d.lps", "--ms", 100, "--set", "k=0.5")
    assert any(any(f["px"]) for f in tr)


def test_event_to_far_above_rest(tmp_path, lpsim):
    # e.to - rest overflowed int32: the variable never rose
    sc = Scene(2, 2, seed=1)
    sc.layer("a").state([W1] * 4)
    sc.var("v", -1)
    sc.event(every_ms=500, var="v", to=8388607, rise_ms=0, hold=1000, fall_ms=0)
    sc.write(tmp_path / "e.lps")
    tr = lpsim.trace(tmp_path / "e.lps", "--ms", 3000, "--every", 50)
    assert max(f["vars"][0] for f in tr) > 0


@pytest.fixture(scope="module")
def lpsim_ubsan(tmp_path_factory):
    import shutil
    from .lpshelper import LPSIM_DIR
    cxx = shutil.which("g++") or shutil.which("c++")
    if not cxx:
        pytest.skip("no C++ compiler")
    exe = tmp_path_factory.mktemp("ubsan") / "lpsim"
    core = LPSIM_DIR.parents[1] / "firmware" / "components" / "lp_core"
    r = subprocess.run([cxx, "-O1", "-std=c++17", "-fsanitize=undefined", "-fno-sanitize-recover=undefined",
                        f"-I{core}", "-o", str(exe), str(LPSIM_DIR / "main.cpp"), *map(str, core.glob("*.cpp")), "-lz"],
                       capture_output=True, text=True)
    if r.returncode:
        pytest.skip("no UBSan: " + r.stderr[-300:])
    return exe


def test_no_signed_overflow_on_extreme_values(tmp_path, lpsim_ubsan):
    sc = Scene(9, 1, seed=1)
    a = sc.layer("a", dy=ByValue("k", {0: -5e6, 1: 5e6}, fade_ms=1000))
    a.state([W1] * 9)
    sc.obj(sc.sprite(dot(), 100), a, Pass([(-8388000, 0), (8388000, 0)], speed=1000))
    sc.var("v", -1)
    sc.event(every_ms=500, var="v", to=8388607, rise_ms=200, hold=200, fall_ms=200)
    sc.write(tmp_path / "x.lps")
    r = subprocess.run([str(lpsim_ubsan), str(tmp_path / "x.lps"), "--ms", "3000", "--set", "k=0",
                        "--set-at", "1000:k=1"], capture_output=True, text=True)
    assert r.returncode == 0 and "runtime error" not in r.stderr, r.stderr[-2000:]


# --- particle cost bounded by the sheet (review 2026-12) ----------------------------------------------------------

def _timed(lpsim, path, *args):
    t = time.monotonic()
    r = run(lpsim, path, *args, timeout=60)
    assert r.returncode == 0, r.stderr
    return time.monotonic() - t


def test_huge_particle_costs_the_canvas_not_its_size(tmp_path, lpsim):
    # draw_box looped over every pixel of the box and skipped those off the canvas: seconds per frame
    from scene import Plane
    sc = Scene(4, 3, seed=1)
    a = sc.layer("a")
    sc.particles([W1], [Plane(a, size=8388000)], rate=100, velocity=1, max_alive=64)
    sc.write(tmp_path / "big.lps")
    assert _timed(lpsim, tmp_path / "big.lps", "--ms", 2000, "--every", 200) < 1.5


def test_fast_particles_walk_only_the_sheet(tmp_path, lpsim):
    # the landing walk went over every cell passed in a step, far outside the sheet too (and in int)
    from scene import Plane
    sc = Scene(13, 11, seed=1)
    a = sc.layer("a")
    surf = sc.surface(Rect(0, 10, 13, 1), 255)
    for _ in range(4):
        sc.particles([W1], [Plane(a, surface=surf)], rate=50, velocity=5_000_000, max_alive=64)
    sc.write(tmp_path / "fast.lps")
    assert _timed(lpsim, tmp_path / "fast.lps", "--ms", 20000, "--every", 1000, "--step", 2000) < 2


def test_fast_particles_still_land(tmp_path, lpsim):
    # the walk is cut to the sheet, not skipped: a particle crossing the surface in one step lies on it
    from scene import Plane
    sc = Scene(5, 5, seed=1)
    a = sc.layer("a")
    surf = sc.surface(Rect(0, 4, 5, 1), 5)
    sc.particles([W1], [Plane(a, surface=surf)], rate=20, velocity=100000, max_alive=8, lie_ms=Range(60000, 60000))
    sc.write(tmp_path / "land.lps")
    tr = lpsim.pstats(tmp_path / "land.lps", "--ms", 3000)
    assert tr[-1]["p"][0]["landed"] > 0, tr[-1]["p"][0]


# --- clips and records found in review (2026-12) ------------------------------------------------------------------

def _clip_scene(tmp_path, when=None):
    sc = Scene(13, 11, seed=1)
    a = sc.layer("a")
    a.state([W1] * (13 * 11))
    frame = [(10, 20, 30, 255)] * (13 * 11)
    sc.clip([frame] * 1000, 40, a, when=when, loop=True)
    return sc.write(tmp_path / "clip.lps")


def _patch_clip(data, fn):
    secs = sections(data)
    for s in secs:
        if s[0] == 11:
            fn(s[1])
    return assemble(data, secs)


def test_broken_clip_is_not_inflated_every_step(tmp_path, lpsim):
    data = _clip_scene(tmp_path)

    def corrupt(p):
        p[-1] ^= 0xFF  # the zlib stream's adler32
    (tmp_path / "bad.lps").write_bytes(_patch_clip(data, corrupt))
    # it was inflated again on every step (up to 1 MiB each, ~100 ms on the board's ROM inflater)
    tr = lpsim.trace(tmp_path / "bad.lps", "--ms", 2000, "--step", 40)
    assert all(f["clipmem"] == 0 for f in tr)
    assert tr[-1]["inflates"] <= 2, tr[-1]["inflates"]   # the body, the clip once
    good = lpsim.trace(tmp_path / "clip.lps", "--ms", 2000, "--step", 40)
    assert good[-1]["clipmem"] > 0 and good[-1]["inflates"] == 2


def test_clip_with_unknown_condition_refused(tmp_path, lpsim):
    data = _clip_scene(tmp_path, when="x")

    def other_cond(p):
        p[3 + 1:3 + 3] = struct.pack("<H", 7)  # the record's u16 cond: no condition 7
    (tmp_path / "c.lps").write_bytes(_patch_clip(data, other_cond))
    refused(lpsim, tmp_path / "c.lps", "clip names an unknown condition")


def test_layer_record_of_5_bytes_refused(tmp_path, lpsim):
    sc = Scene(4, 3, seed=1)
    sc.layer("a").state([W1] * 12)
    data = sc.write(tmp_path / "ok.lps")
    secs = sections(data)
    for s in secs:
        if s[0] == 3:
            s[1] = bytearray(rec(1, bytes(s[1][3:3 + 5])))
    (tmp_path / "l5.lps").write_bytes(assemble(data, secs))
    refused(lpsim, tmp_path / "l5.lps", "LAYR")
