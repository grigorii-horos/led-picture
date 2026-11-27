#!/usr/bin/env python3
"""Tropical island at sunset (scene v2): purple-pink-orange sky, a low sun with its path on a turquoise sea, a yellow
beach running diagonally, a dark palm silhouette on the left (green on pink read badly, owner). A fixed sunset: the
scene reads no values (as before). The old drawing is kept pixel for pixel; the motion is redone with the scene model:

- the sun's path shimmers pixel by pixel and ripples run down it towards the viewer;
- waves wash up the sand (variable `wash`: a wave every 5.6-6.6 s, now and then a bigger one on top, so each is a
  bit different), the wash with its foam edge is one of six old pictures picked by how far it has run, the sand
  stays wet behind it and dries back over 2.5 s;
- the palm's frond tips lean right or left by whole pixels now and then (variables `lean_r`, `lean_l` by events);
- pink clouds drift over the sky behind the palm (the old two layers and their relatives, one of each layer at a
  time), a small sailboat crosses far on the horizon either way, behind the palm; seagulls (dark) in front of it;
- warmup: the scene starts lived-in.
Inventory and the check against the old scene: tropical.inventory.md."""
import math
import sys
from pathlib import Path as _P
sys.path.insert(0, str(_P(__file__).resolve().parents[2] / "tools" / "lib"))
from ledlib import mix, render, cloud_cross, ClipSpec, led_hex            # noqa: E402
from scene import Scene, Range                                           # noqa: E402
import outdoors as od                                                    # noqa: E402

W, H = 13, 11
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
RUNS = [1.2, 1.0, .8, .6, .4, .2]        # how far the wash has run up the sand, px: one picture each
SHIMMER = [.1, .5, .9]                   # the sun path's ripple, dim .. bright


def shore(x):
    """Dry-sand line: the beach rises to the left, where the palm stands."""
    return 7.3 + 0.17 * x


def picture(rip=.5, run=0.0, wet=0.0, lean=0):
    """the old frame (no clouds, sail, gulls): every sun-path pixel at ripple `rip` 0..1, the wash `run` px up the sand,
    the wet sand `wet` px up, the frond tips shifted by `lean` (-1, 0, 1). Sampled at pixel centres (the old ss=1)."""
    palm = {CROWN} | {(fx + (lean if i >= len(ch) - 2 else 0), fy) for ch in FRONDS for i, (fx, fy) in enumerate(ch)}

    def s(x, y):
        px, py = round(x), round(y)
        if y < HORIZON:
            q = y / HORIZON
            c = mix((120, 40, 210), (255, 70, 190), q / .5) if q < .5 else \
                mix((255, 70, 190), (255, 140, 20), (q - .5) / .5)
            sun = math.exp(-((px - SUN[0]) ** 2 + (py - SUN[1]) ** 2) / (2 * .9 ** 2))
            c = mix(c, (255, 240, 150), sun)
        else:
            d = (y - HORIZON) / 3
            c = mix((0, 170, 175), (40, 225, 200), d)
            wpath = math.exp(-((px - SUN[0]) ** 2) / (2 * (.6 + d * .8) ** 2))
            c = mix(c, (255, 170, 60), wpath * (.35 + .3 * rip))
            sh = shore(x)
            if y > sh:
                up = y - sh
                sand = mix((255, 225, 90), (250, 205, 80), up / 3)
                if up < wet:
                    sand = mix(sand, (190, 120, 40), .55)
                c = sand
                if up < run:
                    c = mix((40, 225, 200), (150, 240, 220), up / max(run, .1))
                    if up > run - .6:
                        c = mix(c, (255, 235, 200), .7)
        if (px, py) in palm:
            c = FROND_C
        if (px, py) in TRUNK:
            c = TRUNK_C
        return c
    return od.frame_px(render(s, screen=True, ss=1))


def beach(x, y):
    return y > shore(x)


def palm_px(lean):
    return {CROWN} | set(TRUNK) | {(fx + (lean if i >= len(ch) - 2 else 0), fy)
                                   for ch in FRONDS for i, (fx, fy) in enumerate(ch)}


def sail(direction, secs=45):
    """A small sailboat far away on the horizon: dark hull row 5, light sail row 4, whole pixels."""
    hull, sl = led_hex((60, 30, 40)), led_hex((255, 230, 200))
    px = {(0, 1): hull, (1, 1): hull, (0, 0): sl}
    x0, x1 = (-2, W + 1) if direction > 0 else (W + 1, -2)
    return ClipSpec(2, 2, [px], [(0, x0, 4), (secs * 1000, x1, 4)], snap=True)


def scene():
    sc = Scene(W, H, seed=29)
    rest = picture()
    palm0 = palm_px(0)

    # --- the sky and the sun (rows 0-4), the pink clouds over it
    sc.layer("sky", z=0).state([p if i // W < 5 else (0, 0, 0, 0) for i, p in enumerate(rest)])
    clouds = sc.layer("clouds", z=1)
    cloud_group = sc.group("clouds", 2, min=1)                # the old counters: clouds 1-2, and over everything 1-3
    everything = sc.group("all", 3, min=1)
    both = (cloud_group, everything)
    pink, pale = (255, 160, 215), (255, 180, 225)
    od.crossings(sc, clouds, od.relatives({"long": cloud_cross(1.2, 2.4, .5, 1, 40, pink),
                                           "short": cloud_cross(2.3, 1.8, .45, 1, 28, pink)}, "clouds-a"),
                 pause=(2000, 10000), group=both)
    od.crossings(sc, clouds, od.relatives({"high": cloud_cross(0.6, 2.8, .55, 1, 50, pale)}, "clouds-b"),
                 pause=(8000, 25000), group=both)

    # --- the sea and the beach; the sun's path shimmers pixel by pixel, ripples run down it
    sea = sc.layer("sea", z=2)
    sea.state([p if i // W >= 5 else (0, 0, 0, 0) for i, p in enumerate(rest)])
    moods = [picture(rip=r) for r in SHIMMER]
    groups = {}
    for y in range(5, H):
        for x in range(W):
            i = y * W + x
            if (x, y) in palm0 or beach(x, y) or moods[0][i] == moods[-1][i]:
                continue
            groups.setdefault(tuple(m[i] for m in moods), []).append((x, y))
    path = [p for ps in groups.values() for p in ps]
    for cols, pixels in groups.items():
        sea.flicker(pixels, colours=list(cols), period_ms=Range(1500, 3000))
    sea.wave(path, "down", speed=.9, width=2, strength=.25)
    sea.wave(path, "down", speed=1.15, width=2, strength=.2)

    # --- the wash: a picture per reach, picked by `wash`; the wet sand behind it dries slowly
    sc.var("wash")
    sc.event(Range(5600, 6600), "wash", .85, rise_ms=1800, hold=100, fall_ms=4200)
    sc.event(Range(9000, 21000), "wash", 1.25, rise_ms=1800, hold=100, fall_ms=4200)
    wet = sc.layer("wet", z=3)
    wash = sc.layer("wash", z=4)
    sand = picture(lean=0)
    for r in RUNS:
        when = f"wash>{r - .1:.1f}"
        wf, sf = picture(run=r), picture(wet=r)
        wash.state([w if w != s_ and beach(i % W, i // W) else (0, 0, 0, 0) for i, (w, s_) in enumerate(zip(wf, sand))],
                   when=when, fade_ms=250)
        wet.state([od.over(s_, t) if beach(i % W, i // W) else (0, 0, 0, 0) for i, (s_, t) in enumerate(zip(sand, sf))],
                  when=when, fade_ms=2500)

    # --- the sailboat far on the horizon, either way, one at a time, behind the palm
    od.crossings(sc, sc.layer("sail", z=5), {"lr": sail(1), "rl": sail(-1, 55)}, pause=(20000, 60000),
                 group=(sc.group("sail", 1), everything))

    # --- the palm: the frond tips lean right or left now and then, whole pixels
    sc.var("lean_r")
    sc.var("lean_l")
    sc.event(Range(2000, 5000), "lean_r", 1, rise_ms=0, hold=Range(500, 1600), fall_ms=0, when="!lean_l")
    sc.event(Range(2000, 5000), "lean_l", 1, rise_ms=0, hold=Range(500, 1400), fall_ms=0, when="!lean_r")
    palm = sc.layer("palm", z=6)
    for lean, when in ((1, "lean_r"), (-1, "lean_l"), (0, None)):
        f, pp = picture(lean=lean), palm_px(lean)
        palm.state([p if (i % W, i // W) in pp else (0, 0, 0, 0) for i, p in enumerate(f)], when=when, fade_ms=100)

    # --- seagulls, dark against the sunset, in front of the palm
    od.birds(sc, sc.layer("gulls", z=7), rows=(0, 1, 2), seed=17, pause=(10000, 30000), when=None,
             kinds=("gull", "single", "pair", "big", "flock"), col=(20, 18, 24), dark=True,
             group=(sc.group("birds", 1), everything))
    sc.warmup(40000)
    return sc


if __name__ == "__main__":
    out = _P(__file__).resolve().parents[2] / ".build" / "scenes" / "13x11" / "tropical.lps"
    out.parent.mkdir(parents=True, exist_ok=True)
    scene().write(out)
    print(out)
