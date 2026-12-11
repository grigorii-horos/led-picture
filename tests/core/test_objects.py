"""Task 5: objects (Still / Pass / Hover), sprites, variants, groups, attach / link, blend, line."""
import struct
import zlib

import pytest

from scene import Scene, ByValue, Range, Still, Pass, Hover

FULL = 255 * 256
W1 = [(255, 255, 255, 255)]


def dot(rgba=(255, 255, 255, 255)):
    return [[[rgba]]]              # one phase, one row, one pixel


def write(tmp_path, sc, name="o.lps"):
    p = tmp_path / name
    sc.write(p)
    return p


def pxv(f, w, x, y, c=0):
    return f["px"][(y * w + x) * 3 + c]


def lit(f, w, h, c=None):
    """visible pixels that are not black"""
    out = []
    for y in range(h):
        for x in range(w):
            v = [pxv(f, w, x, y, k) for k in range(3)]
            if (any(v) if c is None else v[c]):
                out.append((x, y))
    return out


# --- Pass ------------------------------------------------------------------------------------------

def test_pass_enters_and_leaves_through_margin(tmp_path, lpsim):
    sc = Scene(8, 1, seed=1)
    sc.obj(sc.sprite(dot(), 100), sc.layer("a"), Pass([(-3, 0), (11, 0)], speed=2, dir="fwd",
                                                       pause=Range(0, 0)))
    tr = lpsim.trace(write(tmp_path, sc), "--ms", 8000, "--every", 20)
    p0 = [pxv(f, 8, 0, 0) for f in tr]
    p7 = [pxv(f, 8, 7, 0) for f in tr]
    # no pop: the edge pixel rises and falls gradually (0.04 px per frame)
    assert max(abs(a - b) for a, b in zip(p0, p0[1:])) <= 0.06 * FULL
    assert max(abs(a - b) for a, b in zip(p7, p7[1:])) <= 0.06 * FULL
    assert max(p0) > 0.9 * FULL and p0[0] == 0
    # one object, dropped only when its last pixel has left the canvas incl. margin: x = -3 + 2t/s, gone at x = 10
    alive = [f["objs"][0] for f in tr]
    last = next(i for i, a in enumerate(alive) if not a and i and alive[i - 1]) - 1
    assert 6400 <= tr[last]["t"] <= 6600
    gone_visible = [f["t"] for f, a in zip(tr, alive) if a and not lit(f, 8, 1)]
    assert gone_visible and max(gone_visible) > 6000          # still alive while only in the margin


def test_pass_pause_within_range(tmp_path, lpsim):
    sc = Scene(8, 1, seed=3)
    sc.obj(sc.sprite(dot(), 100), sc.layer("a"), Pass([(-3, 0), (11, 0)], speed=40, dir="fwd",
                                                       pause=Range(1000, 2000)))
    tr = lpsim.trace(write(tmp_path, sc), "--ms", 30000, "--every", 20)
    alive = [f["objs"][0] for f in tr]
    gaps, start = [], None
    for f, a in zip(tr, alive):
        if not a and start is None:
            start = f["t"]
        if a and start is not None:
            gaps.append(f["t"] - start)
            start = None
    assert len(gaps) >= 6
    assert all(960 <= g <= 2060 for g in gaps) and len({g for g in gaps}) > 1, gaps


def entries(tr, w, h):
    """per crossing: (side, rgb of the first lit visible pixel)"""
    out, prev = [], False
    for f in tr:
        l = lit(f, w, h)
        if l and not prev:
            x, y = l[0] if l[0][0] in (0,) else l[-1]
            out.append((x, [pxv(f, w, x, y, k) for k in range(3)]))
        prev = bool(l)
    return out


@pytest.mark.parametrize("flip", [True, False])
def test_pass_dir_any_and_flip(tmp_path, lpsim, flip):
    sc = Scene(6, 1, seed=11)
    sp = sc.sprite([[[(255, 0, 0, 255), (0, 0, 255, 255)]]], 100)        # red left, blue right
    sc.obj(sp, sc.layer("a"), Pass([(-4, 0), (8, 0)], speed=60, dir="any", pause=Range(0, 0), flip=flip),
           motion="snap")
    tr = lpsim.trace(write(tmp_path, sc), "--ms", 12000, "--every", 10)
    es = entries(tr, 6, 1)
    left = [rgb for x, rgb in es if x == 0]
    right = [rgb for x, rgb in es if x == 5]
    assert len(left) >= 5 and len(right) >= 5                 # both directions occur
    blue = lambda rgb: rgb[2] > rgb[0]
    assert all(blue(c) for c in left)                         # moving right: the right pixel (blue) leads
    assert all(blue(c) for c in right) == flip                # moving left: leads blue when mirrored, red if not


# --- Hover -----------------------------------------------------------------------------------------

def test_hover_visits_listed_points(tmp_path, lpsim):
    sc = Scene(9, 1, seed=2)
    sc.obj(sc.sprite(dot(), 100), sc.layer("a"),
           Hover([(1, 0), (4, 0), (7, 0)], speed=20, dwell=Range(200, 400), leave_chance=0), motion="snap")
    tr = lpsim.trace(write(tmp_path, sc), "--ms", 20000, "--every", 20)
    seen = set()
    for f in tr:
        l = lit(f, 9, 1)
        if len(l) == 1:
            seen.add(l[0][0])
    assert {1, 4, 7} <= seen
    # it dwells: the pixel stays the same for >= 200 ms at a point
    best, cur, n = 0, None, 0
    for f in tr:
        l = tuple(lit(f, 9, 1))
        n = n + 1 if l == cur else 1
        cur = l
        best = max(best, n if l else 0)
    assert best >= 9


def test_hover_leaves_and_returns(tmp_path, lpsim):
    sc = Scene(9, 1, seed=5)
    sc.obj(sc.sprite(dot(), 100), sc.layer("a"),
           Hover([(2, 0), (6, 0)], speed=30, dwell=Range(100, 100), leave_chance=1, away=Range(1000, 1000)),
           motion="snap")
    tr = lpsim.trace(write(tmp_path, sc), "--ms", 12000, "--every", 20)
    gone = [bool(f["objs"][0]) and not lit(f, 9, 1) for f in tr]
    # away stretches (alive, invisible) of about 1 s, and it is always alive
    assert all(f["objs"][0] == 1 for f in tr)
    stretches, n = [], 0
    for g in gone + [False]:
        if g:
            n += 1
        elif n:
            stretches.append(n * 20)
            n = 0
    assert len(stretches) >= 3 and all(900 <= s <= 1500 for s in stretches[:-1]), stretches


def test_hover_with_no_leave_chance_never_leaves(tmp_path, lpsim):
    # Luck started at a random acc: with chance 0 about half the seeds still left once (review 2026-12)
    sc = Scene(9, 1, seed=1)
    sc.obj(sc.sprite(dot(), 100), sc.layer("a"),
           Hover([(2, 0), (6, 0)], speed=30, dwell=Range(100, 100), leave_chance=0), motion="snap")
    p = write(tmp_path, sc)
    for seed in range(1, 25):
        tr = lpsim.trace(p, "--seed", seed, "--ms", 6000, "--every", 50)
        assert all(lit(f, 9, 1) for f in tr[2:]), seed


# --- groups ----------------------------------------------------------------------------------------

def group_scene(tmp_path, mx):
    sc = Scene(8, 1, seed=9)
    g = sc.group("birds", max=mx)
    L = sc.layer("a")
    sp = sc.sprite(dot(), 100)
    for _ in range(2):
        sc.obj(sp, L, Pass([(-3, 0), (11, 0)], speed=2, dir="fwd", pause=Range(0, 300)), group=g, max_alive=3)
    return write(tmp_path, sc)


def test_group_max_respected(tmp_path, lpsim):
    tr = lpsim.trace(group_scene(tmp_path, 2), "--ms", 60000, "--every", 100)
    tot = [sum(f["objs"]) for f in tr]
    assert max(tot) == 2


def test_group_max_by_value(tmp_path, lpsim):
    f = group_scene(tmp_path, ByValue("n", {0: 1, 10: 4}))
    assert max(sum(x["objs"]) for x in lpsim.trace(f, "--ms", 60000, "--every", 100, "--set", "n=0")) == 1
    assert max(sum(x["objs"]) for x in lpsim.trace(f, "--ms", 60000, "--every", 100, "--set", "n=10")) == 4
    ch = lpsim.trace(f, "--ms", 60000, "--every", 100, "--set", "n=10", "--set-at", "20000:n=0")
    assert max(sum(x["objs"]) for x in ch if x["t"] >= 30000) == 1       # old ones leave, no new beyond 1


# --- attach / link -----------------------------------------------------------------------------------

def test_attach_follows_parent_and_goes_with_it(tmp_path, lpsim):
    sc = Scene(9, 3, seed=4)
    par = sc.obj(sc.sprite(dot((255, 0, 0, 255)), 100), sc.layer("p"),
                 Pass([(-3, 0), (12, 0)], speed=10, dir="fwd", pause=Range(0, 0)), motion="snap")
    sc.obj(sc.sprite(dot((0, 0, 255, 255)), 100), sc.layer("c"), Still((0, 0)), motion="snap", attach=(par, 0, 1))
    tr = lpsim.trace(write(tmp_path, sc), "--ms", 3000, "--every", 20)
    n = 0
    for f in tr:
        a = [p for p in lit(f, 9, 3, 0)]
        b = [p for p in lit(f, 9, 3, 2)]
        if a:
            assert b == [(a[0][0], a[0][1] + 1)], (f["t"], a, b)
            n += 1
    assert n > 20
    # the parent leaves: the child is gone together with it
    assert all(not lit(f, 9, 3, 2) for f in tr if not lit(f, 9, 3, 0))
    assert all(f["objs"][0] == f["objs"][1] for f in tr)


def test_attach_child_goes_when_parent_when_false(tmp_path, lpsim):
    sc = Scene(5, 3, seed=4)
    par = sc.obj(sc.sprite(dot((255, 0, 0, 255)), 100), sc.layer("p"), Still((2, 0)), when="on", fade_ms=100,
                 motion="snap")
    sc.obj(sc.sprite(dot((0, 0, 255, 255)), 100), sc.layer("c"), Still((0, 0)), motion="snap", attach=(par, 0, 1))
    tr = lpsim.trace(write(tmp_path, sc), "--ms", 1000, "--every", 20, "--set", "on=true", "--set-at", "400:on=false")
    assert lit(tr[0], 5, 3, 2) == [(2, 1)]
    assert lit(tr[-1], 5, 3, 2) == [] and lit(tr[-1], 5, 3, 0) == []
    mid = [f for f in tr if 400 < f["t"] < 500]
    assert any(0 < pxv(f, 5, 2, 1, 2) < FULL for f in mid)       # fades with the parent


def lightning(tmp_path, mode="light", col=(60, 60, 60, 255)):
    sc = Scene(6, 4, seed=1)
    sky = sc.layer("sky", z=0)
    sky.state([(5, 5, 30, 255)] * 24)
    trees = sc.layer("trees", z=1)
    tp = [(0, 0, 0, 0)] * 24
    for x in range(6):
        tp[2 * 6 + x] = (10, 40, 10, 255)                  # a row of trees at y = 2
    trees.state(tp)
    top = sc.layer("top", z=2)
    bolt = sc.obj(sc.sprite(dot((255, 255, 255, 255)), 100), sky, Still((2, 1)), when="flash", fade_ms=0)
    sc.obj(sc.sprite([[[col] * 6] * 4], 100), top, Still((0, 0)), link=bolt, blend=mode)
    return write(tmp_path, sc, f"l_{mode}.lps")


def test_lightning_light_sprite_linked_to_bolt(tmp_path, lpsim):
    tr = lpsim.trace(lightning(tmp_path), "--ms", 800, "--every", 40, "--set-at", "200:flash=true",
                     "--set-at", "500:flash=false")
    off, on, back = tr[0], tr[7], tr[-1]
    assert pxv(on, 6, 3, 2, 1) == pxv(off, 6, 3, 2, 1) + 60 * 256           # tree pixel brightened (add)
    assert pxv(on, 6, 3, 2, 0) == 10 * 256 + 60 * 256
    assert pxv(on, 6, 2, 1, 0) == 65535                                      # the bolt on the sky + light, clamped
    assert back["px"] == off["px"]                                             # gone with the bolt


def test_shade_darkens(tmp_path, lpsim):
    sc = Scene(2, 1, seed=1)
    base = sc.layer("b", z=0)
    base.state([(200, 100, 50, 255)] * 2)
    top = sc.layer("t", z=1)
    sc.obj(sc.sprite(dot((128, 64, 255, 255)), 100), top, Still((0, 0)), blend="shade")
    sc.obj(sc.sprite(dot((0, 0, 0, 128)), 100), top, Still((1, 0)), blend="shade")
    f = lpsim.trace(write(tmp_path, sc))[0]
    for c, d in enumerate((200, 100, 50)):
        want = d * 256 * (128, 64, 255)[c] / 255
        assert abs(pxv(f, 2, 0, 0, c) - want) <= 2
        assert abs(pxv(f, 2, 1, 0, c) - d * 256 * (1 - 128 / 255)) <= 2


# --- line ------------------------------------------------------------------------------------------

def bres(x0, y0, x1, y1):
    pts = []
    dx, dy = abs(x1 - x0), -abs(y1 - y0)
    sx, sy = (1 if x0 < x1 else -1), (1 if y0 < y1 else -1)
    err = dx + dy
    while True:
        pts.append((x0, y0))
        if x0 == x1 and y0 == y1:
            return pts
        e2 = 2 * err
        if e2 >= dy:
            err += dy
            x0 += sx
        if e2 <= dx:
            err += dx
            y0 += sy


def test_line_follows_both_objects(tmp_path, lpsim):
    sc = Scene(11, 7, seed=6)
    L = sc.layer("a")
    a = sc.obj(sc.sprite(dot((255, 0, 0, 255)), 100), L, Pass([(-3, 1), (14, 1)], speed=3, dir="fwd",
                                                               pause=Range(0, 0)), motion="snap")
    b = sc.obj(sc.sprite(dot((0, 0, 255, 255)), 100), L, Pass([(14, 5), (-3, 5)], speed=3, dir="fwd",
                                                               pause=Range(0, 0)), motion="snap")
    sc.line(a, b, (0, 255, 0, 255), layer=L)
    tr = lpsim.trace(write(tmp_path, sc), "--ms", 5000, "--every", 100)
    n = 0
    for f in tr:
        ra, rb = lit(f, 11, 7, 0), [p for p in lit(f, 11, 7, 2)]
        if len(ra) == 1 and len(rb) == 1:
            want = set(bres(*ra[0], *rb[0])) - {ra[0], rb[0]}
            got = set(lit(f, 11, 7, 1))
            assert got == {p for p in want}, (f["t"], ra, rb)
            n += 1
    assert n >= 10


def test_line_fixed_point_to_object(tmp_path, lpsim):
    sc = Scene(8, 5, seed=1)
    L = sc.layer("a")
    o = sc.obj(sc.sprite(dot((255, 0, 0, 255)), 100), L, Still((6, 3)), motion="snap")
    sc.line((0, 0), (o, 0, 0), (0, 255, 0, 255), layer=L)
    f = lpsim.trace(write(tmp_path, sc))[0]
    assert set(lit(f, 8, 5, 1)) == set(bres(0, 0, 6, 3)) - {(6, 3)}
    assert lit(f, 8, 5, 0) == [(6, 3)]


# --- variants, motion, phases, when ------------------------------------------------------------------

def test_variants_all_used(tmp_path, lpsim):
    sc = Scene(9, 1, seed=8)
    cols = [(255, 0, 0, 255), (0, 255, 0, 255), (0, 0, 255, 255), (255, 255, 0, 255)]
    sc.obj(sc.sprite(dot(), 100), sc.layer("a"), Pass([(-3, 0), (11, 0)], speed=200, dir="fwd", pause=Range(0, 0)),
           motion="snap", variants=cols)
    tr = lpsim.trace(write(tmp_path, sc), "--ms", 6000, "--every", 10)
    spawns = sum(1 for a, b in zip(tr, tr[1:]) if b["objs"][0] and not a["objs"][0])
    assert spawns >= 50
    seen = {tuple(1 if pxv(f, 9, x, 0, c) else 0 for c in range(3)) for f in tr for x in range(9)} - {(0, 0, 0)}
    assert seen == {(1, 0, 0), (0, 1, 0), (0, 0, 1), (1, 1, 0)}


def test_sprite_variants(tmp_path, lpsim):
    sc = Scene(9, 1, seed=8)
    a, b = sc.sprite(dot((255, 0, 0, 255)), 100), sc.sprite(dot((0, 0, 255, 255)), 100)
    sc.obj(a, sc.layer("a"), Pass([(-3, 0), (11, 0)], speed=200, dir="fwd", pause=Range(0, 0)),
           motion="snap", variants=[a, b])
    tr = lpsim.trace(write(tmp_path, sc), "--ms", 3000, "--every", 10)
    seen = {tuple(1 if pxv(f, 9, x, 0, c) else 0 for c in range(3)) for f in tr for x in range(9)} - {(0, 0, 0)}
    assert seen == {(1, 0, 0), (0, 0, 1)}


def test_smooth_bilinear_and_snap(tmp_path, lpsim):
    for motion in ("smooth", "snap"):
        sc = Scene(6, 4, seed=1)
        sc.obj(sc.sprite(dot(), 100), sc.layer("a"), Still((2.5, 1.25)), motion=motion)
        f = lpsim.trace(write(tmp_path, sc, f"{motion}.lps"))[0]
        got = {(x, y): pxv(f, 6, x, y) for y in range(4) for x in range(6) if pxv(f, 6, x, y)}
        if motion == "smooth":
            want = {(2, 1): .375, (3, 1): .375, (2, 2): .125, (3, 2): .125}      # (1-|dx|)(1-|dy|)
            assert set(got) == set(want)
            assert all(abs(got[k] - v * FULL) <= 2 for k, v in want.items())
        else:
            assert got == {(3, 1): FULL}


def test_smooth_multi_pixel_sprite_stays_solid(tmp_path, lpsim):
    sc = Scene(6, 3, seed=1)
    sc.obj(sc.sprite([[[(255, 255, 255, 255)] * 3] * 2], 100), sc.layer("a"), Still((1.5, 0.5)))
    f = lpsim.trace(write(tmp_path, sc))[0]
    assert abs(pxv(f, 6, 2, 1) - FULL) <= 2 and abs(pxv(f, 6, 3, 1) - FULL) <= 2     # interior = full


def test_phases_switch(tmp_path, lpsim):
    sc = Scene(2, 1, seed=1)
    sc.obj(sc.sprite([[[(255, 0, 0, 255)]], [[(0, 0, 255, 255)]]], 200), sc.layer("a"), Still((0, 0)))
    tr = lpsim.trace(write(tmp_path, sc), "--ms", 800, "--every", 200)
    assert [(bool(f["px"][0]), bool(f["px"][2])) for f in tr] == [(True, False), (False, True)] * 2 + [(True, False)]


def test_object_when_fades(tmp_path, lpsim):
    sc = Scene(2, 1, seed=1)
    sc.obj(sc.sprite(dot(), 100), sc.layer("a"), Still((0, 0)), when="on", fade_ms=1000)
    tr = lpsim.trace(write(tmp_path, sc), "--ms", 2000, "--every", 250, "--set-at", "500:on=true")
    v = [f["px"][0] for f in tr]
    assert v[0] == 0 and v[2] == 0 and abs(v[4] - 0.5 * FULL) <= 0.05 * FULL and v[-1] == FULL


# --- warnings, cache, determinism, writer ---------------------------------------------------------------

def patched(tmp_path, sc, fn, name="p.lps"):
    data = write(tmp_path, sc, name).read_bytes()
    raw = struct.unpack("<I", data[12:16])[0]
    body = bytearray(zlib.decompress(data[20:]))
    i = 0
    while i < len(body):
        tag, n = body[i], int.from_bytes(body[i + 1:i + 4], "little")
        if tag == 7:
            fn(body, i, n)
        i += 4 + n
    out = data[:12] + struct.pack("<I", len(body)) + data[16:20] + zlib.compress(bytes(body))
    p = tmp_path / name
    p.write_bytes(out)
    return p


def test_unknown_behaviour_and_record_kind_warn(tmp_path, lpsim):
    sc = Scene(4, 1, seed=1)
    sc.obj(sc.sprite(dot(), 100), sc.layer("a"), Still((1, 0)))
    sc.obj(sc.sprite(dot((0, 0, 255, 255)), 100), sc.layer("b"), Still((2, 0)))
    clean = lpsim.trace(write(tmp_path, sc))[0]
    assert clean["warnings"] == 0 and lit(clean, 4, 1) == [(1, 0), (2, 0)]

    def bad_behaviour(body, at, n):
        # the first OBJ record: its behaviour kind is the byte before the last 8 (Still: i32 x, i32 y)
        j = at + 4
        while body[j] != 3:
            j += 3 + int.from_bytes(body[j + 1:j + 3], "little")
        end = j + 3 + int.from_bytes(body[j + 1:j + 3], "little")
        body[end - 9] = 99
    p = patched(tmp_path, sc, bad_behaviour)
    f = lpsim.trace(p)[0]
    assert f["warnings"] == 1 and lit(f, 4, 1) == [(2, 0)]         # skipped, the other object still runs

    def extra_record(body, at, n):
        extra = bytes([99]) + struct.pack("<H", 3) + b"abc"
        body[at + 1:at + 4] = (n + len(extra)).to_bytes(3, "little")
        body[at + 4 + n:at + 4 + n] = extra
    p = patched(tmp_path, sc, extra_record, "q.lps")
    f = lpsim.trace(p)[0]
    assert f["warnings"] == 1 and lit(f, 4, 1) == [(1, 0), (2, 0)]


def test_objects_make_layer_dynamic_and_cache_equivalent(tmp_path, lpsim):
    sc = Scene(8, 1, seed=3)
    sc.layer("bg").state([(10, 20, 30, 255)] * 8)
    sc.obj(sc.sprite(dot(), 100), sc.layer("a"), Pass([(-3, 0), (11, 0)], speed=4, dir="any", pause=Range(500, 900)))
    f = write(tmp_path, sc)
    on = lpsim.trace(f, "--ms", 6000, "--every", 40)
    off = lpsim.trace(f, "--ms", 6000, "--every", 40, "--no-cache")
    assert [t["px"] for t in on] == [t["px"] for t in off]
    assert len({tuple(t["px"]) for t in on}) > 20                  # moves every frame
    assert on[-1]["rebuilds"] <= 2                                  # the static run beneath is not recomposed


def test_same_seed_same_frames_objects(tmp_path, lpsim):
    sc = Scene(8, 1, seed=3)
    sc.obj(sc.sprite(dot(), 100), sc.layer("a"), Pass([(-3, 0), (11, 0)], speed=4, dir="any", pause=Range(500, 900)))
    f = write(tmp_path, sc)
    a = lpsim.trace(f, "--ms", 5000, "--seed", 5)
    assert a == lpsim.trace(f, "--ms", 5000, "--seed", 5)
    assert a != lpsim.trace(f, "--ms", 5000, "--seed", 6)


def test_writer_errors():
    sc = Scene(8, 3, seed=1)
    L, sp = sc.layer("a"), sc.sprite(dot(), 100)
    with pytest.raises(ValueError, match="outside the visible"):
        sc.obj(sp, L, Pass([(2, 1), (11, 1)], speed=3))
    with pytest.raises(ValueError, match="at least 2"):
        sc.obj(sp, L, Pass([(-3, 1)], speed=3))
    with pytest.raises(ValueError, match="speed"):
        sc.obj(sp, L, Pass([(-3, 1), (11, 1)], speed=0))
    o = sc.obj(sp, L, Still((1, 1)))
    with pytest.raises(ValueError, match="attach or link"):
        sc.obj(sp, L, Still((1, 1)), attach=(o, 0, 0), link=o)
    with pytest.raises(ValueError, match="group"):
        sc.obj(sp, L, Still((1, 1)), link=o, group=sc.group("g", max=1))
    with pytest.raises(ValueError, match="blend"):
        sc.obj(sp, L, Still((1, 1)), blend="screen")
    with pytest.raises(ValueError, match="motion"):
        sc.obj(sp, L, Still((1, 1)), motion="warp")
    with pytest.raises(ValueError):
        sc.sprite([[[(1, 2, 3, 4)], [(1, 2, 3, 4), (1, 2, 3, 4)]]], 100)     # ragged


def test_trail_leaves_fading_copy(tmp_path, lpsim):
    sc = Scene(9, 1, seed=1)
    sc.obj(sc.sprite(dot(), 100), sc.layer("a"), Pass([(-3, 0), (12, 0)], speed=2, dir="fwd", pause=Range(0, 0)),
           motion="trail")
    tr = lpsim.trace(write(tmp_path, sc), "--ms", 4000, "--every", 20)
    k = next(i for i in range(1, len(tr)) if lit(tr[i], 9, 1) and lit(tr[i - 1], 9, 1)
             and lit(tr[i], 9, 1) != lit(tr[i - 1], 9, 1) and len(lit(tr[i], 9, 1)) == 2)
    old = lit(tr[k - 1], 9, 1)[0]
    assert abs(pxv(tr[k], 9, old[0], 0) - FULL / 3) <= 0.02 * FULL         # 1/3 colour where it stood
    assert pxv(tr[k + 5], 9, old[0], 0) < pxv(tr[k], 9, old[0], 0)         # fading
    assert pxv(tr[k + 11], 9, old[0], 0) == 0                              # gone within 200 ms


# --- review fixes, round 1 --------------------------------------------------------------------------------

def test_blocked_pass_spawns_promptly_after_25_days(tmp_path, lpsim):
    sc = Scene(8, 1, seed=1)
    sc.obj(sc.sprite(dot(), 100), sc.layer("a"), Pass([(-3, 0), (11, 0)], speed=5, dir="fwd", pause=Range(0, 0)),
           when="season=winter")
    # 29 steps of 1e8 ms (33 days) with the condition false, then it becomes true
    tr = lpsim.trace(write(tmp_path, sc), "--ms", 3000000000, "--every", 100000000, "--set-at", "2900000000:season=winter")
    assert not any(f["objs"][0] for f in tr[:29])
    assert tr[30]["objs"][0] == 1                     # spawned at once, not after another 24.8 days


def test_unknown_behaviour_on_link_child_does_not_crash(tmp_path, lpsim):
    sc = Scene(4, 1, seed=1)
    a = sc.obj(sc.sprite(dot(), 100), sc.layer("a"), Still((1, 0)))
    sc.obj(sc.sprite(dot((0, 0, 255, 255)), 100), sc.layer("b"), Still((2, 0)), link=a)

    def bad(body, at, n):
        j, last = at + 4, None
        while j < at + 4 + n:
            if body[j] == 3:
                last = j
            j += 3 + int.from_bytes(body[j + 1:j + 3], "little")
        end = last + 3 + int.from_bytes(body[last + 1:last + 3], "little")
        body[end - 9] = 99
    f = lpsim.trace(patched(tmp_path, sc, bad))[0]
    assert f["warnings"] == 1 and lit(f, 4, 1) == [(1, 0)]


def mirrored_attach(tmp_path, lpsim, path):
    sc = Scene(12, 1, seed=1)
    par = sc.obj(sc.sprite([[[(255, 0, 0, 255)] * 3]], 100), sc.layer("p"), Pass(path, speed=5, dir="fwd", pause=Range(0, 0)),
                 motion="snap")
    sc.obj(sc.sprite([[[(0, 255, 0, 255), (0, 0, 255, 255)]]], 100), sc.layer("c"), Still((0, 0)), motion="snap",
           attach=(par, 1, 0))
    tr = lpsim.trace(write(tmp_path, sc), "--ms", 3500, "--every", 20)
    n = 0
    for f in tr:
        allp = lit(f, 12, 1)
        g, b = lit(f, 12, 1, 1), lit(f, 12, 1, 2)
        if len(allp) == 3 and len(g) == 1 and len(b) == 1:
            n += 1
            yield allp[0][0], g[0][0], b[0][0]
    assert n > 10


def test_attach_mirrors_with_parent(tmp_path, lpsim):
    right = list(mirrored_attach(tmp_path, lpsim, [(-4, 0), (15, 0)]))       # parent moves right: not mirrored
    assert all((g, b) == (l + 1, l + 2) for l, g, b in right)
    left = list(mirrored_attach(tmp_path, lpsim, [(15, 0), (-4, 0)]))        # moves left: offset and sprite mirrored
    assert all((b, g) == (l, l + 1) for l, g, b in left)


def test_pass_with_zero_speed_does_not_spawn_nor_pin(tmp_path, lpsim):
    sc = Scene(8, 1, seed=1)
    sc.obj(sc.sprite(dot(), 100), sc.layer("a"),
           Pass([(-3, 0), (11, 0)], speed=ByValue("wind", {0: 0, 10: 20}), dir="fwd", pause=Range(0, 0)))
    tr = lpsim.trace(write(tmp_path, sc), "--ms", 10000, "--every", 100, "--set", "wind=0")
    assert not any(f["objs"][0] for f in tr)                       # speed 0: no spawn
    # at the 1/16 px/s floor the 7 or so pixels left to the margin's edge take about 2 minutes
    tr = lpsim.trace(write(tmp_path, sc), "--ms", 150000, "--every", 100, "--set", "wind=10", "--set-at", "300:wind=0")
    assert tr[3]["objs"][0] == 1                                    # in flight when the wind drops
    assert tr[1000]["objs"][0] == 1                                 # crawling on at 1/16 px/s after 100 s
    assert tr[-1]["objs"][0] == 0                                   # it still leaves, slowly


def test_hover_leave_chance_range(tmp_path, lpsim):
    sc = Scene(9, 1, seed=5)
    sc.obj(sc.sprite(dot(), 100), sc.layer("a"),
           Hover([(2, 0), (6, 0)], speed=30, dwell=Range(100, 100), leave_chance=Range(1, 1), away=Range(500, 500)))
    tr = lpsim.trace(write(tmp_path, sc), "--ms", 6000, "--every", 20)
    assert any(f["objs"][0] and not lit(f, 9, 1) for f in tr)


# --- Pass speed sampled at spawn (Task 11b) -------------------------------------------------------------

def gust_pass(tmp_path, speed_at):
    from scene import ByVar
    sc = Scene(28, 1, seed=2)
    sc.var("gust", 0)
    sc.event(every_ms=4000, var="gust", to=10, rise_ms=0, hold=1000, fall_ms=0)
    sc.obj(sc.sprite(dot(), 100), sc.layer("a"),
           Pass([(-3, 0), (31, 0)], speed=ByVar("gust"), dir="fwd", pause=Range(0, 0), speed_at=speed_at),
           when="gust>0", fade_ms=0)
    return write(tmp_path, sc, f"g_{speed_at}.lps")


def alive_after(lpsim, p):
    tr = lpsim.trace(p, "--ms", 12000, "--every", 100)
    spawn = next(f["t"] for f in tr if f["objs"][0])
    return spawn, {f["t"] - spawn: f["objs"][0] for f in tr if f["t"] >= spawn}


def test_pass_speed_at_spawn_keeps_its_speed(tmp_path, lpsim):
    spawn, a = alive_after(lpsim, gust_pass(tmp_path, "spawn"))
    assert 4000 <= spawn <= 4100
    assert a[3000] == 1 and a[3700] == 0                    # 34 px at 10 px/s: gone after ~3.4 s, the gust ended at 1 s
    spawn, b = alive_after(lpsim, gust_pass(tmp_path, "live"))
    assert b[3700] == 1 and b[6000] == 1                    # live: 1 px/s once the gust is over, still crawling


def test_pass_speed_at_writer_check():
    sc = Scene(8, 1)
    with pytest.raises(ValueError, match="speed_at"):
        sc.obj(sc.sprite(dot(), 100), sc.layer("a"), Pass([(-3, 0), (11, 0)], speed=2, speed_at="later"))
