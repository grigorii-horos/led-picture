#!/usr/bin/env python3
"""Campfire at dusk, close up (scene v2): a dark blue sky with the first stars twinkling over a green field; a tall
flame over two crossed logs, every pixel flickering on its own between the colours it took in the old 60 s
animation (flicker in colour mode), embers glowing on the logs; single sparks rise from the fire (particles
attached to the fire object, fading in as they leave the flame), now and then a burst of sparks (event); smoke drifts
sideways (particles, fading in above the flame); the fire
lights the ground around it (a light sprite linked to the fire, modest). No values: always dusk.
Tried and rejected earlier (owner): silhouettes of a fir and a tent cut by the edges, a violet sky with an orange
sunset band. Inventory and the check against the old scene: campfire.inventory.md."""
import math
import sys
from pathlib import Path as _P
sys.path.insert(0, str(_P(__file__).resolve().parents[2] / "tools" / "lib"))
from ledlib import mix, render_overlay                        # noqa: E402
from scene import Scene, ByVar, Range, Plane, Still           # noqa: E402
import outdoors as od                                         # noqa: E402

W, H = 13, 11
F = 600                                     # the old loop: 600 frames x 100 ms
FX = 6.0                                    # fire axis
BASE = 8.0                                  # flame base (top of the logs)
GROUND = 8                                  # logs on rows 8-9
STARS = [(1, 1), (4, 0), (3, 3), (12, 2), (11, 5)]
FIELD = 7.5                                 # horizon: green field below
SPARK = (255, 200, 80)


def flame_top(x, a):
    """Top of the flame (y) over column x (the old four harmonics)."""
    h = 5.4 * math.exp(-((x - FX) / 2.1) ** 2)
    h *= (1 + .16 * math.sin(a * 37 + x * 1.3) + .12 * math.sin(a * 53 - x * .9)
          + .08 * math.sin(a * 90 + x * 2.1) + .06 * math.sin(a * 121 - x * 1.7))
    return BASE - h


def land(x, y):
    """sky (stars half-way to warm white), field: the old background without smoke and glow"""
    px, py = round(x), round(y)
    c = mix((8, 22, 100), (20, 50, 135), y / 7.5)
    if (px, py) in STARS:
        c = mix(c, (255, 240, 200), .5)
    if y >= FIELD:
        c = mix((22, 85, 20), (14, 65, 14), (y - FIELD) / 3)
    return c


def is_log(px, py):
    return GROUND <= py <= GROUND + 1 and 3 <= px <= 9 and (
        abs(py - 8.5 - (px - 6) * .2) < .6 or abs(py - 8.5 + (px - 6) * .2) < .6)


def fire(k):
    """frame k of the old loop: the flame and the logs with embers over nothing -> sample(x, y) -> (colour, alpha)"""
    a = 2 * math.pi * k / F
    glow = .85 + .1 * math.sin(a * 37) + .05 * math.sin(a * 90 + 1)

    def s(x, y):
        px, py = round(x), round(y)
        if is_log(px, py):
            ember = max(0.0, math.sin(px * 2.3 + py * 1.7 + a * 23)) ** 3
            return mix((95, 45, 20), (255, 90, 10), ember * .8 * glow), 1.0
        top = flame_top(x, a)
        if top < y <= BASE:
            kk = (BASE - y) / max(.1, BASE - top)
            f = mix((255, 245, 170), (255, 170, 20), kk * 1.6)
            f = mix(f, (255, 70, 0), max(0, kk - .45) * 2)
            f = mix(f, (200, 20, 0), max(0, kk - .8) * 4)
            return f, min(1.0, (y - top) * 2.5)
        return None
    return s


def quantiles(samples, n=6):
    """a pixel's colours over the loop -> n of them from dim to bright (5 % .. 95 % by light x alpha)"""
    srt = sorted(samples, key=lambda c: (c[0] + c[1] + c[2]) * c[3])
    return [srt[min(len(srt) - 1, int(q * (len(srt) - 1)))] for q in [.05 + .9 * i / (n - 1) for i in range(n)]]


def scene():
    sc = Scene(W, H, seed=5)
    # --- the land: sky, field, the first stars twinkling
    lnd = sc.layer("land", z=0)
    lnd.state(od.frame_px(render_overlay(lambda x, y: (land(x, y), 1.0), ss=1)))
    lnd.flicker(STARS, strength=.25, period_ms=Range(2500, 5000))

    smoke = sc.layer("smoke", z=1)
    glow = sc.layer("glow", z=2)
    flames = sc.layer("fire", z=3)
    sparks = sc.layer("sparks", z=4)

    # --- the flame and the embers: per pixel, the colours of the old loop, flickering
    frames = [od.frame_px(render_overlay(fire(k), ss=1)) for k in range(0, F, 2)]
    still = [(0, 0, 0, 0)] * (W * H)
    lists = {}
    for i in range(W * H):
        cs = [f[i] for f in frames]
        if not any(c[3] for c in cs):
            continue
        lists[i] = quantiles(cs)
        still[i] = lists[i][len(lists[i]) // 2]
    flames.state(still)
    for i, cols in lists.items():
        x, y = i % W, i // W
        flames.flicker((x, y), colours=cols, period_ms=Range(1500, 3500) if is_log(x, y) else Range(300, 750))

    # --- the fire object: sparks and smoke come from it, its light falls on the ground around it
    anchor = sc.obj(sc.sprite([[[(0, 0, 0, 0)]]]), sparks, Still((FX, 5)))
    halo = []
    for g in (.85, .95, .8, .9):                          # the old glow wavering, as four phases
        rows = []
        for y in range(GROUND, H):                         # on the ground only (on the sky it read violet)
            row = []
            for x in range(W):
                d = math.hypot(x - FX, (y - 7) * 1.1)
                t = g * .35 * max(0, 1 - d / 5) ** 2
                row.append(od.lc((255, 120, 30), t, floor=0) if t > .01 else (0, 0, 0, 0))
            rows.append(row)
        halo.append(rows)
    sc.obj(sc.sprite(halo, phase_ms=180), glow, Still((0, GROUND)), link=anchor, blend="light")
    spark = [od.lc(SPARK), od.lc((255, 180, 60))]
    sc.particles(spark, [Plane(sparks)], rate=.45, velocity=Range(-2.1, -1.3), drift=.1, wobble=.35,
                 life=Range(2600, 4200), attach=(anchor, 0, 0), max_alive=6, fade_in_ms=Range(150, 350), motion="snap")
    sc.var("burst", 0)
    sc.event(Range(15000, 40000), "burst", 1, rise_ms=0, hold=700, fall_ms=0)
    sc.particles(spark, [Plane(sparks)], rate=ByVar("burst", scale=10), velocity=Range(-2.4, -1.2), drift=.15,
                 wobble=.45, life=Range(2800, 4500), attach=(anchor, 0, 0), max_alive=10, fade_in_ms=Range(100, 250),
                 motion="snap")
    sc.particles([od.lc((150, 140, 160), .16, floor=0), od.lc((130, 122, 140), .12, floor=0)],
                 [Plane(smoke, share=2), Plane(smoke, size=2, bright=.7)], rate=1.6, velocity=Range(-1.0, -.6),
                 drift=.55, wobble=.4, life=Range(4500, 7000), attach=(anchor, 0, -2.5), max_alive=24,
                 fade_in_ms=Range(800, 1400))
    sc.warmup(10000)
    return sc


if __name__ == "__main__":
    out = _P(__file__).resolve().parents[2] / ".build" / "scenes" / "13x11" / "campfire.lps"
    out.parent.mkdir(parents=True, exist_ok=True)
    scene().write(out)
    print(out)
