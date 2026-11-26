#!/usr/bin/env python3
"""Campfire at dusk, seen close up (remake): a dark blue sky over a green field; a tall
flame flickers from crossed logs with glowing embers, sparks fly up, a soft smoke column
rises and drifts to the side, the first stars twinkle. Sparks are layers (2026-11-17):
two layers of single sparks after short random pauses, now and then a sheaf. Tried and rejected (owner):
silhouettes of a fir and a tent cut by the edges, a violet sky with an orange sunset band.
600 frames x 100 ms (60 s loop), seamless."""
import sys
from pathlib import Path as _P
sys.path.insert(0, str(_P(__file__).resolve().parents[2] / "tools" / "lib"))
import math
from ledlib import W, H, mix, smooth, render, render_overlay, write, Anim, random_crossings, ClipSpec, sprite_px

F = 600
T = F / 10
FX = 6.0                                    # fire axis
BASE = 8.0                                  # flame base (top of the logs); bottom row stays green (owner)
GROUND = 8                                  # logs on rows 8-9
# first stars of the dusk (owner), away from the flame and the smoke: pixel -> (twinkles
# per loop, phase)
STARS = {(1, 1): (11, 0), (4, 0): (17, 2), (3, 3): (13, 4), (12, 2): (19, 1), (11, 5): (14, 3)}
FIELD = 7.5                                 # horizon: green field below


def flame_top(x, a):
    """Top of the flame (y) over column x; integer harmonics of the loop -> seamless."""
    h = 5.4 * math.exp(-((x - FX) / 2.1) ** 2)                # a bit lower (owner)
    h *= (1 + .16 * math.sin(a * 37 + x * 1.3) + .12 * math.sin(a * 53 - x * .9)
          + .08 * math.sin(a * 90 + x * 2.1) + .06 * math.sin(a * 121 - x * 1.7))
    return BASE - h


# sparks: (period s, phase, x drift, start x offset)
SPARKS = [(3.0, .00, .8, -.4), (4.0, .35, -.6, .3), (5.0, .70, 1.2, .0), (3.0, .55, -1.0, .5),
          (4.0, .10, .5, -.8), (6.0, .45, -.3, .9), (5.0, .85, .9, -.2), (2.5, .25, -.7, .1)]


def sparks(t):
    out = []
    for per, ph, dx, x0 in SPARKS:
        u = (t / per + ph) % 1
        y = 5.3 - u * 6.3                                     # from inside the flame up and out
        x = FX + x0 + dx * u + .3 * math.sin(u * 9 + ph * 20)
        out.append((x, y, (1 - u) ** .7))
    return out


def scene(k):
    p = k / F
    t = p * T
    a = 2 * math.pi * p
    glow = .85 + .1 * math.sin(a * 37) + .05 * math.sin(a * 90 + 1)
    sp = []                                              # sparks are layers now

    def s(x, y):
        px, py = round(x), round(y)
        # twilight: blue on top, violet low down
        c = mix((8, 22, 100), (20, 50, 135), y / 7.5)                              # dark blue sky, darker (owner)
        if (px, py) in STARS:                                                      # first stars, twinkling
            n, ph = STARS[(px, py)]
            c = mix(c, (255, 240, 200), .5 + .07 * math.sin(a * n + ph))         # faint twinkle (owner)
        # smoke: soft column over the fire, widening and drifting right as it rises
        if y < 6:
            hgt = 6 - y
            sx = FX + .6 * hgt + .5 * math.sin(y * 1.1 - a * 9)            # leans to the side (owner)
            wid = .8 + .35 * hgt
            dens = math.exp(-((x - sx) / wid) ** 2) * (.6 + .4 * math.sin(y * 1.7 + a * 14)) * min(1, hgt / 2)
            c = mix(c, (150, 140, 160), .45 * dens)
        if y >= FIELD:
            c = mix((22, 85, 20), (14, 65, 14), (y - FIELD) / 3)                   # green field, darker (owner)
        # warm halo of the fire on everything
        d = math.hypot(x - FX, (y - 7) * 1.1)
        c = mix(c, (255, 120, 30), glow * max(0, 1 - d / 5) ** 2 * .35)
        # flame
        top = flame_top(x, a)
        if top < y <= BASE:
            kk = (BASE - y) / max(.1, BASE - top)                                  # 0 base .. 1 tip
            f = mix((255, 245, 170), (255, 170, 20), kk * 1.6)
            f = mix(f, (255, 70, 0), max(0, kk - .45) * 2)
            f = mix(f, (200, 20, 0), max(0, kk - .8) * 4)
            c = mix(c, f, min(1, (y - top) * 2.5))                                 # soft tip
        # logs: two crossed, with embers
        if GROUND <= py <= GROUND + 1 and 3 <= px <= 9:
            if abs(py - 8.5 - (px - 6) * .2) < .6 or abs(py - 8.5 + (px - 6) * .2) < .6:
                c = (95, 45, 20)
                ember = max(0.0, math.sin(px * 2.3 + py * 1.7 + a * 23)) ** 3
                c = mix(c, (255, 90, 10), ember * .8 * glow)
        # sparks, bilinear
        for sx_, sy_, al in sp:
            w_ = max(0.0, 1 - abs(px - sx_)) * max(0.0, 1 - abs(py - sy_)) * al
            if w_ > 0:
                c = mix(c, (255, 200, 80), w_)
        return c
    return s


def spark_frames(group, secs):
    """A spark flight (or a sheaf): group = [(x drift, start x offset, delay s, sway phase)];
    each rises from inside the flame and fades out, bilinear. 100 ms frames."""
    out = []
    for k in range(int(secs * 10)):
        t = k / 10
        pts = []
        for dx, x0, dl, ph in group:
            u = (t - dl) / (secs - dl) if secs > dl else 1
            if 0 <= u < 1:
                pts.append((FX + x0 + dx * u + .3 * math.sin(u * 9 + ph), 5.3 - u * 6.3, (1 - u) ** .7))

        def smp(sx, sy, pts=pts):
            px, py = round(sx), round(sy)
            best = None
            for x, y, al in pts:
                w = max(0.0, 1 - abs(px - x)) * max(0.0, 1 - abs(py - y)) * al
                if w > 0 and (best is None or w > best[1]):
                    best = ((255, 200, 80), w)
            return best
        out.append(render_overlay(smp, floor=0))
    return out


def spark_clip(dx, x0, secs, ph):
    """One spark: rises from inside the flame with a sway and fades out. A clip (2026-11-18)."""
    px = sprite_px(lambda x, y: ((255, 200, 80), 1.0) if abs(x) < .5 and abs(y) < .5 else None, 1, 1, floor=0)
    import math as _m
    return ClipSpec(1, 1, [px], [(0, FX + x0, 5.3), (int(secs * 1000), FX + x0 + dx, -1.0)],
                    wobble=[("x", .3, int(secs * 1000 * 2 * _m.pi / 9), (ph / (2 * _m.pi)) % 1)],
                    snap=True, fade=(300, int(secs * 1000)))   # whole pixels (owner 2026-11-21); in: out of the flame, not popping up


A = Anim()
A.seg("fire", A.add([render(scene(k), screen=True, ss=1) for k in range(F)]))
# single sparks: two layers, each picks one of five flights after a short random pause
singles = [(.8, -.4, 3.0, 0), (-.6, .3, 4.0, 7), (1.2, .0, 5.0, 14), (-1.0, .5, 3.0, 11), (.5, -.8, 4.0, 2)]
for li, sl in enumerate((singles, singles[::-1])):
    random_crossings(A, f"sparks-{li + 1}", {f"s{j}": spark_clip(dx, x0, sec, ph)
                                             for j, (dx, x0, sec, ph) in enumerate(sl)}, pause=(300, 2500), count="sparks")
# now and then a log shifts and a sheaf of sparks flies up
burst = [(.9, -.5, 0, 0), (-.7, .4, .2, 5), (1.4, .1, .3, 9), (-1.2, .6, .1, 13), (.4, -.9, .5, 3),
         (-.3, .2, .4, 17), (1.0, .7, .6, 21)]
random_crossings(A, "sheaf", {"a": spark_frames(burst, 4.5), "b": spark_frames([(-a, -b, c, d) for a, b, c, d in burst], 4.0)},
                 pause=(15000, 40000), count="sparks")
# counters (owner 2026-11-18): how many of these may be on screen at once
A.counter("sparks", 1, 2)
A.write("campfire", "campfire at dusk, close up: dark blue sky with the first stars, green field, tall\n"
        "flame, smoke drifts sideways; layers: single sparks (2 layers, random), sometimes a burst of sparks")
