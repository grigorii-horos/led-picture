#!/usr/bin/env python3
"""Mountains (2026-11-21, was mountains-spring; owner: the four seasons and the weather): two
rocky peaks (pixel-exact slopes, the left one cut by the edge), slopes below, a meadow, a
turquoise stream from the foot of the mountain to the bottom with glints flowing down it; an
eagle now and then, small birds. Everything follows the values (scenery.py): the sky by time
of day and weather, the moon at night, clouds, rain / snow and lightning; the mountains and the
meadow by season and light (evening / night darker):
- spring: snow caps, green lower slopes, a meadow with pink / yellow / white flowers;
- summer: snow only on the very tops, deeper green, a few yellow flowers;
- autumn: ochre-brown slopes and meadow, no flowers;
- winter: snow down to the foot, a white meadow, the stream frozen (no glints)."""
import sys
from pathlib import Path as _P
sys.path.insert(0, str(_P(__file__).resolve().parents[2] / "tools" / "lib"))
import math
from ledlib import W, H, mix, render_overlay, Anim, birds, random_crossings, bird_mix
import scenery as sc

F = 600                                   # 60 s glint loop, 100 ms frames
# peaks: (apex x, apex y, half-width per row), back to front (owner: the left one cut by the edge,
# the right one in front; warm brown-grey rock - lilac merged with the sky)
PEAKS = [(2, 1, 1.0), (9, 2, 1.0)]
ROCKS = {"spring": [((160, 110, 95), (110, 72, 68)), ((210, 160, 95), (140, 95, 55))],
         "summer": [((150, 105, 90), (105, 70, 65)), ((200, 150, 90), (135, 90, 55))],
         "autumn": [((150, 95, 80), (100, 62, 58)), ((195, 140, 80), (130, 85, 50))],
         "winter": [((150, 120, 115), (105, 85, 90)), ((190, 160, 130), (125, 100, 90))]}
SNOW = (255, 250, 238)                    # warm white: pure white reads bluish
SNOW_SHADE = (205, 215, 245)
SNOW_ROWS = {"spring": 2, "summer": 1, "autumn": 2, "winter": 4}      # rows of snow under each apex
SLOPE = {"spring": (15, 115, 40), "summer": (10, 95, 30), "autumn": (130, 90, 30), "winter": (215, 225, 248)}
MEADOW = {"spring": ((70, 200, 40), (110, 225, 40)), "summer": ((45, 165, 30), (70, 190, 35)),
          "autumn": ((175, 140, 45), (140, 100, 30)), "winter": ((235, 240, 255), (205, 215, 245))}
STREAM = [(5, 7), (5, 8), (6, 8), (6, 9), (7, 9), (7, 10)]
WATER = {"spring": (40, 225, 210), "summer": (35, 200, 200), "autumn": (40, 160, 170), "winter": (170, 215, 235)}
FLOWERS = {"spring": {(1, 9): (255, 80, 170), (3, 10): (255, 215, 0), (2, 8): (255, 255, 235),
                      (9, 9): (255, 80, 170), (11, 10): (255, 215, 0), (10, 8): (255, 255, 235),
                      (12, 9): (255, 120, 200), (0, 10): (255, 215, 0), (4, 9): (255, 120, 200)},
           "summer": {(3, 10): (255, 215, 0), (11, 10): (255, 215, 0), (1, 9): (255, 240, 120)},
           "autumn": {}, "winter": {}}
EAGLE_C = (70, 35, 10)


def mountain(season, px, py):
    """'snow' / 'snow-shade' / 'slope' / rock colour / None for a pixel; the right side in shade."""
    best = None
    for n, (ax, ay, k) in enumerate(PEAKS):
        d = py - ay
        if d < 0 or abs(px - ax) > d * k or py > 6:
            continue
        if d < SNOW_ROWS[season]:
            part = "snow-shade" if px > ax and d > 0 else "snow"
        elif py >= 6 and SLOPE[season]:
            part = "slope"
        else:
            part = ROCKS[season][n][1] if px > ax else ROCKS[season][n][0]
        best = part                       # later = nearer, in front
    return best


def ground(season, x, y):
    px, py = round(x), round(y)
    if py >= 7:
        if (px, py) in STREAM:
            return WATER[season]
        if (px, py) in FLOWERS[season]:
            return FLOWERS[season][(px, py)]
        a, b = MEADOW[season]
        return mix(a, b, (py - 7) / 3)
    m = mountain(season, px, py)
    if m == "snow":
        return SNOW
    if m == "snow-shade":
        return SNOW_SHADE
    if m == "slope":
        return SLOPE[season]
    return m                              # rock colour or None (sky)


def glints():
    """The water flowing down: only the glints, over the stream the ground layer draws."""
    out = []
    for k in range(F):
        a = 2 * math.pi * k / F
        px = {}
        for i, p in enumerate(STREAM):
            g = max(0.0, math.sin(i * 1.3 - a * 30)) ** 6
            if g > .02:
                px[p] = .6 * g
        out.append(render_overlay(lambda x, y, px=px: ((230, 255, 250), px[(round(x), round(y))])
                                  if (round(x), round(y)) in px else None))
    return out


A = Anim("@ease linear\n@hold 0\n@fade 100\n")
sc.sky(A, lambda x: 7.0)
sc.moon(A, 6, 0)
sc.clouds(A, rows=((0.3, 3.0, 1.0), (1.4, 2.2, .7), (0.8, 1.5, .55)))
sc.overcast(A)                            # rain clouds by the weather, the moon behind them
sc.ground(A, ground)                      # the mountains and the meadow: in front of the clouds
A.layer("stream", when="!season=winter")  # winter: frozen, no glints
A.seg("stream", A.add(glints()))
# the eagle: rare, slow, wide wings, either way
random_crossings(A, "eagle", {
    "rl": birds("big", -1, 2, EAGLE_C), "lr": birds("big", 1, 1, EAGLE_C),
    "high-rl": birds("big", -1, 0, (90, 50, 20))}, pause=(15000, 45000), count="birds", when=sc.OUTDOORS)
random_crossings(A, "birds", bird_mix((1, 2, 3, 5), 12, seed=20), pause=(8000, 25000), count="birds",
                 when=sc.OUTDOORS)
A.counter("birds", 0, 1)
sc.precip(A)
A.write("mountains", "mountains: two peaks, slopes, a meadow, a turquoise stream with glints; an eagle and birds; by values -\n"
        "sky by time of day and weather, moon, clouds, rain / snow, thunderstorm; mountains and meadow by season:\n"
        "spring (flowers), summer, autumn (brown slopes), winter (snow down to the foot, the stream frozen)")
