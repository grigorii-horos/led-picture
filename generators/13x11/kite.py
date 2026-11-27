#!/usr/bin/env python3
"""Kite (scene v2; 2026-11-18, the first scene made for flags): a kid on a hill flies a kite, a tree cut by the
right edge. The old drawing is kept pixel for pixel (map states by season, the evening / night shade laid over it);
the motion is redone with the scene model:

- the kite (a 5-px diamond on whole pixels) hovers about the sky, drifting from spot to spot and stopping a moment,
  in a breeze (weather 1) faster, wider and higher (a second kite with its own spots crossfades in); its tail
  flutters below it, leaning away from the wind (further in a breeze); a faint string runs from the kid's hand to
  it (a line to the object);
- the kid and the kite are out only while it is light and dry;
- the shared outdoor pieces (outdoors.py): sky by time and weather with twinkling stars, clouds, birds, the moon by
  its phase, rain clouds, rain / snow at three depths (snow lies on the hill and the tree), lightning by events,
  brightness by time and weather;
- warmup: the scene starts lived-in (a cloud on its way, snow lying).
Inventory and the check against the old scene: kite.inventory.md."""
import math
import sys
from pathlib import Path as _P
sys.path.insert(0, str(_P(__file__).resolve().parents[2] / "tools" / "lib"))
from ledlib import mix                                                   # noqa: E402
from scene import Scene, Range, Hover                                    # noqa: E402
import outdoors as od                                                    # noqa: E402

W, H = 13, 11


def hill(x):                                # the ground line: a hill on the left, the kid on top
    return 8.3 - 1.0 * math.exp(-((x - 3) / 2.6) ** 2)


GRASS = {"spring": ((95, 195, 60), (45, 140, 40)), "summer": ((60, 170, 45), (30, 115, 35)),
         "autumn": ((175, 145, 45), (120, 85, 30)), "winter": ((228, 235, 252), (185, 200, 235))}
CROWN = {"spring": (255, 160, 200), "summer": (35, 140, 40), "autumn": (240, 120, 20), "winter": None}
FLOWERS = {(1, 9): (255, 90, 160), (6, 10): (255, 220, 0), (8, 9): (255, 255, 230), (10, 10): (255, 90, 160)}
TREE_CROWN = {(11, 3), (12, 3), (10, 4), (11, 4), (12, 4), (11, 5), (12, 5)}
TREE_TRUNK = {(12, 6), (12, 7)}
TREE_BARE = {(11, 4), (12, 5), (11, 3)}      # winter: a few dark branches


def ground(season, x, y):
    px, py = round(x), round(y)
    if (px, py) in TREE_TRUNK or (season == "winter" and (px, py) in TREE_BARE):
        return (70, 45, 25)
    if (px, py) in TREE_CROWN and CROWN[season]:
        c = CROWN[season]
        return mix(c, (0, 0, 0), .2) if px == 12 else c
    if py < hill(px):
        return None
    top, bot = GRASS[season]
    c = mix(top, bot, (py - hill(px)) / 3)
    if season in ("spring", "summer") and (px, py) in FLOWERS:
        c = mix(c, FLOWERS[(px, py)], .8 if season == "spring" else .5)
    return c


HAND = (4, 6)
KID = {(3, 6): (255, 190, 140), (3, 7): (40, 90, 255)}       # head, shirt (stands on the hilltop)
KITE = {(0, -1): (255, 40, 40), (-1, 0): (255, 40, 40), (0, 0): (255, 220, 0), (1, 0): (40, 120, 255),
        (0, 1): (255, 40, 40)}
# where the kite's top-left pixel wanders (the old swing): calm x 6.4..8.6, y 1.2..2; a breeze (weather 1) wider and
# higher, x 5..9.6, y .4..1.6. One kite per look (speed px/s, dwell ms, spots, tail lean px per px)
KITES = {"calm": ("!weather>=1", .7, 1800, [(7, 2), (8, 1), (7, 1), (8, 2), (6, 2), (9, 2), (6, 1), (9, 1)], .4),
         "breeze": ("weather>=1", 1.5, 600, [(5, 1), (6, 0), (7, 1), (8, 0), (9, 1), (5, 0), (9, 0), (7, 0), (6, 1),
                                            (8, 1)], .9)}
TAIL_X, TAIL_Y, TAIL_W, TAIL_H = -4, 3, 6, 4      # the tail's box from the kite's top-left


def tail_sprite(sc, lean):
    """the tail (4 px, red / yellow at .85) under the kite, leaning `lean` px left per px down, fluttering once a
    second (the old sine, 10 phases)"""
    phases = []
    for k in range(10):
        t = k / 10
        ph = {}
        for i in range(1, 5):
            tx = 1 - i * lean + .5 * math.sin(2 * math.pi * t + i * 1.3)
            ph[(round(tx) - TAIL_X, 2 + i - TAIL_Y)] = od.lc((255, 60, 60) if i % 2 else (255, 220, 0), .85)
        phases.append([[ph.get((x, y), (0, 0, 0, 0)) for x in range(TAIL_W)] for y in range(TAIL_H)])
    return sc.sprite(phases, phase_ms=100)


def scene():
    sc = Scene(W, H, seed=31)
    # --- the sky and what passes behind the hill
    od.sky(sc, hill, z=0)
    od.clouds(sc, sc.layer("clouds", z=1), rows=((0.6, 2.6, .9), (1.8, 2.0, .6), (0.2, 3.4, 1.1)))
    od.overcast(sc, layer_z=2)
    od.moon(sc, 9, 1, z=3)
    bolts = sc.layer("bolts", z=4)
    rain_far = sc.layer("rain-far", z=5)

    # --- the hill and the tree (z 6), the evening / night shade (z 7)
    _, _, day = od.ground(sc, ground, z=6)

    # --- the kid and the kite, while it is light and dry; calm and breeze are two kites (own spots, speed, tail lean,
    # string) on two layers that crossfade when the weather changes
    kid_layer = sc.layer("kid", z=8, when=od.OUTDOORS, fade_ms=2000)
    kid = [(0, 0, 0, 0)] * (W * H)
    for (x, y), c in KID.items():
        kid[y * W + x] = od.lc(c)
    kid_layer.state(kid)
    body = sc.sprite([[[od.lc(KITE[(x - 1, y - 1)]) if (x - 1, y - 1) in KITE else (0, 0, 0, 0) for x in range(3)]
                       for y in range(3)]])
    for name, (cond, speed, dwell, spots, lean) in KITES.items():
        layer = sc.layer(f"kite-{name}", z=8, when=od.OUTDOORS + "+" + cond, fade_ms=1500)
        k = sc.obj(body, layer, Hover(spots, speed=speed, dwell=Range(dwell * .7, dwell * 1.3)), motion="snap")
        sc.obj(tail_sprite(sc, lean), layer, attach=(k, TAIL_X, TAIL_Y), motion="snap")
        sc.line(HAND, (k, 1, 2), od.lc((235, 235, 240), .45, floor=0), layer)

    # --- birds, rain / snow in front (snow lies on the hill and the tree), lightning, brightness
    od.birds(sc, sc.layer("birds", z=9), rows=(0, 1, 2), seed=31)
    winter = day["winter"]
    tops = [(x, min(y for y in range(H) if winter[y * W + x][3] == 255)) for x in range(W)]
    od.precip(sc, rain_far, sc.layer("rain", z=20), snow_on=tops, max_lying=10)
    od.levels(sc)
    od.lightning(sc, bolts, sc.layer("light", z=22))
    sc.warmup(40000)
    return sc


if __name__ == "__main__":
    out = _P(__file__).resolve().parents[2] / ".build" / "scenes" / "13x11" / "kite.lps"
    out.parent.mkdir(parents=True, exist_ok=True)
    scene().write(out)
    print(out)
