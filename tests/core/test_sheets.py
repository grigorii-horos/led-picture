"""Layer sheets: a layer of any size placed anywhere, shifted on both axes (dx, dy), and everything of the layer
(modifiers, objects, lines, particles, surfaces, clips) in sheet coordinates, moving with it. docs/format.md, LAYR."""
import struct
import zlib

import pytest

from scene import Scene, ByValue, ByVar, Range, Rect, Mask, Plane, Still, Pass, Hover, Opaque

FULL = 255 * 256
CLEAR = (0, 0, 0, 0)


def write(tmp_path, sc, name="s.lps"):
    p = tmp_path / name
    sc.write(p)
    return p


def sections(data):
    body = zlib.decompress(data[20:])
    out, i = {}, 0
    while i < len(body):
        tag, n = body[i], int.from_bytes(body[i + 1:i + 4], "little")
        out.setdefault(tag, []).append(body[i + 4:i + 4 + n])
        i += 4 + n
    return out


def records(sec):
    out, i = [], 0
    while i < len(sec):
        kind, n = sec[i], struct.unpack_from("<H", sec, i + 1)[0]
        out.append((kind, sec[i + 3:i + 3 + n]))
        i += 3 + n
    return out


def red(frame, w):
    """the red channel of the frame as rows"""
    px = frame["px"]
    return [[px[(y * w + x) * 3] for x in range(w)] for y in range(len(px) // (3 * w))]


# --- the layer record -------------------------------------------------------------------------------------

def test_writer_emits_no_sheet_fields_for_default_layers(tmp_path):
    sc = Scene(4, 3)
    sc.layer("a").state([(1, 2, 3, 255)] * 12)
    sc.layer("b", dy=ByValue("v", {0: 0, 1: 2}), dx=0).state([(1, 2, 3, 255)] * 12)
    layr = records(sections(sc.write(tmp_path / "a.lps"))[3][0])
    assert len(layr[0][1]) == 6 + 5                         # i16 z, u16 cond, u16 fade_ms, param dy (constant)
    assert layr[1][1][6] == 1 and len(layr[1][1]) == 6 + 4 + 2 * 8   # a ByValue dy and nothing after it


def test_writer_round_trips_the_sheet_fields(tmp_path, lpsim):
    sc = Scene(4, 3, margin=2)
    lay = sc.layer("wide", dx=1.5, size=(30, 5), at=(-4, 3))
    lay.state([(9, 9, 9, 255)] * (30 * 5))
    data = sc.write(tmp_path / "a.lps")
    rec = records(sections(data)[3][0])[0][1]
    assert rec[6:11] == b"\x00" + struct.pack("<i", 0)            # dy
    assert rec[11:16] == b"\x00" + struct.pack("<i", 384)         # dx 1.5
    assert struct.unpack("<HHhh", rec[16:]) == (30, 5, -2, 5)     # sheet 30 x 5 at canvas (-4 + 2, 3 + 2)
    maps = records(sections(data)[4][0])[0][1]
    assert len(maps) == 5 + 4 * 30 * 5                            # a map state is the sheet
    lpsim(tmp_path / "a.lps", "--ms", 0)                          # the core loads it


def test_sheet_state_takes_sheet_pixels_only(tmp_path):
    sc = Scene(4, 3)
    lay = sc.layer("wide", size=(5, 2))
    with pytest.raises(ValueError, match="pixels"):
        lay.state([(0, 0, 0, 255)] * 12)                          # the visible 4 x 3 is not the 5 x 2 sheet
    with pytest.raises(ValueError, match="sheet"):
        sc.layer("big", size=(200, 100))                           # over 16382 pixels
    with pytest.raises(ValueError, match="sheet"):
        sc.layer("none", size=(0, 3))


def test_core_refuses_a_bad_sheet(tmp_path, lpsim):
    sc = Scene(2, 2, margin=0)
    sc.layer("a", size=(3, 2)).state([(1, 1, 1, 255)] * 6)
    data = bytearray(sc.write(tmp_path / "a.lps"))
    body = bytearray(zlib.decompress(bytes(data[20:])))
    i = body.index(struct.pack("<HHhh", 3, 2, 0, 0))
    body[i:i + 4] = struct.pack("<HH", 0, 2)                      # a 0 x 2 sheet
    bad = bytes(data[:12]) + struct.pack("<I", len(body)) + bytes(data[16:20]) + zlib.compress(bytes(body))
    (tmp_path / "b.lps").write_bytes(bad)
    r = lpsim(tmp_path / "b.lps", check=False)
    assert r.returncode == 2 and "sheet" in r.stderr


# --- dx and the sheet move the picture ------------------------------------------------------------------

def dot_scene(dx=0, dy=0):
    sc = Scene(5, 4, margin=0, seed=1)
    sc.layer("bg").state([(0, 0, 0, 255)] * 20)
    sc.layer("dot", dx=dx, dy=dy).state([(200, 0, 0, 255) if (x, y) == (1, 1) else CLEAR
                                          for y in range(4) for x in range(5)])
    return sc


def test_dx_moves_a_layer_sideways(tmp_path, lpsim):
    g = red(lpsim.trace(write(tmp_path, dot_scene(dx=2)))[0], 5)
    assert g[1] == [0, 0, 0, 200 * 256, 0] and sum(map(sum, g)) == 200 * 256
    g = red(lpsim.trace(write(tmp_path, dot_scene(dx=-1)))[0], 5)
    assert g[1][0] == 200 * 256 and sum(map(sum, g)) == 200 * 256


def test_fractional_offset_resamples_on_both_axes(tmp_path, lpsim):
    for cache in ([], ["--no-cache"]):
        g = red(lpsim.trace(write(tmp_path, dot_scene(dx=0.5, dy=0.5)), *cache)[0], 5)
        quarter = 200 * 256 // 4
        for x, y in ((1, 1), (2, 1), (1, 2), (2, 2)):
            assert abs(g[y][x] - quarter) <= 64, (x, y, g)
        assert sum(g[y][x] for y in range(4) for x in range(5) if not (1 <= x <= 2 and 1 <= y <= 2)) == 0
    g = red(lpsim.trace(write(tmp_path, dot_scene(dx=0.25)))[0], 5)
    assert abs(g[1][1] - 150 * 256) <= 64 and abs(g[1][2] - 50 * 256) <= 64


def strip_scene():
    """a 4 x 1 picture, a 12 x 1 sheet at the left edge: only sheet column 8 is lit; dx follows the value `pos`"""
    sc = Scene(4, 1, margin=0, seed=1)
    sc.layer("bg").state([(0, 0, 0, 255)] * 4)
    sc.layer("strip", size=(12, 1), at=(0, 0), dx=ByValue("pos", {0: 0, 100: -100})).state(
        [(0, 250, 0, 255) if x == 8 else CLEAR for x in range(12)])
    return sc


def test_a_wide_sheet_scrolls_in_from_beyond_the_edge(tmp_path, lpsim):
    p = write(tmp_path, strip_scene())
    green = lambda f: [f["px"][x * 3 + 1] for x in range(4)]
    assert green(lpsim.trace(p, "--set", "pos=0")[0]) == [0, 0, 0, 0]          # column 8 is beyond the edge
    assert green(lpsim.trace(p, "--set", "pos=5")[0]) == [0, 0, 0, 250 * 256]
    assert green(lpsim.trace(p, "--set", "pos=8")[0]) == [250 * 256, 0, 0, 0]
    assert green(lpsim.trace(p, "--set", "pos=9")[0]) == [0, 0, 0, 0]          # gone past the left edge
    half = green(lpsim.trace(p, "--set", "pos=6.5")[0])
    assert abs(half[1] - 125 * 256) <= 64 and abs(half[2] - 125 * 256) <= 64


def test_a_moving_sheet_is_cached_and_rebuilt_while_it_moves(tmp_path, lpsim):
    p = write(tmp_path, strip_scene())
    args = ["--ms", 1000, "--every", 100, "--set", "pos=5", "--set-at", "500:pos=6"]
    tr = lpsim.trace(p, *args)
    assert [f["px"] for f in tr] == [f["px"] for f in lpsim.trace(p, *args, "--no-cache")]
    rb = [f["rebuilds"] for f in tr]
    assert rb[0] == rb[4] and rb[5] > rb[4] and rb[5] == rb[-1]


def test_a_sheet_placed_with_at(tmp_path, lpsim):
    sc = Scene(6, 4, margin=1, seed=1)
    sc.layer("bg").state([(0, 0, 0, 255)] * 24)
    sc.layer("tile", size=(2, 2), at=(3, 1)).state([(0, 0, 220, 255)] * 4)
    f = lpsim.trace(write(tmp_path, sc))[0]
    blue = [[f["px"][(y * 6 + x) * 3 + 2] for x in range(6)] for y in range(4)]
    assert [(x, y) for y in range(4) for x in range(6) if blue[y][x]] == [(3, 1), (4, 1), (3, 2), (4, 2)]


# --- modifiers move with the layer ------------------------------------------------------------------------

def blue_dot(dx=0, dy=0, w=6, h=1, at=(1, 0), size=None):
    """a transparent layer whose flicker (colour mode, one colour) paints one sheet pixel blue"""
    sc = Scene(w, h, margin=0, seed=2)
    sc.layer("bg").state([(0, 0, 0, 255)] * (w * h))
    lay = sc.layer("l", dx=dx, dy=dy, size=size)
    lay.state([CLEAR] * (lay.sw * lay.sh))
    lay.flicker(at, colours=[(0, 0, 250, 255)], period_ms=500)
    return sc


def blue(frame, w):
    px = frame["px"]
    return [[px[(y * w + x) * 3 + 2] for x in range(w)] for y in range(len(px) // (3 * w))]


def test_modifiers_move_with_a_shifted_layer(tmp_path, lpsim):
    for cache in ([], ["--no-cache"]):
        assert blue(lpsim.trace(write(tmp_path, blue_dot()), *cache)[0], 6) == [[0, 250 * 256, 0, 0, 0, 0]]
        assert blue(lpsim.trace(write(tmp_path, blue_dot(dx=2)), *cache)[0], 6) == [[0, 0, 0, 250 * 256, 0, 0]]
        g = blue(lpsim.trace(write(tmp_path, blue_dot(dx=2.5)), *cache)[0], 6)[0]
        assert abs(g[3] - 125 * 256) <= 64 and abs(g[4] - 125 * 256) <= 64 and g[:3] == [0, 0, 0]
        # vertically too (the sea-sunset foam): the flicker rides on the layer
        col = [r[0] for r in blue(lpsim.trace(write(tmp_path, blue_dot(dy=2, w=1, h=4, at=(0, 0))), *cache)[0], 1)]
        assert col == [0, 0, 250 * 256, 0]


def test_modifier_targets_are_in_sheet_coordinates(tmp_path, lpsim):
    # a 10 x 1 sheet at visible (-3, 0): sheet column 5 is visible x 2 at rest, x 0 with dx = -2
    sc2 = Scene(6, 1, margin=0, seed=2)
    sc2.layer("bg").state([(0, 0, 0, 255)] * 6)
    lay = sc2.layer("l", dx=-2, size=(10, 1), at=(-3, 0))
    lay.state([CLEAR] * 10)
    lay.flicker((2, 0), colours=[(0, 0, 250, 255)], period_ms=500)       # visible x 2 of the sheet at rest
    assert blue(lpsim.trace(write(tmp_path, sc2))[0], 6) == [[250 * 256, 0, 0, 0, 0, 0]]
    lay.flicker(Mask([i == 9 for i in range(10)]), strength=0.5)        # a Mask is sheet-sized
    with pytest.raises(ValueError, match="sheet"):
        lay.flicker((7, 0), colours=[(1, 1, 1, 255)])                   # sheet column 10: outside it
    with pytest.raises(ValueError, match="flags"):
        lay.flicker(Mask([True] * 6), strength=0.5)                     # the visible picture is not the sheet
    with pytest.raises(ValueError, match="sheet"):
        lay.wave(Rect(5, 0, 3, 1), "right", 2, 2, strength=1)


def test_glow_moves_with_its_layer(tmp_path, lpsim):
    def frame(dx):
        sc = Scene(7, 1, margin=0, seed=2)
        sc.layer("bg").state([(0, 0, 0, 255)] * 7)
        lay = sc.layer("l", dx=dx)
        lay.state([(200, 0, 0, 255) if x == 1 else CLEAR for x in range(7)])
        lay.glow((1, 0), radius=1, strength=0.5)
        return red(lpsim.trace(write(tmp_path, sc))[0], 7)[0]
    assert frame(0)[:3] == [100 * 256, 200 * 256, 100 * 256]
    g = frame(3)
    assert g[4] == 200 * 256 and g[3] == g[5] == 100 * 256 and g[:3] == [0, 0, 0]


# --- sway along y -----------------------------------------------------------------------------------------

def sway_scene(axis):
    sc = Scene(5, 5, margin=0, seed=4)
    sc.layer("bg").state([(0, 0, 0, 255)] * 25)
    lay = sc.layer("l")
    lay.state([(200, 0, 0, 255) if (x, y) == (2, 2) else CLEAR for y in range(5) for x in range(5)])
    lay.sway([(2, 2)], 1, 1000, axis=axis)
    return sc


def test_sway_along_y_swings_vertically(tmp_path, lpsim):
    for cache in ([], ["--no-cache"]):
        tr = lpsim.trace(write(tmp_path, sway_scene("y")), "--ms", 2000, "--every", 50, *cache)
        ys = []
        for f in tr:
            g = red(f, 5)
            assert all(g[y][x] == 0 for y in range(5) for x in range(5) if x != 2)     # it stays in its column
            tot = sum(g[y][2] for y in range(5))
            assert abs(tot - 200 * 256) <= 3 * 256                                      # intensity is kept
            ys.append(sum(y * g[y][2] for y in range(5)) / tot - 2)
        assert max(ys) > 0.8 and min(ys) < -0.8 and max(abs(v) for v in ys) <= 1.01


def test_sway_axis_in_the_file(tmp_path, lpsim):
    mods = lambda sc: records(sections(sc.write(tmp_path / "a.lps"))[6][0])[0][1]
    x, y = mods(sway_scene("x")), mods(sway_scene("y"))
    assert y == x + b"\x01"                       # axis 'y' adds the trailing byte; 'x' writes the old record
    with pytest.raises(ValueError, match="axis"):
        sway_scene("z")
    data = bytearray(sway_scene("y").write(tmp_path / "a.lps"))
    body = bytearray(zlib.decompress(bytes(data[20:])))
    i = body.index(y)
    body[i + len(y) - 1] = 2                      # axis 2 does not exist
    bad = bytes(data[:12]) + struct.pack("<I", len(body)) + bytes(data[16:20]) + zlib.compress(bytes(body))
    (tmp_path / "b.lps").write_bytes(bad)
    r = lpsim(tmp_path / "b.lps", check=False)
    assert r.returncode == 2 and "axis" in r.stderr


# --- objects and lines move with the layer, live on the sheet ---------------------------------------------

DOT = [[[(0, 240, 0, 255)]]]


def obj_scene(w=6, h=1, **lay):
    sc = Scene(w, h, margin=0, seed=5)
    sc.layer("bg").state([(0, 0, 0, 255)] * (w * h))
    return sc, sc.layer("l", **lay)


def green(frame, w):
    px = frame["px"]
    return [[px[(y * w + x) * 3 + 1] for x in range(w)] for y in range(len(px) // (3 * w))]


def lit_at(frame, w):
    g = green(frame, w)
    return [(x, y) for y in range(len(g)) for x in range(w) if g[y][x]]


def test_objects_move_with_a_shifted_layer(tmp_path, lpsim):
    sc, lay = obj_scene(dx=2)
    sc.obj(sc.sprite(DOT, 100), lay, Still((1, 0)), motion="snap")
    assert lit_at(lpsim.trace(write(tmp_path, sc))[0], 6) == [(3, 0)]
    sc, lay = obj_scene(w=1, h=5, dy=ByValue("v", {0: 0, 10: 10}))
    sc.obj(sc.sprite(DOT, 100), lay, Still((0, 1)))
    p = write(tmp_path, sc)
    assert lit_at(lpsim.trace(p, "--set", "v=0")[0], 1) == [(0, 1)]
    assert lit_at(lpsim.trace(p, "--set", "v=2")[0], 1) == [(0, 3)]
    half = green(lpsim.trace(p, "--set", "v=1.5")[0], 1)
    assert abs(half[2][0] - 120 * 256) <= 64 and abs(half[3][0] - 120 * 256) <= 64


def test_a_pass_on_a_sheet_lives_until_it_leaves_the_sheet(tmp_path, lpsim):
    sc, lay = obj_scene(w=4, size=(20, 1), at=(0, 0))
    lay.state([CLEAR] * 20)
    sc.obj(sc.sprite(DOT, 100), lay, Pass([(-2, 0), (21, 0)], speed=10, dir="fwd", pause=Range(0, 0)), motion="snap")
    tr = lpsim.trace(write(tmp_path, sc), "--ms", 3000, "--every", 50)
    # x = -2 + 10 t: off the 4-pixel picture from t = 0.4 s, on the sheet until t = 2.2 s; then the next crossing
    at = {f["t"]: f for f in tr}
    assert at[1500]["objs"] == at[2100]["objs"] == [1]          # alive, unseen, on the sheet
    dark = [f["t"] for f in tr if not lit_at(f, 4)]
    assert 450 <= min(t for t in dark if t > 100) <= 600 and max(t for t in dark if t < 2500) >= 2200
    assert lit_at(next(f for f in tr if f["t"] == 2500), 4)
    with pytest.raises(ValueError, match="sheet"):
        sc.obj(sc.sprite(DOT, 100), lay, Pass([(-2, 0), (10, 0)], speed=10))   # it would end on the sheet


def test_a_hover_leaves_through_the_sheet_edge(tmp_path, lpsim):
    sc, lay = obj_scene(w=4, h=3, size=(30, 9), at=(0, -3))
    lay.state([CLEAR] * (30 * 9))
    sc.obj(sc.sprite(DOT, 100), lay, Hover([(3, 1)], speed=5, dwell=200, leave_chance=1, away=60000), motion="snap")
    tr = lpsim.trace(write(tmp_path, sc), "--ms", 4000, "--every", 50)
    # it leaves by the nearest sheet edge, the left one (3 px away; top 4, bottom 4), not the right or top edge of the
    # 4 x 3 picture (1 px)
    seen = {p for f in tr for p in lit_at(f, 4)}
    assert seen == {(0, 1), (1, 1), (2, 1), (3, 1)} and not lit_at(tr[-1], 4)


def test_lines_move_with_their_layer(tmp_path, lpsim):
    sc, lay = obj_scene(dx=2)
    sc.line((0, 0), (2, 0), (0, 240, 0, 255), lay)
    assert lit_at(lpsim.trace(write(tmp_path, sc))[0], 6) == [(2, 0), (3, 0), (4, 0)]


def test_attach_across_layers_with_different_offsets(tmp_path, lpsim):
    sc, a = obj_scene(w=8, dx=2)
    b = sc.layer("b", dx=-1)
    par = sc.obj(sc.sprite([[[(240, 0, 0, 255)]]], 100), a, Still((0, 0)), motion="snap")
    sc.obj(sc.sprite(DOT, 100), b, attach=(par, 3, 0), motion="snap")
    f = lpsim.trace(write(tmp_path, sc))[0]
    assert red(f, 8)[0].index(240 * 256) == 2 and lit_at(f, 8) == [(5, 0)]   # parent at 0 + 2, child 3 to its right


# --- Pass: no hidden 1 px/s floor; flip_y ----------------------------------------------------------------

def test_a_slow_pass_keeps_its_speed(tmp_path, lpsim):
    sc = Scene(6, 1, margin=0, seed=5)
    sc.layer("bg").state([(0, 0, 0, 255)] * 6)
    sc.obj(sc.sprite(DOT, 100), sc.layer("l"), Pass([(-1, 0), (7, 0)], speed=0.3, dir="fwd", pause=Range(0, 0)))
    tr = {f["t"]: f for f in lpsim.trace(write(tmp_path, sc), "--ms", 12000, "--every", 2000, "--step", 40)}
    for t in (4000, 8000, 12000):
        g = green(tr[t], 6)[0]
        x = sum(i * v for i, v in enumerate(g)) / sum(g)
        assert abs(x - (-1 + 0.3 * (t - 40) / 1000)) < 0.1, (t, x)        # spawned at the first step
    with pytest.raises(ValueError, match="speed"):
        sc.obj(sc.sprite(DOT, 100), sc.layers[1], Pass([(-1, 0), (7, 0)], speed=0))


def test_flip_y_mirrors_a_crossing_upwards(tmp_path, lpsim):
    def frame(path, flip_y):
        sc = Scene(1, 3, margin=0, seed=5)
        sc.layer("bg").state([(0, 0, 0, 255)] * 3)
        spr = sc.sprite([[[(240, 0, 0, 255)], [(0, 240, 0, 255)]]], 100)     # red on top of green
        sc.obj(spr, sc.layer("l"), Pass(path, speed=1, dir="fwd", pause=Range(0, 0), flip_y=flip_y), motion="snap")
        f = lpsim.trace(write(tmp_path, sc), "--ms", 4000, "--every", 100)[-1]
        return [(f["px"][y * 3] > 0, f["px"][y * 3 + 1] > 0) for y in range(3)]
    down, up = [(0, -3), (0, 5)], [(0, 5), (0, -3)]
    # after 3.9 s of travel: down at y -3 + 3.9, up at y 5 - 3.9, both drawn at y 1 (rows 1-2)
    assert frame(down, True) == [(False, False), (True, False), (False, True)]       # moving down: as drawn
    assert frame(up, False) == [(False, False), (True, False), (False, True)]
    assert frame(up, True) == [(False, False), (False, True), (True, False)]         # moving up: mirrored


def test_flip_y_is_flag_bit_3(tmp_path):
    sc = Scene(1, 3, margin=0)
    sc.obj(sc.sprite(DOT, 100), sc.layer("l"), Pass([(0, -3), (0, 5)], speed=1, flip=False, flip_y=True))
    objs = [r for k, r in records(sections(sc.write(tmp_path / "a.lps"))[7][0]) if k == 3][0]
    i = 21 + objs[20] * 6
    assert objs[i] == 2 and objs[i + 1] == (1 | 8)       # Pass, flags: dir any + flip_y


# --- particles on sheets, horizontal particles, sheet-sized surfaces --------------------------------------

def rain(sc, lay, **kw):
    args = dict(colours=[(250, 250, 250, 255)], planes=[Plane(lay)], rate=10, velocity=3, max_alive=32)
    args.update(kw)
    sc.particles(**args)


def shifted_pair(tmp_path, lpsim, build, dx, args):
    """the same scene with the particle layer at rest and shifted by dx: (pstats, frames) of each"""
    out = []
    for d in (0, dx):
        p = write(tmp_path, build(d), f"s{d}.lps")
        out.append((lpsim.pstats(p, *args), lpsim.trace(p, *args)))
    return out


def test_flying_particles_move_with_a_shifted_layer(tmp_path, lpsim):
    def build(d):
        sc = Scene(6, 6, margin=0, seed=8)
        sc.layer("bg").state([(0, 0, 0, 255)] * 36)
        rain(sc, sc.layer("l", dx=d), area=Rect(0, 0, 6, 1))
        return sc
    args = ["--ms", 3000, "--every", 500]
    (st0, tr0), (st2, tr2) = shifted_pair(tmp_path, lpsim, build, 2, args)
    assert [f["p"][0]["fl"] for f in st0] == [f["p"][0]["fl"] for f in st2]      # the same, in sheet coordinates
    assert any(f["p"][0]["fl"] for f in st0)
    for a, b in zip(tr0, tr2):
        ga, gb = red(a, 6), red(b, 6)
        assert all(gb[y][x + 2] == ga[y][x] for y in range(6) for x in range(4)) and all(gb[y][x] == 0 for y in range(6) for x in (0, 1))


def test_lying_particles_move_with_a_shifted_layer(tmp_path, lpsim):
    def build(d):
        sc = Scene(6, 6, margin=0, seed=8)
        sc.layer("bg").state([(0, 0, 0, 255)] * 36)
        lay = sc.layer("l", dx=d)
        ground = sc.surface(Rect(0, 4, 6, 1), 20, layer=lay)
        rain(sc, lay, planes=[Plane(lay, surface=ground)], area=Rect(0, 0, 6, 1), lie_ms=60000)
        return sc
    args = ["--ms", 6000, "--every", 3000]
    (st0, tr0), (st2, tr2) = shifted_pair(tmp_path, lpsim, build, 2, args)
    ly = st0[-1]["p"][0]["ly"]
    assert ly and ly == st2[-1]["p"][0]["ly"] and all(c[1] == 4 for c in ly)
    row0, row2 = red(tr0[-1], 6)[4], red(tr2[-1], 6)[4]
    assert row2[2:] == row0[:4] and row2[:2] == [0, 0]


def test_canvas_area_is_the_window_of_the_sheet(tmp_path, lpsim):
    sc = Scene(6, 3, margin=0, seed=8)
    lay = sc.layer("l", size=(20, 3), at=(0, 0), dx=-10)
    lay.state([CLEAR] * 60)
    rain(sc, lay, rate=20)
    st = lpsim.pstats(write(tmp_path, sc), "--ms", 2000, "--every", 100)
    xs = [q[0] for f in st for q in f["p"][0]["fl"]]
    assert xs and all(10 * 256 <= x < 16 * 256 for x in xs)                     # sheet columns 10..15 under the picture
    hx = st[-1]["p"][0]["hx"]
    assert len(hx) == 6 and min(hx) > 0                                         # every canvas column gets its share


def test_particles_on_an_attached_parent_across_layers(tmp_path, lpsim):
    sc = Scene(8, 4, margin=0, seed=8)
    a, b = sc.layer("a", dx=3), sc.layer("b")
    par = sc.obj(sc.sprite(DOT, 100), a, Still((1, 1)))
    sc.particles([(250, 250, 250, 255)], [Plane(b)], rate=10, velocity=0, life=500, attach=(par, 0, 0), max_alive=8)
    st = lpsim.pstats(write(tmp_path, sc), "--ms", 1000, "--every", 100)
    pts = {(q[0], q[1]) for f in st for q in f["p"][0]["fl"]}
    assert pts == {(4 * 256, 1 * 256)}                                          # the parent's drawn position


def side_scene(velocity, surface=None, land="first", **kw):
    sc = Scene(8, 3, margin=0, seed=9)
    sc.layer("bg").state([(0, 0, 0, 255)] * 24)
    lay = sc.layer("l")
    sf = None if surface is None else sc.surface(surface, 30)
    sc.particles([(250, 250, 250, 255)], [Plane(lay, surface=sf, land=land)], rate=10, velocity=velocity, axis="x",
                 max_alive=32, lie_ms=60000, **kw)
    return sc


def test_horizontal_particles_spawn_on_the_left_or_right_edge(tmp_path, lpsim):
    for vel, edge in ((5, 0), (-5, 7)):
        st = lpsim.pstats(write(tmp_path, side_scene(vel)), "--ms", 3000, "--every", 40)
        for f in st:
            for x, y, _ in f["p"][0]["fl"]:
                assert 0 <= y < 3 * 256                                         # across the motion: within the rows
        first = next(f["p"][0]["fl"][0] for f in st if f["p"][0]["fl"])
        assert abs((first[0] >> 8) - edge) <= 1                                 # one step in: still at the edge
        hx = st[-1]["p"][0]["hx"]
        assert hx[edge] == st[-1]["p"][0]["spawned"]                            # every spawn on that edge column
        # each particle keeps its row and moves along x
        tracks = {}
        for f in st[:20]:
            for x, y, _ in f["p"][0]["fl"]:
                tracks.setdefault(y, []).append(x)
        assert any(len(v) > 3 and (v == sorted(v) if vel > 0 else v == sorted(v, reverse=True)) for v in tracks.values())


def test_horizontal_particles_land_sideways(tmp_path, lpsim):
    st = lpsim.pstats(write(tmp_path, side_scene(5, Rect(5, 0, 2, 3))), "--ms", 10000, "--every", 1000)
    ly = st[-1]["p"][0]["ly"]
    assert ly and {c[0] for c in ly} == {5}                                     # the first cell along the row
    assert {c[1] for c in ly} == {0, 1, 2}
    st = lpsim.pstats(write(tmp_path, side_scene(5, Rect(4, 0, 3, 3), land="scatter")), "--ms", 20000, "--every", 1000)
    assert {c[0] for c in st[-1]["p"][0]["ly"]} == {4, 5, 6}                    # scatter: any cell of the row


def test_particle_axis_in_the_file(tmp_path, lpsim):
    sc = side_scene(5)
    rec = records(sections(sc.write(tmp_path / "a.lps"))[8][0])[-1][1]
    assert rec[-1] == 1                                                          # the trailing axis byte
    sc2 = Scene(8, 3, margin=0, seed=9)
    sc2.layer("bg").state([(0, 0, 0, 255)] * 24)
    sc2.particles([(250, 250, 250, 255)], [Plane(sc2.layer("l"))], rate=10, velocity=5, max_alive=32, lie_ms=60000)
    rec2 = records(sections(sc2.write(tmp_path / "b.lps"))[8][0])[-1][1]
    assert rec[:-1] == rec2                                                      # 'y' writes the old record
    with pytest.raises(ValueError, match="axis"):
        sc2.particles([(1, 1, 1, 255)], [Plane(sc2.layers[1])], rate=1, axis="z")


def test_a_surface_must_match_its_planes_sheet(tmp_path, lpsim):
    sc = Scene(4, 3, margin=0, seed=9)
    a, b = sc.layer("a"), sc.layer("b", size=(9, 3), at=(0, 0))
    canvas_sf, sheet_sf = sc.surface(Rect(0, 2, 4, 1), 10), sc.surface(Rect(0, 2, 9, 1), 10, layer=b)
    with pytest.raises(ValueError, match="sheet"):
        sc.particles([(1, 1, 1, 255)], [Plane(b, surface=canvas_sf)], rate=1)
    with pytest.raises(ValueError, match="sheet"):
        sc.particles([(1, 1, 1, 255)], [Plane(a, surface=sheet_sf)], rate=1)
    sc.particles([(1, 1, 1, 255)], [Plane(b, surface=sheet_sf)], rate=1)        # fine
    data = sc.write(tmp_path / "a.lps")
    lpsim(tmp_path / "a.lps", "--ms", 0)
    part = records(sections(data)[8][0])
    assert len(part[1][1]) == 2 + (27 + 7) // 8 + 4 and struct.unpack("<HH", part[1][1][-4:]) == (9, 3)
    assert len(part[0][1]) == 2 + (12 + 7) // 8                                  # a canvas surface: the old record
    # the core refuses a plane whose layer's sheet differs from its surface: point the source's plane at layer a
    body = bytearray(zlib.decompress(data[20:]))
    pl = struct.pack("<BHBB", 1, 65535, 1, 0)
    assert body.count(pl) == 1
    body[body.index(pl)] = 0
    bad = data[:12] + struct.pack("<I", len(body)) + data[16:20] + zlib.compress(bytes(body))
    (tmp_path / "b.lps").write_bytes(bad)
    r = lpsim(tmp_path / "b.lps", check=False)
    assert r.returncode == 2 and "surface" in r.stderr


# --- clips: sheet-sized frames through the layer's offset ---------------------------------------------------

def clip_scene(dx=0, size=None, at=None):
    sc = Scene(6, 1, margin=0, seed=3)
    sc.layer("bg").state([(0, 0, 0, 255)] * 6)
    lay = sc.layer("l", dx=dx, size=size, at=at)
    n = lay.sw * lay.sh
    sc.clip([[(0, 0, 240, 255) if i == 1 else CLEAR for i in range(n)]], 100, lay, loop=True)
    return sc


def test_clips_move_with_their_layer(tmp_path, lpsim):
    b = lambda sc: blue(lpsim.trace(write(tmp_path, sc), "--ms", 200, "--every", 100)[-1], 6)[0]
    assert b(clip_scene()) == [0, 240 * 256, 0, 0, 0, 0]
    assert b(clip_scene(dx=2)) == [0, 0, 0, 240 * 256, 0, 0]
    g = b(clip_scene(dx=2.5))
    assert abs(g[3] - 120 * 256) <= 2 * 256 and abs(g[4] - 120 * 256) <= 2 * 256 and g[:3] == [0, 0, 0]
    # a 3 x 1 sheet at visible x 2: its frames are 3 pixels, sheet pixel 1 at canvas 3
    assert b(clip_scene(size=(3, 1), at=(2, 0))) == [0, 0, 0, 240 * 256, 0, 0]
    sc = clip_scene(size=(3, 1), at=(2, 0))
    with pytest.raises(ValueError, match="sheet"):
        sc.clip([[CLEAR] * 6], 100, sc.layers[1])                           # the visible picture is not the sheet


# --- lint and cost ----------------------------------------------------------------------------------------

def test_lint_and_cost_see_the_sheet(tmp_path):
    sc = Scene(4, 3, margin=0)
    lay = sc.layer("wide", size=(12, 3), at=(0, 0), dx=ByValue("p", {0: 0, 8: -8}))
    lay.state([(255, 255, 255, 255) if x == 10 else (0, 0, 0, 0) for y in range(3) for x in range(12)])
    codes = [(c, w) for c, _, w in sc.lint()]
    assert ("white", "layer 'wide' state 0") in codes            # beyond the picture at rest, but it scrolls in
    base = Scene(4, 3, margin=0)
    base.layer("plain").state([(0, 0, 0, 0)] * 12)
    assert sc.cost() > base.cost()                               # the sheet buffer costs its rows
    plain = Scene(4, 3, margin=0)
    plain.layer("plain", dy=ByValue("p", {0: 0, 1: 1})).state([(0, 0, 0, 0)] * 12)
    assert plain.cost() == base.cost()                           # a default layer costs as before


# --- review fixes -----------------------------------------------------------------------------------------

def test_a_long_line_on_a_wide_sheet_keeps_its_slope(tmp_path, lpsim):
    sc = Scene(13, 11, margin=2, seed=1)
    lay = sc.layer("wide", size=(400, 15))
    lay.state([CLEAR] * (400 * 15))
    sc.line((0, 0), (300, 20), (0, 240, 0, 255), lay)                 # rises 0.8 px over the 13 visible columns
    pts = lit_at(lpsim.trace(write(tmp_path, sc))[0], 13)
    assert sorted({x for x, _ in pts}) == list(range(13))
    for x, y in pts:
        assert abs(y - (x + 2) * 20 / 300) <= 1, pts                  # canvas x = visible x + 2


def test_a_rect_area_wider_than_256_spawns_over_its_whole_width(tmp_path, lpsim):
    sc = Scene(4, 2, margin=0, seed=3)
    lay = sc.layer("strip", size=(600, 2), at=(0, 0))
    lay.state([CLEAR] * 1200)
    sc.particles([(250, 250, 250, 255)], [Plane(lay)], rate=200, velocity=0, life=300, area=Rect(0, 0, 600, 1),
                 max_alive=64)
    st = lpsim.pstats(write(tmp_path, sc), "--ms", 6000, "--every", 100)
    xs = {q[0] >> 8 for f in st for q in f["p"][0]["fl"]}
    assert max(xs) > 500 and len([x for x in xs if x >= 256]) > 100


def test_objects_are_clipped_to_their_sheet(tmp_path, lpsim):
    sc = Scene(13, 11, margin=0, seed=1)
    lay = sc.layer("tile", size=(5, 5), at=(4, 3))
    lay.state([CLEAR] * 25)
    sc.obj(sc.sprite(DOT, 100), lay, Hover([(6, 5)], speed=10, dwell=300, leave_chance=1, away=60000), motion="snap")
    tr = lpsim.trace(write(tmp_path, sc), "--ms", 5000, "--every", 100)
    for f in tr:
        assert all(4 <= x < 9 and 3 <= y < 8 for x, y in lit_at(f, 13)), (f["t"], lit_at(f, 13))
    assert not lit_at(tr[-1], 13)                                     # away: unseen, not parked beside the tile
    # particles and lines too
    sc = Scene(13, 11, margin=0, seed=1)
    lay = sc.layer("tile", size=(5, 5), at=(4, 3))
    lay.state([CLEAR] * 25)
    sc.line((-3, 2), (8, 2), (0, 240, 0, 255), lay)
    sc.particles([(0, 240, 0, 255)], [Plane(lay)], rate=20, velocity=4, max_alive=32)
    for f in lpsim.trace(write(tmp_path, sc), "--ms", 3000, "--every", 100):
        assert all(4 <= x < 9 and 3 <= y < 8 for x, y in lit_at(f, 13)), (f["t"], lit_at(f, 13))


def test_an_object_half_over_a_fractional_sheet_edge_is_half_drawn(tmp_path, lpsim):
    sc = Scene(6, 1, margin=0, seed=1)
    sc.layer("bg").state([(0, 0, 0, 255)] * 6)
    lay = sc.layer("tile", size=(3, 1), at=(2, 0), dx=0.5)          # the sheet covers canvas x 2.5 .. 5.5
    lay.state([CLEAR] * 3)
    sc.obj(sc.sprite(DOT, 100), lay, Still((1.5, 0)))               # canvas x 1.5 + 0.5 = 2: half inside the sheet
    g = green(lpsim.trace(write(tmp_path, sc))[0], 6)[0]
    assert abs(g[2] - 120 * 256) <= 2 * 256 and g[1] == 0


def test_a_long_strip_buffers_only_its_window(tmp_path, lpsim):
    def needed(sw):
        sc = Scene(13, 11, seed=1)
        lay = sc.layer("strip", size=(sw, 15), dx=ByValue("p", {0: 0, 1000: -1000}))
        lay.state([(9, 9, 9, 255)] * (sw * 15))
        lay.sway([(x, 3) for x in range(-2, sw - 2, 7)], 2, 900)
        lay.flicker(Rect(-2, 5, sw, 1), strength=0.4)
        p = write(tmp_path, sc, f"n{sw}.lps")
        r = lpsim(p, "--needed")
        import json
        return json.loads(r.stdout)
    small, big = needed(100), needed(1000)
    assert small["needed"] == small["measured"] and big["needed"] == big["measured"]
    # the buffer is the window's columns, not the strip's: 900 more columns cost only the modifiers' own state
    assert big["block"] < 100 * 1024
    # a swaying pixel just left of the window (sheet column 34, the window starts at 36) still swings into view
    sc = Scene(4, 1, margin=0, seed=1)
    lay = sc.layer("strip", size=(1000, 1), at=(0, 0), dx=-36)
    lay.state([(240, 0, 0, 255) if x == 34 else CLEAR for x in range(1000)])
    lay.sway([(34, 0)], 2.5, 1000)
    tr = lpsim.trace(write(tmp_path, sc), "--ms", 2000, "--every", 50)
    assert max(f["px"][0] for f in tr) > 100 * 256


def test_a_huge_offset_does_not_overflow(tmp_path, lpsim):
    sc = Scene(4, 1, margin=0, seed=1)
    sc.var("v", 0)
    sc.event(every_ms=100, var="v", to=8000000, rise_ms=0, hold=100000, fall_ms=0)
    lay = sc.layer("l", dx=ByVar("v", scale=200))
    lay.state([(9, 9, 9, 255)] * 4)
    r = lpsim(write(tmp_path, sc), "--ms", 1000, "--every", 500)
    assert r.returncode == 0
