"""Task 4: pixel modifiers (flicker, blink, wave, sway, glow), Range params, static-run cache."""
import struct
import zlib

import pytest

from scene import Scene, Layer, ByValue, Range, Rect, Mask
from .lpshelper import ROOT

FULL = 255 * 256


def write(tmp_path, sc, name="m.lps"):
    p = tmp_path / name
    sc.write(p)
    return p


def series(frames, i, c=0):
    return [f["px"][i * 3 + c] for f in frames]


def corr(a, b):
    n = len(a)
    ma, mb = sum(a) / n, sum(b) / n
    cov = sum((x - ma) * (y - mb) for x, y in zip(a, b))
    va = sum((x - ma) ** 2 for x in a)
    vb = sum((y - mb) ** 2 for y in b)
    return cov / (va * vb) ** 0.5


def blank(sc, name="l", **kw):
    """A layer with one fully transparent state over the visible area."""
    L = sc.layer(name, **kw)
    L.state([(0, 0, 0, 0)] * (sc.w * sc.h))
    return L


# --- flicker ---------------------------------------------------------------------------------------

def flicker_scene(tmp_path, period, seed=7, n=6):
    sc = Scene(n, 1, seed=seed)
    L = blank(sc)
    L.flicker([(x, 0) for x in range(n)], colours=[(40, 0, 0), (255, 128, 0)], period_ms=period)
    return write(tmp_path, sc, f"f{seed}.lps")


@pytest.mark.parametrize("period", [Range(300, 700), 500])
def test_flicker_pixels_not_in_phase_and_within_colours(tmp_path, lpsim, period):
    for seed in (7, 1, 2, 3, 99, 12345):
        tr = lpsim.trace(flicker_scene(tmp_path, period, seed), "--ms", 10000)
        for i in range(6):
            r, g = series(tr, i, 0), series(tr, i, 1)
            assert 40 * 256 <= min(r) and max(r) <= 255 * 256 and max(r) - min(r) > 100 * 256   # actually flickers
            assert 0 <= min(g) and max(g) <= 128 * 256
        for i in range(6):
            for j in range(i + 1, 6):
                assert corr(series(tr, i), series(tr, j)) < 0.5, (seed, i, j)


def test_flicker_strength_dims_layer_pixel(tmp_path, lpsim):
    sc = Scene(3, 1, seed=3)
    L = sc.layer("l")
    L.state([(200, 200, 200, 255)] * 3)
    L.flicker([(0, 0), (1, 0)], strength=0.5, period_ms=400)     # pixel 2 is not modified
    tr = lpsim.trace(write(tmp_path, sc), "--ms", 6000)
    for i in (0, 1):
        s = series(tr, i)
        assert min(s) >= 100 * 256 - 256 and max(s) <= 200 * 256 and max(s) - min(s) > 40 * 256
    assert set(series(tr, 2)) == {200 * 256}


def test_range_gives_different_rhythm_per_pixel(tmp_path, lpsim):
    tr = lpsim.trace(flicker_scene(tmp_path, Range(200, 900)), "--ms", 10000)

    def crossings(s):
        mid = (min(s) + max(s)) / 2
        return sum(1 for a, b in zip(s, s[1:]) if (a < mid) != (b < mid))
    assert len({crossings(series(tr, i)) for i in range(6)}) > 2


# --- blink -----------------------------------------------------------------------------------------

def test_blink_duty_within_jitter(tmp_path, lpsim):
    n = 12
    sc = Scene(n, 1, seed=5)
    L = sc.layer("l")
    L.state([(255, 255, 255, 255)] * n)
    L.blink([(x, 0) for x in range(n)], on_ms=300, off_ms=700, jitter=0.5)
    tr = lpsim.trace(write(tmp_path, sc), "--ms", 120000)
    on = sum(1 for f in tr for i in range(n) if f["px"][i * 3] == FULL) / (len(tr) * n)
    off = sum(1 for f in tr for i in range(n) if f["px"][i * 3] == 0) / (len(tr) * n)
    assert on + off == 1.0                                       # blink is on or off, never in between
    assert abs(on - 0.3) < 0.04
    # pixels are not in step
    assert corr(series(tr, 0), series(tr, 1)) < 0.5


def test_blink_without_jitter_is_regular(tmp_path, lpsim):
    sc = Scene(1, 1, seed=2)
    L = sc.layer("l")
    L.state([(255, 255, 255, 255)])
    L.blink((0, 0), on_ms=200, off_ms=600, jitter=0)
    tr = lpsim.trace(write(tmp_path, sc), "--ms", 40000)
    s = series(tr, 0)
    assert abs(sum(1 for v in s if v) / len(s) - 0.25) < 0.01
    runs = []
    cur = 0
    for a, b in zip(s, s[1:]):
        cur += 1
        if (a == 0) != (b == 0):
            runs.append(cur)
            cur = 0
    assert set(runs[1:-1]) <= {5, 15}                            # 200 ms and 600 ms at 40 ms/frame


# --- wave ------------------------------------------------------------------------------------------

def argmax(f, n, stride=1):
    v = [f["px"][i * 3] for i in range(n)]
    return v.index(max(v))


def test_wave_crest_moves_speed_px_per_s(tmp_path, lpsim):
    sc = Scene(12, 1)
    L = sc.layer("l")
    L.state([(100, 100, 100, 255)] * 12)
    L.wave(Rect(0, 0, 12, 1), "right", speed=4, width=2, strength=1.0)
    tr = {t["t"]: t for t in lpsim.trace(write(tmp_path, sc), "--ms", 2400)}
    assert [argmax(tr[t], 12) for t in (480, 1000, 1480, 2000)] == [1, 3, 5, 7]
    assert tr[1000]["px"][3 * 3] == 200 * 256                    # crest doubles the brightness (strength 1)
    assert tr[1000]["px"][9 * 3] == 100 * 256                    # far from the crest: untouched


def test_wave_directions(tmp_path, lpsim):
    sc = Scene(10, 1)
    L = sc.layer("l")
    L.state([(100, 100, 100, 255)] * 10)
    L.wave(Rect(0, 0, 10, 1), "left", speed=4, width=2, strength=1.0)
    tr = {t["t"]: t for t in lpsim.trace(write(tmp_path, sc), "--ms", 1200)}
    assert [argmax(tr[t], 10) for t in (480, 1000)] == [8, 6]
    sc = Scene(1, 10)
    L = sc.layer("l")
    L.state([(100, 100, 100, 255)] * 10)
    L.wave(Rect(0, 0, 1, 10), "down", speed=4, width=2, strength=1.0)
    tr = {t["t"]: t for t in lpsim.trace(write(tmp_path, sc, "v.lps"), "--ms", 1200)}
    assert [argmax(tr[t], 10) for t in (480, 1000)] == [1, 3]


def test_wave_colour_tints_toward_colour(tmp_path, lpsim):
    sc = Scene(8, 1)
    L = blank(sc)
    L.wave(Rect(0, 0, 8, 1), "right", speed=4, width=2, colour=(0, 0, 255, 255))
    tr = {t["t"]: t for t in lpsim.trace(write(tmp_path, sc), "--ms", 1000)}
    assert tr[1000]["px"][3 * 3 + 2] == FULL and tr[1000]["px"][3 * 3] == 0
    assert tr[1000]["px"][7 * 3 + 2] == 0


# --- sway ------------------------------------------------------------------------------------------

def test_sway_offset_within_amp(tmp_path, lpsim):
    sc = Scene(9, 1, seed=4)
    L = sc.layer("l")
    L.state([(255, 255, 255, 255) if x == 4 else (0, 0, 0, 0) for x in range(9)])
    L.sway((4, 0), amp_px=1.5, period_ms=1000)
    tr = lpsim.trace(write(tmp_path, sc), "--ms", 6000)
    offs = []
    for f in tr:
        v = [f["px"][x * 3] for x in range(9)]
        tot = sum(v)
        assert abs(tot - FULL) <= 2                              # intensity is conserved (split between 2 pixels)
        offs.append(sum(x * a for x, a in enumerate(v)) / tot - 4)
    assert max(abs(o) for o in offs) <= 1.5 + 0.02
    assert max(offs) > 1.2 and min(offs) < -1.2                  # really swings to both sides


# --- glow ------------------------------------------------------------------------------------------

def glow_scene(strength, radius=1):
    sc = Scene(5, 5)
    L = sc.layer("l")
    L.state([(255, 255, 255, 255) if (x, y) == (2, 2) else (0, 0, 0, 0) for y in range(5) for x in range(5)])
    L.glow((2, 2), radius=radius, strength=strength)
    return sc


def lum(f, w, x, y):
    return f["px"][(y * w + x) * 3]


def test_glow_adds_strength_to_8_neighbours_only(tmp_path, lpsim):
    f = lpsim.trace(write(tmp_path, glow_scene(0.25)))[0]
    for y in range(5):
        for x in range(5):
            v = lum(f, 5, x, y)
            if (x, y) == (2, 2):
                assert v == FULL
            elif max(abs(x - 2), abs(y - 2)) == 1:
                assert v == FULL // 4 or abs(v - FULL / 4) <= 1, (x, y, v)
            else:
                assert v == 0, (x, y)


def test_glow_off_when_strength_zero_and_by_default(tmp_path, lpsim):
    f = lpsim.trace(write(tmp_path, glow_scene(0)))[0]
    assert sum(f["px"]) == FULL * 3
    sc = Scene(3, 3)
    L = sc.layer("l")
    L.state([(255, 255, 255, 255) if (x, y) == (1, 1) else (0, 0, 0, 0) for y in range(3) for x in range(3)])
    L.glow((1, 1))
    assert sum(lpsim.trace(write(tmp_path, sc, "d.lps"))[0]["px"]) == FULL * 3


def test_glow_follows_by_value_strength(tmp_path, lpsim):
    sc = glow_scene(0)
    sc.layers[0].mods.clear()
    sc.layers[0].glow((2, 2), strength=ByValue("night", {0: 0, 1: 0.5}))
    p = write(tmp_path, sc)
    assert lum(lpsim.trace(p, "--set", "night=0")[0], 5, 1, 1) == 0
    assert abs(lum(lpsim.trace(p, "--set", "night=1")[0], 5, 1, 1) - FULL / 2) <= 1


def test_glow_radius_2_falls_off(tmp_path, lpsim):
    f = lpsim.trace(write(tmp_path, glow_scene(0.5, radius=2)))[0]
    assert abs(lum(f, 5, 3, 2) - FULL / 2) <= 1                  # distance 1: full strength
    assert abs(lum(f, 5, 4, 2) - FULL / 4) <= 1                  # distance 2: half of it


def test_glow_source_in_margin_lights_edge_pixels(tmp_path, lpsim):
    sc = Scene(5, 5)                                             # margin 2: visible x,y = -2..6
    L = sc.layer("l")
    px = [(0, 0, 0, 0)] * (sc.cw * sc.ch)
    px[(2 + 2) * sc.cw + (-1 + 2)] = (255, 255, 255, 255)        # visible (-1, 2), outside the 5x5
    L.state(px)
    L.glow((-1, 2), radius=1, strength=0.5)
    f = lpsim.trace(write(tmp_path, sc))[0]
    assert all(abs(lum(f, 5, 0, y) - FULL / 2) <= 1 for y in (1, 2, 3))
    assert all(lum(f, 5, 0, y) == 0 for y in (0, 4))
    assert all(lum(f, 5, x, y) == 0 for x in range(1, 5) for y in range(5))


def test_glow_acts_below_not_above(tmp_path, lpsim):
    sc = glow_scene(0.5)
    top = sc.layer("top")                                        # above the glow's layer
    top.state([(255, 0, 0, 255) if (x, y) == (3, 2) else (0, 0, 0, 0) for y in range(5) for x in range(5)])
    f = lpsim.trace(write(tmp_path, sc))[0]
    assert f["px"][(2 * 5 + 3) * 3:(2 * 5 + 3) * 3 + 3] == [FULL, 0, 0]     # the glow does not reach layers above
    assert abs(lum(f, 5, 1, 2) - FULL / 2) <= 1                              # but lights the others


# --- determinism, cache ---------------------------------------------------------------------------

def busy_scene(seed):
    sc = Scene(6, 4, seed=seed)
    sc.layer("sky").state([(10, 20, 60, 255)] * 24)
    L = sc.layer("fire")
    L.state([(200, 80, 0, 255)] * 24)
    L.flicker(Rect(0, 0, 6, 2), strength=0.6, period_ms=Range(150, 500))
    L.blink([(5, 3), (4, 3)], on_ms=Range(200, 400), off_ms=300, jitter=0.3)
    L.sway((2, 3), amp_px=1, period_ms=700)
    L.wave(Rect(0, 2, 6, 2), "right", speed=3, width=2, strength=0.5)
    L.glow([(0, 0), (-1, 1)], strength=0.3)
    sc.layer("roof", z=10).state([(30, 30, 30, 255) if y == 3 else (0, 0, 0, 0) for y in range(4) for x in range(6)])
    sc.tint((0, 0, 40, 60), z=20)
    return sc


def test_deterministic_per_seed(tmp_path, lpsim):
    a = lpsim.trace(write(tmp_path, busy_scene(11), "a.lps"), "--ms", 4000)
    b = lpsim.trace(write(tmp_path, busy_scene(11), "b.lps"), "--ms", 4000)
    c = lpsim.trace(write(tmp_path, busy_scene(12), "c.lps"), "--ms", 4000)
    assert [t["px"] for t in a] == [t["px"] for t in b]
    assert [t["px"] for t in a] != [t["px"] for t in c]
    d = lpsim.trace(write(tmp_path, busy_scene(11), "d.lps"), "--ms", 4000, "--seed", 12)
    assert [t["px"] for t in d] == [t["px"] for t in c]          # --seed behaves like the header seed


def test_deterministic_for_several_seeds_and_reseed(tmp_path, lpsim):
    for seed in (1, 2):
        runs = [[t["px"] for t in lpsim.trace(write(tmp_path, busy_scene(seed), f"s{seed}{k}.lps"), "--ms", 3000)]
                for k in range(2)]
        assert runs[0] == runs[1]
        re = [t["px"] for t in lpsim.trace(write(tmp_path, busy_scene(5), f"r{seed}.lps"), "--ms", 3000, "--seed", seed)]
        assert re == runs[0]                                     # reseed redraws the same streams


def test_cache_on_off_identical_and_static_runs_not_rebuilt(tmp_path, lpsim):
    p = write(tmp_path, busy_scene(3))
    on = lpsim.trace(p, "--ms", 4000)
    off = lpsim.trace(p, "--ms", 4000, "--no-cache")
    assert [t["px"] for t in on] == [t["px"] for t in off]
    assert on[-1]["rebuilds"] == 1                               # static runs composed once, dynamic drawn per frame
    assert off[-1]["rebuilds"] == len(off)
    assert len({tuple(t["px"]) for t in on}) > 50                # and the picture really moves


def test_static_scene_still_cached_with_unused_modifier_free_layers(tmp_path, lpsim):
    sc = Scene(2, 2)
    sc.layer("a").state([(1, 2, 3, 255)] * 4)
    sc.layer("b").state([(9, 9, 9, 128)] * 4)
    tr = lpsim.trace(write(tmp_path, sc), "--ms", 400)
    assert tr[-1]["rebuilds"] == 1


# --- writer ----------------------------------------------------------------------------------------

def test_writer_pixels_are_visible_coordinates_with_margin(tmp_path):
    sc = Scene(4, 3)
    L = blank(sc)
    L.glow((-2, -2), strength=0.1)             # the corner of the canvas
    L.glow((5, 4), strength=0.1)               # the far corner (w+m-1, h+m-1)
    for bad in [(-3, 0), (6, 0), (0, 5), (0, -3)]:
        with pytest.raises(ValueError, match="canvas"):
            L.glow(bad, strength=0.1)
    L.flicker(Rect(-2, 0, 8, 1), strength=0.5, period_ms=300)       # x -2..5 fits the canvas
    with pytest.raises(ValueError, match="canvas"):
        L.flicker(Rect(-2, 0, 9, 1), strength=0.5, period_ms=300)   # x up to 6: outside


def test_writer_argument_checks():
    sc = Scene(4, 3)
    L = blank(sc)
    with pytest.raises(ValueError, match="colours or strength"):
        L.flicker((0, 0), period_ms=300)
    with pytest.raises(ValueError, match="colours or strength"):
        L.flicker((0, 0), colours=[(1, 1, 1)], strength=0.5, period_ms=300)
    with pytest.raises(ValueError, match="Range"):
        Range(5, 1)
    with pytest.raises(ValueError, match="direction"):
        L.wave(Rect(0, 0, 2, 2), "sideways", speed=1, width=1, strength=0.5)
    with pytest.raises(ValueError, match="radius"):
        L.glow((0, 0), radius=5, strength=0.1)
    with pytest.raises(ValueError, match="Range"):
        sc.layer("r", dy=Range(0, 1))
    with pytest.raises(ValueError, match="Range"):
        sc.brightness(Range(0, 1))
    with pytest.raises(ValueError, match="no pixels"):
        L.flicker([], strength=0.5, period_ms=300)
    with pytest.raises(ValueError, match="mask"):
        L.flicker(Mask([True] * 5), strength=0.5, period_ms=300)


def test_mask_target(tmp_path, lpsim):
    sc = Scene(4, 1, seed=1)
    L = sc.layer("l")
    L.state([(200, 200, 200, 255)] * 4)
    L.blink(Mask([True, False, True, False]), on_ms=100, off_ms=100, jitter=0)
    tr = lpsim.trace(write(tmp_path, sc), "--ms", 2000)
    assert set(series(tr, 1)) == {200 * 256} and set(series(tr, 3)) == {200 * 256}
    assert set(series(tr, 0)) == {0, 200 * 256}


def test_core_rejects_modifier_on_unknown_layer(tmp_path, lpsim):
    sc = Scene(2, 1)
    L = sc.layer("l")
    L.state([(1, 1, 1, 255)] * 2)
    L.glow((0, 0), strength=0.1)
    data = bytearray(sc.write(tmp_path / "ok.lps"))
    body = bytearray(zlib.decompress(bytes(data[20:])))
    i = 0
    while i < len(body):                                          # find MODS (tag 6), set its layer byte to 9
        tag, n = body[i], int.from_bytes(body[i + 1:i + 4], "little")
        if tag == 6:
            body[i + 4 + 3] = 9
        i += 4 + n
    bad = bytes(data[:20]) + zlib.compress(bytes(body))
    (tmp_path / "bad.lps").write_bytes(bad)
    r = lpsim(tmp_path / "bad.lps", check=False)
    assert r.returncode == 2 and "layer" in r.stderr
