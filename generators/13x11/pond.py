#!/usr/bin/env python3
"""Summer pond: blue sky with drifting clouds, a green treeline on the far bank, a blue
turquoise pond between green banks (no reflections), three
water lilies (yellow flower + green pad), glints of small waves, reeds with brown cattails at the sides, and a
red dragonfly that hovers and darts around.
Layers (2026-11-17): base = the pond (60 s loop); two cloud layers (open sky only)
and a bird layer, all random; layer "dragonfly" = a graph of four
hover points with darts between any two of them, sometimes it flies away and comes back
from the other side - no fixed route any more."""
import sys
from pathlib import Path as _P
sys.path.insert(0, str(_P(__file__).resolve().parents[2] / "tools" / "lib"))
import math
from ledlib import W, H, mix, smooth, render, render_overlay, write, Anim, EMPTY, birds, cloud_cross, random_crossings, ClipSpec, led_hex
import scenery as sc  # noqa: E402  (2026-11-18: values - time of day, weather)

F = 600
T = F / 10
LILIES = {(3, 8): (255, 210, 0), (7, 6): (255, 230, 60), (9, 8): (255, 210, 0)}
PADS = {(4, 8), (6, 6), (8, 8)}
PAD_C = (20, 140, 20)
REEDS = {(0, 6), (0, 7), (0, 8), (0, 9), (12, 7), (12, 8), (12, 9)}
CATTAILS = {(0, 5), (12, 6)}
REED_C, CATTAIL_C = (30, 120, 30), (120, 55, 15)
# dragonfly waypoints (x, y, hover s); darts between them at ~2 px/s (0.3 px per frame at the peak), stays off the reeds
# (kept below the clouds: a red dragonfly over a cloud made it look reddish)
WAY = [(9.5, 3.1, 3.0), (6.0, 3.3, 2.5), (4.0, 5.6, 3.0), (8.0, 6.6, 2.0), (10.0, 4.0, 3.0),
       (3.0, 3.1, 2.5), (5.6, 4.8, 2.0)]
DART_V = 2.0
DF_HEAD, DF_TAIL = (240, 30, 20), (170, 25, 10)


def pond(x, y):
    return y >= 4.5 and ((x - 6.3) / 5.8) ** 2 + ((y - 7.2) / 2.7) ** 2 <= 1


def treeline(x):
    # higher than before: dips down to row 4 showed sky right above the pond and read as
    # a river running into the distance (owner)
    return 2.8 + .4 * math.sin(x * 1.3 + .5) + .2 * math.sin(x * 2.9)


def build_track():
    legs, total = [], 0.0
    for i, (x, y, hold) in enumerate(WAY):
        nx, ny, _ = WAY[(i + 1) % len(WAY)]
        move = math.hypot(nx - x, ny - y) / DART_V + .3
        legs.append((x, y, hold, nx, ny, move))
        total += hold + move
    k = T / total                                                      # stretch holds to 60 s
    return [(x, y, hold * k + move * (k - 1), nx, ny, move) for x, y, hold, nx, ny, move in legs]


TRACK = build_track()


def dragonfly(t):
    """(x, y, facing) at time t: hover with a small wobble, then a quick eased dart."""
    face = 1
    for x, y, hold, nx, ny, move in TRACK:
        if t < hold:
            return x + .12 * math.sin(t * 5), y + .1 * math.sin(t * 3.7), face_of(x, y)
        t -= hold
        if t < move:
            u = smooth(t / move)
            return x + (nx - x) * u, y + (ny - y) * u, 1 if nx >= x else -1
        t -= move
    x, y = TRACK[0][:2]
    return x, y, face


def face_of(x, y):
    """Facing while hovering = direction of the dart that brought it here."""
    for i, (wx, wy, *_r) in enumerate(TRACK):
        if (wx, wy) == (x, y):
            px_ = TRACK[i - 1][0]
            return 1 if x >= px_ else -1
    return 1


def sky(x, y, p):
    c = mix((40, 130, 255), (160, 215, 255), max(0.0, y) / 4)
    return c                                             # clouds are layers now


def upper(x, y, p):
    """Above the pond: sky with clouds, the treeline on the far bank."""
    if y < treeline(x):
        return sky(x, y, p)
    return mix((40, 175, 35), (20, 135, 25), (y - treeline(x)) / 1.5)


def scene(k):
    p = k / F
    t = p * T
    a = 2 * math.pi * p
    body = []                                            # the dragonfly is a layer now

    def s(x, y):
        px, py = round(x), round(y)
        if pond(px, py):                 # by the pixel centre: a crisp shore (owner 2026-11-21: was blurred)
            # plain turquoise (as tropical), no reflections: sky-blue water read as sky,
            # mirrored trees made the far half look like grass (owner); glints instead
            c = mix((0, 170, 175), (40, 225, 200), (y - 5) / 4)
            # glints of small waves: each water pixel flashes briefly now and then
            # (own whole number of flashes per loop, so the loop stays seamless)
            hsh = (px * 37 + py * 101) % 23
            g = max(0.0, math.sin(a * (6 + hsh % 5) + hsh * 1.7)) ** 14
            c = mix(c, (225, 255, 245), .65 * g)
            if (px, py) in LILIES:
                c = LILIES[(px, py)]
            elif (px, py) in PADS:
                c = PAD_C
        elif py < 5:
            c = upper(x, y, p)
        else:
            c = mix((100, 225, 30), (60, 195, 25), (y - 5) / 5)              # banks, bright
        if (px, py) in REEDS:
            c = REED_C
        if (px, py) in CATTAILS:
            c = CATTAIL_C
        for bx, by, col in body:                                              # bilinear
            wgt = max(0.0, 1 - abs(px - bx)) * max(0.0, 1 - abs(py - by))
            if wgt > 0:
                c = mix(c, col, wgt)
        return c
    return s


# ---- dragonfly layer: a graph of hover points; darts between any two, sometimes away
POINTS = {"a": (9.5, 3.1, -1), "b": (6.0, 3.3, 1), "c": (4.0, 5.6, 1), "d": (8.0, 6.6, -1)}   # x, y, facing


def df_frame(x, y, face):
    """Head + tail, bilinear by pixel centres."""
    parts = [(x, y, DF_HEAD), (x - face, y, DF_TAIL)]

    def s(sx, sy):
        px, py = round(sx), round(sy)
        best = None
        for bx, by, col in parts:
            w = max(0.0, 1 - abs(px - bx)) * max(0.0, 1 - abs(py - by))
            if w > 0 and (best is None or w > best[1]):
                best = (col, w)
        return best
    return render_overlay(s)


# the dragonfly as clips (2026-11-18; was a frame per 100 ms): head + tail sprite, bilinear,
# mirrored when it faces left; the same hovers and eased darts as before
DF = [{(0, 0): led_hex(DF_TAIL), (1, 0): led_hex(DF_HEAD)}]


def _left(x, face):
    return x - 1 if face > 0 else x                    # head at x, the tail behind it


def hover(x, y, face, n=20):
    """2 s of hovering with a small wobble; starts and ends on the point (loops cleanly)."""
    return ClipSpec(2, 1, DF, [(0, _left(x, face), y), (n * 100, _left(x, face), y)],
                    wobble=[("x", .12, n * 50, 0), ("y", .1, n * 100, 0)], snap=True, flip=face < 0)


def dart(x0, y0, x1, y1, face_end):
    """Eased flight at about 2 px/s."""
    n = max(4, int(math.hypot(x1 - x0, y1 - y0) / DART_V * 10 + 3))
    face = 1 if x1 >= x0 else -1
    return ClipSpec(2, 1, DF, [(0, _left(x0, face), y0), (n * 100, _left(x1, face), y1)], inout=True, snap=True, flip=face < 0)


A = Anim()
sky_px = lambda px, py: py < treeline(px) - .3      # clouds only over open sky
A.front_of = lambda px, py: not sky_px(px, py)   # 2026-11-18: front plane instead of masks
A.seg("pond", A.add([render(scene(k), screen=True, ss=1) for k in range(F)]))
# clouds, mixed (owner): big ones high up, cut by the top edge; smaller ones lower,
# fully in view - now three independent layers
random_crossings(A, "clouds-big", {
    "a": cloud_cross(0.0, 3.0, 1.3, 1, 45), "b": cloud_cross(0.2, 2.4, 1.0, 1, 40)},
    pause=(1000, 9000), count="clouds,all", when="!time=night")
random_crossings(A, "clouds-mid", {
    "a": cloud_cross(1.9, 2.2, .7, 1, 32), "b": cloud_cross(1.5, 1.8, .6, 1, 28),
    "small": cloud_cross(1.3, 1.4, .55, 1, 20)},
    pause=(4000, 15000), count="clouds,all", when="!time=night")
sc.overcast(A)   # rain clouds by the weather, in front of the moon, behind the trees
A.front()   # trees / houses / hills: in front of the clouds, behind birds and animals (layer order)
from ledlib import bird_mix  # noqa: E402  (2026-11-18: random kinds, own wing beats)
random_crossings(A, "birds", bird_mix((0, 1), 12, seed=19), pause=(8000, 25000), count="all", when=sc.OUTDOORS)
A.layer("dragonfly", when=sc.OUTDOORS)
names = list(POINTS)
for n_ in names:
    x, y, f = POINTS[n_]
    nxt = [f"hover-{n_}:3"] + [f"{n_}-{m}:1" for m in names if m != n_] + (["away-out:1"] if n_ == "a" else [])
    A.seg(f"hover-{n_}", A.add(hover(x, y, f)), " ".join(nxt), count="all")
for n_ in names:
    for m in names:
        if m != n_:
            x0, y0, _ = POINTS[n_]
            x1, y1, f1 = POINTS[m]
            A.seg(f"{n_}-{m}", A.add(dart(x0, y0, x1, y1, f1)), f"hover-{m}", count="all")
xa, ya, _ = POINTS["a"]
xc, yc, fc = POINTS["c"]
A.seg("away-out", A.add(dart(xa, ya, 15, 1.5, 1)), "away", count="all")              # off to the top right
A.seg("away", A.add([EMPTY], "--- hold 12000±8000 fade 0"), "away-in")   # gone for a while
A.seg("away-in", A.add(dart(-3, 2.5, xc, yc, fc)), "hover-c", count="all")           # back from the left, above the cattail
# counters (owner 2026-11-18): how many of these may be on screen at once
A.counter("clouds", 2, 2, when="weather>=2")
A.counter("clouds", 1, 2)
A.counter("all", 1, 4)
# values (2026-11-18): time of day over the scene, rain / storm / snow
sc.tint(A, lit=())
sc.precip(A)
A.write("pond", "summer by the pond: blue sky with clouds, trees on the far bank, a turquoise pond\n"
        "with glints, yellow water lilies, reeds; layer: a red dragonfly hovers at one of 4 points,\n"
        "flies between them, sometimes flies away and comes back")
