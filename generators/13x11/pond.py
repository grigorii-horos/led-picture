#!/usr/bin/env python3
"""Pond (scene v2): blue sky with drifting clouds, a green treeline on the far bank, a turquoise pond between
green banks (no reflections), three water lilies (yellow flower + green pad), glints of small waves, reeds with brown
cattails at the sides, and a red dragonfly that hovers and darts around; in winter the pond is frozen between snowy
banks, the trees stand in snow, no lilies and no dragonfly. The old drawing is kept pixel for pixel (the
sky and the front as two map layers, the clouds pass between them); the motion is redone with the scene model:

- every water pixel glints now and then on its own rhythm (a flicker that rests clear and flashes pale), not in winter;
- the dragonfly hovers at one of four points, darts to another, now and then flies off the picture and comes back
  (a hovering object), only while it is light and dry, not in winter;
- the shared outdoor pieces (outdoors.py): clouds over the open sky (one or two), birds, rain clouds, rain / snow at
  three depths over the whole width (snow lies on the treeline), lightning by events, the time-of-day tints and
  brightness by time and weather;
- warmup: the scene starts lived-in (a cloud on its way, snow lying).
Inventory and the check against the old scene: pond.inventory.md."""
import math
import sys
from pathlib import Path as _P
sys.path.insert(0, str(_P(__file__).resolve().parents[2] / "tools" / "lib"))
from ledlib import mix, render                                           # noqa: E402
from scene import Scene, Range, Mask, Hover, ByValue                              # noqa: E402
import outdoors as od                                                    # noqa: E402

W, H = 13, 11
LILIES = {(3, 8): (255, 210, 0), (7, 6): (255, 230, 60), (9, 8): (255, 210, 0)}
PADS = {(4, 8), (6, 6), (8, 8)}
PAD_C = (20, 140, 20)
REEDS = {(0, 6), (0, 7), (0, 8), (0, 9), (12, 7), (12, 8), (12, 9)}
CATTAILS = {(0, 5), (12, 6)}
REED_C, CATTAIL_C = (30, 120, 30), (120, 55, 15)
# winter (owner 2026-12-22: it snowed over a green summer pond): ice, snowy banks, snow on the far trees, dry reeds
WINTER = "season=winter"
ICE = ((150, 200, 222), (178, 220, 236))    # pale, or it reads as open water; still bluer than the snow on the banks
SNOW = ((235, 240, 255), (205, 215, 245))   # the banks, as the winter meadow in mountains
TREE_SNOW, TREE_DARK = (215, 224, 246), (30, 85, 60)
DRY_REED = (150, 115, 55)
DF_HEAD, DF_TAIL = (240, 30, 20), (170, 25, 10)
# the dragonfly's hover points (top-left of tail + head, the old a / b / c / d: head at x 9.5, 6, 4, 8), kept below the
# clouds (a red dragonfly over a cloud made it look reddish) and off the reeds
POINTS = [(8, 3), (5, 3), (3, 6), (7, 7)]


def pond(x, y):
    return y >= 4.5 and ((x - 6.3) / 5.8) ** 2 + ((y - 7.2) / 2.7) ** 2 <= 1


def treeline(x):
    # higher than before: dips down to row 4 showed sky right above the pond and read as
    # a river running into the distance (owner)
    return 2.8 + .4 * math.sin(x * 1.3 + .5) + .2 * math.sin(x * 2.9)


def sky_px(px, py):
    return py < treeline(px) - .3       # clouds only over open sky


def winter(x, y):
    """the frozen pond (what stands in front of the sky; the sky is the same all year)"""
    px, py = round(x), round(y)
    if (px, py) in CATTAILS:
        return CATTAIL_C
    if (px, py) in REEDS:
        return DRY_REED
    if pond(px, py):
        return mix(*ICE, (y - 5) / 4)
    if py < 5:                       # snow on the top of every tree, the wood dark under it, the sky in the dips
        return picture(x, y) if y < treeline(x) else TREE_SNOW if y - 1 < treeline(x) else TREE_DARK
    return mix(*SNOW, (y - 5) / 5)


def picture(x, y):
    """the old picture at rest (no glints)"""
    px, py = round(x), round(y)
    if pond(px, py):                 # by the pixel centre: a crisp shore (owner 2026-11-21: was blurred)
        # plain turquoise (as tropical), no reflections: sky-blue water read as sky,
        # mirrored trees made the far half look like grass (owner); glints instead
        c = mix((0, 170, 175), (40, 225, 200), (y - 5) / 4)
        if (px, py) in LILIES:
            c = LILIES[(px, py)]
        elif (px, py) in PADS:
            c = PAD_C
    elif py < 5:
        if y < treeline(x):
            c = mix((40, 130, 255), (160, 215, 255), max(0.0, y) / 4)
        else:
            c = mix((40, 175, 35), (20, 135, 25), (y - treeline(x)) / 1.5)
    else:
        c = mix((100, 225, 30), (60, 195, 25), (y - 5) / 5)              # banks, bright
    if (px, py) in REEDS:
        c = REED_C
    if (px, py) in CATTAILS:
        c = CATTAIL_C
    return c


def scene():
    sc = Scene(W, H, seed=19)
    rest = od.frame_px(render(picture, screen=True, ss=1))
    # --- the sky, the clouds and the rain clouds over it (only over open sky)
    sc.layer("sky", z=0).state([p if sky_px(i % W, i // W) else (0, 0, 0, 0) for i, p in enumerate(rest)])
    # mixed clouds (owner): big ones high up, cut by the top edge; smaller ones lower, fully in view
    everything = sc.group("all", 4, min=1)                    # the old counter `all`: 1-4 crossings (clouds, birds)
    od.clouds(sc, sc.layer("clouds", z=1), pause=(60000, 300000), dry=2, least=ByValue("weather", {0: 1, 1: 1, 2: 2}), also=everything,
              specs=[(0.0, 3.0, 1.3, 45), (0.2, 2.4, 1.0, 40), (1.9, 2.2, .7, 32), (1.5, 1.8, .6, 28),
                     (1.3, 1.4, .55, 20)])
    od.overcast(sc, layer_z=2)
    bolts = sc.layer("bolts", z=4)
    rain_far = sc.layer("rain-far", z=5)

    # --- the treeline, the pond, the lilies, the banks and the reeds: in front of the clouds
    front = sc.layer("front", z=6)
    for px, when in ((od.frame_px(render(winter, screen=True, ss=1)), WINTER), (rest, None)):
        front.state([(0, 0, 0, 0) if sky_px(i % W, i // W) else p for i, p in enumerate(px)], when=when, fade_ms=3000)

    # --- glints of small waves: every open water pixel rests clear and now and then flashes pale, on its own rhythm;
    # not in winter (frozen)
    water = [(x, y) for y in range(H) for x in range(W) if pond(x, y) and (x, y) not in LILIES and (x, y) not in PADS]
    glints = sc.layer("glints", z=7, when=f"!{WINTER}", fade_ms=3000)
    glints.state([(0, 0, 0, 0)] * (W * H))
    g = od.lc((225, 255, 245), .85, floor=0)
    glints.flicker(Mask([(x, y) in water for y in range(H) for x in range(W)]), colours=[(*g[:3], 0)] * 4 + [g],
                   period_ms=Range(2500, 5000))

    # --- the dragonfly: hovers at a point, darts to another, now and then flies off and comes back; light and dry,
    # not in winter
    dfly = sc.layer("dragonfly", z=8, when=f"{od.OUTDOORS}+!{WINTER}", fade_ms=1500)
    spr = sc.sprite([[[od.lc(DF_TAIL), od.lc(DF_HEAD)]]])
    sc.obj(spr, dfly, Hover(POINTS, speed=2, dwell=Range(2000, 7000), leave_chance=.06, away=Range(8000, 16000)),
           motion="snap")

    # --- birds, rain / snow in front (snow lies on the treeline), the time of day, lightning, brightness
    od.birds(sc, sc.layer("birds", z=9), rows=(0, 1), seed=19, pause=(8000, 25000),
             group=(sc.group("birds", 1), everything))
    tops = [(x, min(y for y in range(H) if not sky_px(x, y) and y >= treeline(x))) for x in range(W)]
    od.precip(sc, rain_far, sc.layer("rain", z=11), snow_on=tops, max_lying=8)
    od.tints(sc, z=20)
    od.levels(sc)
    od.lightning(sc, bolts, sc.layer("light", z=22))
    sc.warmup(40000)
    return sc


if __name__ == "__main__":
    out = _P(__file__).resolve().parents[2] / ".build" / "scenes" / "13x11" / "pond.lps"
    out.parent.mkdir(parents=True, exist_ok=True)
    scene().write(out)
    print(out)
