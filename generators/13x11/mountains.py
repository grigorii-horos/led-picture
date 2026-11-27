#!/usr/bin/env python3
"""Mountains (scene v2; 2026-11-21, was mountains-spring; owner: the four seasons and the weather): two rocky peaks
(pixel-exact slopes, the left one cut by the edge), slopes below, a meadow, a turquoise stream from the foot of the
mountain to the bottom with glints flowing down it; an eagle now and then, small birds. The mountains and the meadow
by season:
- spring: snow caps, green lower slopes, a meadow with pink / yellow / white flowers;
- summer: snow only on the very tops, deeper green, a few yellow flowers;
- autumn: ochre-brown slopes and meadow, no flowers;
- winter: snow down to the foot, a white meadow, the stream frozen (no glints).
The old drawing is kept pixel for pixel (map states by season, the evening / night shade laid over it); the motion is
redone with the scene model:

- glints run down the stream (two wave crests at their own speeds), not in winter;
- an eagle (big, slow, gliding between flaps) and small birds of mixed kinds cross, one at a time, while it is light
  and dry;
- the shared outdoor pieces (outdoors.py): sky by time and weather with twinkling stars, clouds (up to two), the moon
  by its phase, rain clouds, rain / snow at three depths over the whole width (snow lies on the peaks, the slopes and
  the meadow), lightning by events, brightness by time and weather;
- warmup: the scene starts lived-in (a cloud on its way, snow lying).
Inventory and the check against the old scene: mountains.inventory.md."""
import sys
from pathlib import Path as _P
sys.path.insert(0, str(_P(__file__).resolve().parents[2] / "tools" / "lib"))
from ledlib import mix, birds                                            # noqa: E402
from scene import Scene, Mask, ByValue                                            # noqa: E402
import outdoors as od                                                    # noqa: E402

W, H = 13, 11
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


def scene():
    sc = Scene(W, H, seed=23)
    # --- the sky and what passes behind the mountains
    od.sky(sc, lambda x: 7.0, z=0)
    od.clouds(sc, sc.layer("clouds", z=1), rows=((0.3, 3.0, 1.0), (1.4, 2.2, .7), (0.8, 1.5, .55)), dry=2, pause=(40000, 200000),
              least=ByValue("weather", {0: 1, 1: 1, 2: 2}))
    od.overcast(sc, layer_z=2)
    od.moon(sc, 6, 0, z=3)
    bolts = sc.layer("bolts", z=4)
    rain_far = sc.layer("rain-far", z=5)

    # --- the mountains and the meadow (z 6), the evening / night shade (z 7)
    _, _, day = od.ground(sc, ground, z=6)

    # --- glints flowing down the stream (not in winter: frozen): two crests, each at its own pace
    stream = sc.layer("stream", z=8, when="!season=winter", fade_ms=3000)
    stream.state([(0, 0, 0, 0)] * (W * H))
    glint = od.lc((230, 255, 250), .6, floor=0)
    water = Mask([(x, y) in STREAM for y in range(H) for x in range(W)])
    for speed in (1.2, 1.55):
        stream.wave(water, "down", speed=speed, width=2, colour=glint)

    # --- the eagle (rare, slow, wide wings, either way) and small birds: one at a time, light and dry
    flock = sc.group("birds", 1)
    eagle = {"rl": birds("big", -1, 2, EAGLE_C), "lr": birds("big", 1, 1, EAGLE_C),
             "high-rl": birds("big", -1, 0, (90, 50, 20))}
    layer = sc.layer("birds", z=9)
    od.birds(sc, layer, specs=eagle, n=len(eagle), pause=(15000, 45000), group=flock)
    od.birds(sc, layer, rows=(1, 2, 3, 5), seed=20, pause=(8000, 25000), group=flock)

    # --- rain / snow in front (snow lies on the top of every column), lightning, brightness
    winter = day["winter"]
    tops = [(x, min(y for y in range(H) if winter[y * W + x][3] == 255)) for x in range(W)]
    od.precip(sc, rain_far, sc.layer("rain", z=20), snow_on=tops, max_lying=10)
    od.levels(sc)
    od.lightning(sc, bolts, sc.layer("light", z=22))
    sc.warmup(40000)
    return sc


if __name__ == "__main__":
    out = _P(__file__).resolve().parents[2] / ".build" / "scenes" / "13x11" / "mountains.lps"
    out.parent.mkdir(parents=True, exist_ok=True)
    scene().write(out)
    print(out)
