#!/usr/bin/env python3
"""Sea at sunset: waves, sun path, drifting clouds; a ship crosses now and then.
Layers (2026-11-17): the ship is a layer (the sea keeps moving under it, both ways, random
pauses; no intro any more), gulls on another layer."""
import sys
from pathlib import Path as _P
sys.path.insert(0, str(_P(__file__).resolve().parents[2] / "tools" / "lib"))
import math
from ledlib import W, H, mix, render, write, ClipSpec, sprite_px

# 3x more keyframes with short fades: with few frames the cross-fade between distant
# keyframes looked like 'moves, stops, moves' (owner 2026-11-17)
L, SHIP = 120, 180        # loop 120 x 100 ms = 12 s, ship 180 x 133 ms = 24 s
HZ = 6.0                  # horizon


def scene(p, ship_x=None):
    """horizon on the pixel grid: sky rows 0-5, sea rows 6-9, sand row 10.
    Every time function is periodic in p (one 12 s loop = p 0..1)."""
    a = 2 * math.pi * p
    # lighthouse: the first version's beam sweeps across the scene (rot, 2 turns per
    # loop, visible while sin(rot) < 0.3); when it turns towards the viewer (hidden
    # part, sin(rot) -> 1) the lamp flashes - soft and long, a sharp one flickered
    rot = a * 2
    flash = max(0.0, math.sin(rot)) ** 6

    def sweep(x, y, power):
        if math.sin(rot) >= 0.3:
            return 0.0
        k = max(0.0, math.cos(math.atan2(y - 5, x - 1) - rot)) ** power
        return k * max(0, 1 - math.hypot(x - 1, y - 5) / 11)
    breathe = 0.5 + 0.5 * math.sin(a)                      # sunset warmth breathes

    def s(x, y):
        if y < HZ - 0.5:
            t = max(0.0, y / HZ)
            c = mix((70, 55, 160), (255, 145, 75), t ** 1.8)    # owner 2026-11-19: ^1.25 too wide a red band, ^2.6 too narrow
            c = mix(c, (255, 160, 90), breathe * .15 * t)
            # clouds with volume: dark belly, lit rim towards the sun
            for cx0, cy, w, h, dark in ((3, 1.3, 2.6, .85, .6), (9.5, 2.5, 2.1, .7, .5), (6, .4, 1.6, .5, .4)):
                cx = (cx0 + p * 13) % 15 - 1
                d = math.hypot((x - cx) / w, (y - cy) / h)
                k = smooth(max(0, 1 - d))
                c = mix(c, (100, 55, 105), k * dark)
                rim = smooth(max(0, 1 - abs(d - .75) / .25)) * max(0, y - cy + .3)
                c = mix(c, (255, 170, 120), rim * .45)
            sx, sy = round(x), round(y)
            sun = math.exp(-((sx - 7) ** 2 + (sy - 5) ** 2) / (2 * 0.8 ** 2))   # sigma 0.8 (owner): neighbours ~46 %, diagonals ~21 %
            c = mix(c, (255, 240, 170), sun)
            glow = max(0, 1 - math.hypot(x - 7, (y - 5) * 1.3) / 4) ** 2
            c = mix(c, (255, 200, 110), glow * (.2 + .06 * breathe))
            c = mix(c, (255, 240, 180), sweep(x, y, 18) * .5)
        elif y < 9.5:
            dpt = (y - HZ + .5) / 4                         # 0 at the horizon .. 1 at the shore
            c = mix((45, 95, 205), (12, 45, 150), dpt)
            f = 1.4 + dpt * 1.6                             # waves get denser towards the shore
            w1 = math.sin(a * 3 - y * f * 1.2 + .5 * math.sin(x * .6 + a))
            w2 = math.sin(a * 2 - y * f * .8 + x * .55)
            w3 = math.sin(-a * 4 - y * f * 1.6 - x * .9)
            wave = (w1 * .55 + w2 * .3 + w3 * .15)
            c = mix(c, (130, 185, 255), smooth(wave * 1.4) * (.35 + dpt * .2))   # crests
            c = mix(c, (5, 25, 100), smooth(-wave * 1.4) * .35)                  # troughs
            rx, ry = round(x), round(y)
            band = math.exp(-((rx - 7) ** 2) / (2 * (0.55 + (ry - 6) * .15) ** 2))
            shimmer = 0.75 + 0.35 * math.sin(ry * 2.4 - a * 4)
            glint = math.exp(-((ry - 6 - ((p * 4) % 1) * 4) ** 2) / 0.5) * .35
            c = mix(c, (255, 200, 80), band * (0.6 - (ry - 6) * .08) * (shimmer + glint))
            c = mix(c, (255, 230, 170), sweep(x, y, 24) * .25 * (1 - dpt))
        else:
            c = (230, 190, 110)
        # surf: two foam lines alternate, wet sand behind them dries out
        if y > 8.7:
            for ph in (0, math.pi):
                rise = 0.5 + 0.5 * math.sin(a * 2 + ph)
                fy = 9.4 + 0.75 * rise
                if abs(y - fy) < .4 + .1 * math.sin(x * 1.3 + a * 2):
                    c = mix(c, (250, 248, 240), .75 * (0.6 + 0.4 * rise))
            if y > 9.5:
                wet = 0.5 + 0.5 * math.sin(a * 2 - .9)
                c = mix(c, (170, 130, 80), wet * .4)
        # lighthouse on a rock, left, whole pixels (x = 1)
        if y >= 8.5 and x <= 2 and y - 8.5 <= (2 - x) * 1.2 + .6:
            c = (70, 60, 60)
        if 5.5 <= y < 8.5 and abs(x - 1) < .5:
            c = (210, 35, 30) if int(y + .5) % 2 == 0 else (190, 165, 130)
        # lamp: dim amber, bright white-yellow flash with a halo when facing the viewer
        if 4.5 <= y < 5.5 and abs(x - 1) < .5:
            c = mix((210, 150, 60), (255, 250, 210), flash)     # steady lamp, flash towards us
        if not (4.5 <= y < 8.5 and abs(x - 1) < .5):
            lx, ly = round(x), round(y)
            halo = math.exp(-((lx - 1) ** 2 + (ly - 5) ** 2) / (2 * (0.8 + 0.7 * flash) ** 2))
            c = mix(c, (255, 235, 160), halo * (0.25 + 0.4 * flash))
        if ship_x is not None:
            bx = ship_x
            if HZ - 0.5 <= y <= HZ + 0.4 and -0.5 <= x - bx <= 2.0:
                c = (25, 15, 20)
            if HZ - 2.5 <= y < HZ - 0.5 and 0 <= x - bx + 0.5 <= (y - (HZ - 2.5)) * 0.75 + 0.5:
                c = (245, 240, 230)
        return c
    return s

from ledlib import smooth  # noqa: E402

from ledlib import render_overlay, Anim, EMPTY, birds, random_crossings  # noqa: E402


def ship_frames(direction, n=SHIP):
    """The sailboat alone on its layer (the sea keeps moving under it): dark hull, light
    sail, edge coverage from 32 horizontal subsamples. A clip (2026-11-18): the boat is a
    sprite drawn at bx = 0, the board slides it bilinearly; 24 s across as before."""
    top = HZ - 2                                     # sprite rows: sail, sail, hull

    def smp(x, y):                                   # sprite coords: x = screen x - bx
        y += top
        if HZ - 0.5 <= y <= HZ + 0.4 and -0.5 <= x <= 2.0:
            return ((25, 15, 20), 1.0)
        if direction < 0:
            in_sail = HZ - 2.5 <= y < HZ - 0.5 and 0 <= x + 0.5 <= (y - (HZ - 2.5)) * 0.75 + 0.5
        else:
            in_sail = HZ - 2.5 <= y < HZ - 0.5 and 0 <= 1.5 - x + 0.5 <= (y - (HZ - 2.5)) * 0.75 + 0.5
        return ((245, 240, 230), 1.0) if in_sail else None
    px = sprite_px(smp, 3, 3, floor=0, ssx=32)
    # enters and leaves fully beyond the edges (2026-11-19: it stopped at x 1 / 11 and vanished
    # on the screen, owner); the same speed as before: 13 px per n x 133 ms
    b0, b1 = (W, -3) if direction < 0 else (-3, W)
    return ClipSpec(3, 3, [px], [(0, b0, top), (int(n * 133 * abs(b1 - b0) / 13), b1, top)], snap=True)   # crisp (owner 2026-11-21)


A = Anim("@ease smooth\n@hold 0\n@fade 100\n")
A.seg("sea", A.add([render(scene(k / L), screen=True, ss=1) for k in range(L)]))
A.layer("ship")                     # the sailboat: a random pause, then one way or the other
A.seg("ship-none", A.add([EMPTY], "--- hold 30000±18000 fade 0"), "ship-none:1 ship-rl:2 ship-lr:1")
for name, d in (("ship-rl", -1), ("ship-lr", 1)):
    A.seg(name, ship_frames(d), "ship-none", count="all")
from ledlib import bird_mix  # noqa: E402  (2026-11-18: random kinds, own wing beats)
random_crossings(A, "gulls", bird_mix((0, 1, 2), 12, kinds=("gull", "single", "pair", "big", "flock"), col=(20, 18, 24), dark=True, seed=8), pause=(12000, 35000), count="all")
# counters (owner 2026-11-18): how many of these may be on screen at once
A.counter("all", 1, 2)
A.write("sea-sunset", "sea at sunset: a lighthouse on a rock on the left blinks, surf runs up the sand, blue sea with\n"
        "a sun path, small clouds drift; layers: a sailboat sometimes crosses the horizon in one or\n"
        "the other direction (the sea under it moves), seagulls")
