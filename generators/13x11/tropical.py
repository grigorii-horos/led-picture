#!/usr/bin/env python3
"""Tropical island at sunset: purple-pink-orange sky, low sun with a ripple path on a
turquoise sea, yellow beach running diagonally, waves wash up the sand and leave it wet,
a dark palm silhouette on the left (green on pink read badly, owner) sways its frond
tips by whole pixels, pink clouds drift.
Layers (2026-11-17): two pink cloud layers (sky only), a sailboat far on the horizon now
and then, gulls - random and independent.
600 frames x 100 ms (60 s loop), seamless."""
import sys
from pathlib import Path as _P
sys.path.insert(0, str(_P(__file__).resolve().parents[2] / "tools" / "lib"))
import math
from ledlib import W, H, mix, smooth, render, write, Anim, sprite, birds, cloud_cross, random_crossings, ClipSpec, led_hex

F = 600
T = F / 10
HORIZON = 4.5
SUN = (9, 3.4)
# on the pixel grid; every step shares an edge (diagonal steps read as separate pieces, owner)
TRUNK = [(1, 10), (1, 9), (1, 8), (2, 8), (2, 7), (2, 6), (3, 6), (3, 5), (3, 4), (4, 4)]
CROWN = (4, 3)
# fronds as pixel chains from the crown outwards; the last two pixels of each sway
FRONDS = [[(3, 3), (2, 3), (1, 3), (1, 4), (0, 5)],
          [(3, 2), (2, 2), (2, 1), (1, 1)],
          [(4, 2), (4, 1), (5, 0)],
          [(5, 2), (6, 2), (6, 1), (7, 1)],
          [(5, 3), (6, 3), (7, 3), (7, 4), (8, 5)]]
TRUNK_C = (70, 35, 10)
FROND_C = (15, 60, 20)


def shore(x):
    """Dry-sand line: the beach rises to the left, where the palm stands."""
    return 7.3 + 0.17 * x


def run(t):
    """How far the wash reaches up the sand, px: a 6 s wave, quick in, slow out,
    every wave a bit different (10 waves per loop, so the loop is seamless)."""
    n, f = divmod(t / 6, 1)
    amp = 0.9 + 0.35 * math.sin(n * 2.1)
    return amp * (smooth(f / .3) if f < .3 else 1 - smooth((f - .3) / .7))


def scene(k):
    t = k / F * T
    a = 2 * math.pi * k / F
    sway = .35 * math.sin(a * 15) + .15 * math.sin(a * 37 + 1)      # 4 s and ~1.6 s periods
    r_now = run(t)
    wet = max(run(t - d) * (1 - d / 4) for d in (0, .5, 1, 1.5, 2, 2.5, 3, 3.5))   # dries in ~4 s
    sh_ = 1 if sway > .25 else -1 if sway < -.3 else 0                # crisp: whole pixels
    palm = {CROWN} | {(fx + (sh_ if i >= len(ch) - 2 else 0), fy)
                      for ch in FRONDS for i, (fx, fy) in enumerate(ch)}

    def s(x, y):
        px, py = round(x), round(y)
        # sky: purple at the top, pink, orange at the horizon
        if y < HORIZON:
            q = y / HORIZON
            c = mix((120, 40, 210), (255, 70, 190), q / .5) if q < .5 else \
                mix((255, 70, 190), (255, 140, 20), (q - .5) / .5)
            for cx0, cy, w, h, sp in ():                       # clouds are layers now
                cx = (cx0 + k / F * 17 * sp) % 17 - 2
                kk = smooth(1 - math.hypot((x - cx) / w, (y - cy) / h))
                c = mix(c, (255, 160, 215), kk * .8)
            sun = math.exp(-((px - SUN[0]) ** 2 + (py - SUN[1]) ** 2) / (2 * .9 ** 2))
            c = mix(c, (255, 240, 150), sun)
        else:
            d = (y - HORIZON) / 3
            c = mix((0, 170, 175), (40, 225, 200), d)                              # turquoise
            # sun path: ripples drifting towards the viewer
            rip = .5 + .5 * math.sin(py * 2.3 - a * 20 + px * .7)
            wpath = math.exp(-((px - SUN[0]) ** 2) / (2 * (.6 + d * .8) ** 2))
            c = mix(c, (255, 170, 60), wpath * (.35 + .3 * rip))
            sh = shore(x)
            if y > sh:                                                             # beach
                up = y - sh
                sand = mix((255, 225, 90), (250, 205, 80), up / 3)
                if up < wet:
                    sand = mix(sand, (190, 120, 40), .55)                          # wet sand
                c = sand
                if up < r_now:                                                     # wash
                    c = mix((40, 225, 200), (150, 240, 220), up / max(r_now, .1))
                    if up > r_now - .6:
                        c = mix(c, (255, 235, 200), .7)                            # foam edge
        # palm silhouette on the pixel grid
        if (px, py) in palm:
            c = FROND_C
        if (px, py) in TRUNK:
            c = TRUNK_C
        return c
    return s


PALM_ALL = {CROWN} | set(TRUNK) | {(fx + d, fy) for ch in FRONDS for fx, fy in ch for d in (-1, 0, 1)}
sky_px = lambda px, py: py < HORIZON and (px, py) not in PALM_ALL


def sail(direction, secs=45):
    """A small sailboat far away on the horizon: dark hull row 5, light sail row 4. A clip
    (2026-11-18), whole-pixel steps; its layer is behind the palm (layer order)."""
    hull, sl = led_hex((60, 30, 40)), led_hex((255, 230, 200))
    px = {(0, 1): hull, (1, 1): hull, (0, 0): sl}
    x0, x1 = (-2, W + 1) if direction > 0 else (W + 1, -2)
    return ClipSpec(2, 2, [px], [(0, x0, 4), (secs * 1000, x1, 4)], snap=True)


A = Anim()
A.front_of = lambda px, py: (px, py) in PALM_ALL   # 2026-11-18: the palm stands in front (clouds stay above the sea)
A.seg("island", A.add([render(scene(k), screen=True, ss=1) for k in range(F)]))
random_crossings(A, "clouds-a", {"long": cloud_cross(1.2, 2.4, .5, 1, 40, (255, 160, 215)),
                                 "short": cloud_cross(2.3, 1.8, .45, 1, 28, (255, 160, 215))},
                 pause=(2000, 10000), count="clouds,all")
random_crossings(A, "clouds-b", {"high": cloud_cross(0.6, 2.8, .55, 1, 50, (255, 180, 225))},
                 pause=(8000, 25000), count="clouds,all")
random_crossings(A, "sail", {"lr": sail(1), "rl": sail(-1, 55)}, pause=(20000, 60000), count="all")
A.front()   # trees / houses / hills: in front of the clouds, behind birds and animals (layer order)
from ledlib import bird_mix  # noqa: E402  (2026-11-18: random kinds, own wing beats)
random_crossings(A, "gulls", bird_mix((0, 1, 2), 12, kinds=("gull", "single", "pair", "big", "flock"), col=(20, 18, 24), dark=True, seed=17), pause=(10000, 30000), count="all")
# counters (owner 2026-11-18): how many of these may be on screen at once
A.counter("clouds", 1, 2)
A.counter("all", 1, 3)
A.write("tropical", "tropical island at sunset: violet-pink-orange sky, the sun near the horizon with\n"
        "a path on the turquoise sea, yellow beach, waves wet the sand, a palm sways; layers: pink\n"
        "clouds, a sailboat on the horizon, seagulls - random")
