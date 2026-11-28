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
