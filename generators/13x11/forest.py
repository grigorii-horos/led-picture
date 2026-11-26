#!/usr/bin/env python3
"""Forest (remake of the static 'forest' from the first slideshow): blue sky with a sun,
two fir trees drawn on the pixel grid (rows 1-1-3-3-5-5 wide), a big near fir on the
right cut by the screen edge (objects may be cut by the edges, owner), grass below.
Animated (owner picked all six): clouds drift (over the sun too), wind light runs over the
crowns, the sun's glow breathes, pairs of birds fly by, a squirrel runs across the grass,
a butterfly flutters in the gap between the left trunks.
Layers (2026-11-17): the base is two 60 s segments, "calm" (usually) and "windy"
(stronger wind light, eases in and out); two cloud layers (only over open sky), two bird
layers in front of the trees (pairs, a wedge, a big bird, singles, a swallow; own wing
rhythm and shade per bird), a squirrel layer (left / right / stops in the middle) and a
butterfly layer (two places) - all random and independent. 100 ms frames."""
import sys
from pathlib import Path as _P
sys.path.insert(0, str(_P(__file__).resolve().parents[2] / "tools" / "lib"))
import math
from ledlib import W, H, mix, smooth, render, render_overlay, write, Anim, EMPTY, sprite, dot, birds as flock, cloud_cross, random_crossings, ClipSpec, led_hex, butterfly as butterfly_clip
import scenery as sc  # noqa: E402  (2026-11-18: values - time of day, weather)

GROUND = 9                                  # grass from this row
# fir trees: (centre x, top y, colour top, colour bottom); half-width = rows below top // 2
# each tree its own green so they don't merge: far left lighter, middle deeper
FIRS = [(2, 3, (90, 200, 60), (60, 170, 45)), (6, 1, (15, 125, 40), (5, 95, 30))]   # middle: deeper green (owner)
# crowns end a row above the grass, trunks show under every tree (the near one is
# 2 px wide, its right half off-screen)
TRUNKS = {(2, 8), (6, 8), (12, 8)}
# the near one: centre off-screen on the right, wider steps, darker (closer, in shade)
BIG = (13, 0, (15, 95, 35), (5, 65, 25))
# row 5 between the two left trees read as one flat run of 3 leaf pixels: its middle one
# a bit bluer separates the trees (owner)
GAP = {(4, 5)}
# the left tree's outer column had a single leaf pixel; one green-blue pixel above it (owner)
SUN = (3, 1)                                # left, clear of the big tree (owner)
F = 600
T = F / 10
# small and high: big ones washed out the tree tops (owner); x0, y, w, h, speed
CLOUDS = [(0, 0.3, 1.8, .7, 1), (10, 1.6, 1.3, .5, 2), (18, 0.5, 2.0, .7, 1)]
BIRDS = [(8, 2, 1), (38, 1, -1)]            # pairs: (start s, row, direction), in front of the trees
SQUIRREL_T0 = 24.0                          # runs left -> right along the grass, 1 px / 0.25 s
SQUIRREL_C = (230, 110, 25)


def fir(px, py, cx, top, extra=0):
    """Rows widen by 2 every 2 rows (1-1-3-3-5-5); extra = wider for the near tree."""
    d = py - top
    return d >= 0 and py < GROUND - 1 and abs(px - cx) <= d // 2 + extra


def birds(t):
    out = set()
    for t0, row, dr in BIRDS:
        tt = t - t0
        if not 0 <= tt < 10:
            continue
        step = int(tt / 0.3)
        for off, dy in ((0, 0), (-3, 1)):
            x = -2 + step // 2 + off
            if dr < 0:
                x = W - 1 - x
            y = row + dy
            wy = y - 1 if step % 2 == 0 else y
            out |= {(x, y), (x - 1, wy), (x + 1, wy)}
    return out


def squirrel(t):
    """{pixel: colour}: a body pixel on the grass row and a tail pixel that bobs up."""
    tt = t - SQUIRREL_T0
    if not 0 <= tt < 4.5:
        return {}
    step = int(tt / 0.25)
    x = -1 + step
    tail_up = step % 2 == 0
    out = {(x, GROUND): SQUIRREL_C}
    tail = (x - 1, GROUND - 1) if tail_up else (x - 1, GROUND)
    if tail not in TRUNKS:
        out[tail] = (180, 80, 20)
    return out


def butterfly(t):
    """Between the two left trunks (x 3..5), never over a trunk."""
    return (4 + .9 * math.sin(2 * math.pi * t / 6) + .1 * math.sin(2 * math.pi * t / 1.2),
            8.0 + .5 * math.sin(2 * math.pi * t / 4) + .2 * math.sin(2 * math.pi * t / 1.5))


def scene(k, windy=False):
    """Base only (birds, squirrel and butterfly are overlays now)."""
    p = k / F
    t = p * T
    a = 2 * math.pi * p
    bd, sq, bx, by = set(), {}, -9, -9
    glow = 1.8 + .35 * math.sin(a * 6)                                            # the glow breathes
    # windy: clouds twice as fast (whole wraps, so the segment ends where calm starts),
    # stronger and faster wind light that eases in and out over 4 s at the ends
    gust = smooth(min(1.0, t / 4, (T - t) / 4)) if windy else 0.0
    cspeed = 2 if windy else 1

    def s(x, y):
        px, py = round(x), round(y)
        c = mix((40, 125, 255), (155, 210, 255), y / GROUND)                       # sky
        # low down the sky fades into a green-blue haze of the forest behind, so the gap
        # under the crowns does not read as open sky (owner)
        c = mix(c, (40, 150, 120), smooth(min(1.0, max(0.0, (y - 5.5) / 3))))
        r2 = (px - SUN[0]) ** 2 + (py - SUN[1]) ** 2
        c = mix(c, (255, 225, 130), (.4 + .08 * math.sin(a * 6)) * math.exp(-r2 / (2 * glow ** 2)))
        c = mix(c, (255, 240, 160), math.exp(-r2 / (2 * .8 ** 2)))                # bright core
        for cx0, cy, w, h, sp in ():                                              # clouds are layers now
            cx = (cx0 + p * 25 * sp * cspeed) % 25 - 6
            kk = min(1.0, 1.8 * smooth(1 - math.hypot((x - cx) / w, (y - cy) / h)))
            c = mix(c, (255, 255, 255), kk * max(0.0, 1 - (y - 4) / 2))
        if py >= GROUND:
            c = mix((25, 95, 15), (15, 75, 10), (py - GROUND) / 1.5)              # grass: dark, as in the first version (owner)
        for cx, top, c0, c1 in FIRS:
            if fir(px, py, cx, top):
                c = mix(c0, c1, (py - top) / (GROUND - top))
                if (py - top) % 2 == 0:
                    c = mix(c, (200, 255, 150), .2)                              # lit top of each tier
        if (px, py) == (0, 6):                                                     # soften the left tree's edge
            c = mix(mix(FIRS[0][2], FIRS[0][3], 3 / 6), (60, 150, 210), .45)
        if (px, py) in GAP:
            c = mix(c, (60, 150, 210), .45)                                       # bluer: where the two left trees meet
        if (px, py) in TRUNKS:
            c = (95, 45, 15)                                                       # a touch darker (owner)
        cx, top, c0, c1 = BIG
        if fir(px, py, cx, top, extra=1):
            c = mix(c0, c1, (py - top) / GROUND)
            if (py - top) % 2 == 0:
                c = mix(c, (150, 230, 120), .15)
        if py < GROUND - 1 and (any(fir(px, py, fx, ft) for fx, ft, *_ in FIRS) or fir(px, py, 13, 0, 1)):
            wave = max(0.0, math.sin(px * .7 - a * (5 + 7 * gust) + py * .3)) ** 4  # wind light on the crowns
            c = mix(c, (190, 255, 150), wave * (.22 + .25 * gust))
        if (px, py) in bd:
            c = (40, 30, 60)                                                       # birds in front of the trees (owner)
        if (px, py) in sq:
            c = sq[(px, py)]
        wgt = max(0.0, 1 - abs(px - bx)) * max(0.0, 1 - abs(py - by))            # butterfly, bilinear
        if wgt > 0:
            c = mix(c, (255, 245, 150) if (k // 2) % 2 else (255, 255, 230), wgt)
        return c
    return s


def ov_birds(direction):
    """Pair of birds across the sky, 10 s: crisp flapping "v" on whole pixels."""
    out = []
    for k in range(100):
        tt = k / 10
        step = int(tt / 0.3)
        px_ = set()
        for off, dy in ((0, 0), (-3, 1)):
            x = -2 + step // 2 + off
            if direction < 0:
                x = W - 1 - x
            y = (2 if direction > 0 else 1) + dy
            wy = y - 1 if step % 2 == 0 else y
            px_ |= {(x, y), (x - 1, wy), (x + 1, wy)}
        out.append(render_overlay(lambda x, y, s_=px_: ((40, 30, 60), 1.0) if (round(x), round(y)) in s_ else None))
    return out


def ov_squirrel():
    out = []
    for k in range(45):
        global SQUIRREL_T0
        sq = squirrel(SQUIRREL_T0 + k / 10)
        out.append(render_overlay(lambda x, y, s_=sq: (s_[(round(x), round(y))], 1.0)
                                  if (round(x), round(y)) in s_ else None))
    return out


def ov_butterfly():
    out = []
    for k in range(80):
        bx, by = butterfly(k / 10)
        col = (255, 245, 150) if (k // 2) % 2 else (255, 255, 230)

        def smp(x, y, bx=bx, by=by, col=col):
            px, py = round(x), round(y)
            w_ = max(0.0, 1 - abs(px - bx)) * max(0.0, 1 - abs(py - by))
            return (col, w_) if w_ > 0 else None
        out.append(render_overlay(smp))
    return out


def tree_px(px, py):
    return (any(fir(px, py, fx, ft) for fx, ft, *_ in FIRS) or fir(px, py, 13, 0, 1)
            or (px, py) in TRUNKS or (px, py) == (0, 6))


sky_px = lambda px, py: py < 6 and not tree_px(px, py)   # clouds only over open sky (over the sun too)


def squirrel_run(direction, stop=False):
    """Squirrel along the grass, 1 px per 0.25 s, the tail bobbing up and down behind it;
    stop = in the middle it sits 2 s flicking the tail, then runs on. A clip (2026-11-18):
    body + tail sprite, 2 tail phases, whole-pixel steps; mirrored when running left."""
    tail_c = led_hex((180, 80, 20))
    body = {(1, 1): led_hex(SQUIRREL_C)}
    phases = [{**body, (0, 0): tail_c}, {**body, (0, 1): tail_c}]   # tail up / down
    x0, x1 = (-1, W + 1) if direction > 0 else (W, -2)                           # body column
    left = (lambda x: x - 1) if direction > 0 else (lambda x: x)
    pts, t = [(0, left(x0), GROUND - 1)], 0
    if stop:
        t = (7 - x0) * 250
        pts += [(t, left(7), GROUND - 1), (t + 2000, left(7), GROUND - 1)]
        t += 2000
        x0 = 7
    pts.append((t + abs(x1 - x0) * 250, left(x1), GROUND - 1))
    return ClipSpec(2, 2, phases, pts, phase_ms=200, snap=True, flip=direction < 0)


def butterfly_path(fx, fy, n):
    return [dot(*(lambda t: (fx(t), fy(t)))(k / 10), (255, 245, 150) if (k // 2) % 2 else (255, 255, 230))
            for k in range(n)]


A = Anim()
A.front_of = lambda px, py: not sky_px(px, py)   # 2026-11-18: front plane instead of masks
A.seg("calm", A.add([render(scene(k), screen=True, ss=1) for k in range(F)]), "calm:3 windy:1", when="!weather>=4")
A.seg("windy", A.add([render(scene(k, windy=True), screen=True, ss=1) for k in range(F)]), "calm")
random_crossings(A, "clouds-a", {
    "big": cloud_cross(0.3, 2.4, .8, 1, 40), "mid": cloud_cross(1.6, 1.8, .6, 1, 30)},
    pause=(2000, 12000), count="clouds,all", when="!time=night")
random_crossings(A, "clouds-b", {
    "high": cloud_cross(0.0, 2.0, .7, 1, 45), "small": cloud_cross(1.0, 1.3, .5, 1, 22)},
    pause=(6000, 20000), count="clouds,all", when="!time=night")
sc.overcast(A)   # rain clouds by the weather, in front of the moon, behind the trees
A.front()   # trees / houses / hills: in front of the clouds, behind birds and animals (layer order)
# birds in front of the trees (owner); two independent layers, mixed kinds and shades
from ledlib import bird_mix  # noqa: E402  (2026-11-18: random kinds, own wing beats)
random_crossings(A, "birds-a", bird_mix((1, 2), 12, seed=6), pause=(8000, 25000), count="birds,all", when=sc.OUTDOORS)
random_crossings(A, "birds-b", bird_mix((0, 3, 4), 12, seed=7), pause=(12000, 35000), count="birds,all", when=sc.OUTDOORS)
A.layer("squirrel", when=sc.OUTDOORS)
A.seg("squirrel-none", A.add([EMPTY], "--- hold 25000±15000 fade 0"),
      "squirrel-none:1 squirrel-lr:1 squirrel-rl:1 squirrel-stop:1")
A.seg("squirrel-lr", A.add(squirrel_run(1), "--- fade 0"), "squirrel-none", count="animals,all")
A.seg("squirrel-rl", A.add(squirrel_run(-1), "--- fade 0"), "squirrel-none", count="animals,all")
A.seg("squirrel-stop", A.add(squirrel_run(1, stop=True), "--- fade 0"), "squirrel-none", count="animals,all")
A.layer("butterfly", when=sc.OUTDOORS)
A.seg("butterfly-none", A.add([EMPTY], "--- hold 12000±8000 fade 800"),
      "butterfly-none:1 butterfly-a:2 butterfly-b:1")
# butterflies: clips (2026-11-18), the same paths as before: sums of sines
A.seg("butterfly-a", butterfly_clip(4, 8.0, [("x", .9, 6), ("x", .1, 1.2), ("y", .5, 4), ("y", .2, 1.5)], 8),
      "butterfly-none", count="animals,all")
A.seg("butterfly-b", butterfly_clip(8.5, 8.0, [("x", .7, 5), ("y", .5, 3)], 6), "butterfly-none", count="animals,all")
# counters (owner 2026-11-18): how many of these may be on screen at once
A.counter("clouds", 2, 2, when="weather>=2")
A.counter("clouds", 0, 1)
A.counter("birds", 0, 1)
A.counter("animals", 0, 1)
A.counter("all", 1, 3)
# values (2026-11-18): time of day over the scene, rain / storm / snow
sc.tint(A, lit=())
sc.precip(A)
A.write("forest", "forest: blue sky with the sun, three pixel spruces, a big one on the right cut off by the edge, grass;\n"
        "base: calm / windy (segments); layers: 2 cloud layers (only over the sky), 2 bird layers\n"
        "(in front of the spruces), squirrel (3 variants), butterfly (2 spots) - all random and independent")
