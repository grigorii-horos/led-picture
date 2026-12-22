#!/usr/bin/env python3
"""Pond (scene v2): a wood on the far bank, a turquoise pond between green banks (no reflections), water lilies, reeds
with brown cattails at the sides. By the season: spring - fresh green, the lily pads alone; summer - three lilies in
flower (the old drawing); autumn - a wood in many colours, faded banks, dry reeds, yellowed pads; winter - pale ice
between snowy banks, snow on the wood, dry reeds:

- every water pixel glints now and then on its own rhythm (a flicker that rests clear and flashes pale), not in winter;
- a red dragonfly hovers at one of four points, darts to another, now and then flies off the picture and comes back
  (a hovering object), only while it is light and dry, in spring and summer;
- the shared outdoor pieces (outdoors.py): sky by time and weather with a low sun over the wood, stars and the moon by
  its phase, clouds over the open sky (one or two), birds, rain clouds, rain / snow at three depths over the whole width
  (snow lies on the treeline), lightning by events, the shade of the evening and the night, brightness by time and
  weather;
- warmup: the scene starts lived-in (a cloud on its way, snow lying).
Inventory and the check against the old scene: pond.inventory.md."""
import math
import sys
from pathlib import Path as _P
sys.path.insert(0, str(_P(__file__).resolve().parents[2] / "tools" / "lib"))
from ledlib import mix                                           # noqa: E402
from scene import Scene, Range, Mask, Hover, ByValue, main  # noqa: E402
import outdoors as od                                                    # noqa: E402

W, H = 13, 11
LILIES = {(3, 8): (255, 210, 0), (7, 6): (255, 230, 60), (9, 8): (255, 210, 0)}
PADS = {(4, 8), (6, 6), (8, 8)}
PAD_C = (20, 140, 20)
REEDS = {(0, 6), (0, 7), (0, 8), (0, 9), (12, 7), (12, 8), (12, 9)}
CATTAILS = {(0, 5), (12, 6)}
REED_C, CATTAIL_C = (30, 120, 30), (120, 55, 15)
# by season; summer is the old drawing; winter since 2026-12-22 (owner: it snowed over a green summer pond): ice, paler
# than water but bluer than the snow on the banks
WATER = {"spring": ((0, 160, 175), (50, 215, 205)), "summer": ((0, 170, 175), (40, 225, 200)),
         "autumn": ((20, 140, 160), (75, 180, 180)), "winter": ((150, 200, 222), (178, 220, 236))}
BANK = {"spring": ((130, 230, 60), (80, 200, 45)), "summer": ((100, 225, 30), (60, 195, 25)),
        "autumn": ((200, 185, 72), (150, 135, 50)), "winter": ((235, 240, 255), (205, 215, 245))}
WOOD = {"spring": ((110, 205, 60), (60, 160, 40)), "summer": ((40, 175, 35), (20, 135, 25))}
# the autumn wood: every tree its own colour (upper, lower row)
AUTUMN = [((250, 165, 55), (175, 110, 40)), ((255, 215, 90), (190, 150, 60)), ((165, 170, 60), (110, 115, 42)),
          ((255, 190, 65), (185, 125, 45))]
TREE_SNOW, TREE_DARK = (215, 224, 246), (30, 85, 60)
DRY_REED, OLD_PAD = (150, 115, 55), (205, 185, 70)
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
    return py < treeline(px)            # open sky, down into the dips between the trees


def ground(season, x, y):
    """the far wood, the pond, the banks, the reeds by season (None: open sky)"""
    px, py = x, y = round(x), round(y)                 # by the pixel centre: a crisp shore (owner 2026-11-21: was blurred)
    if sky_px(px, py):
        return None
    if (px, py) in CATTAILS:
        return CATTAIL_C
    if (px, py) in REEDS:
        return REED_C if season in ("spring", "summer") else DRY_REED
    if pond(px, py):
        # plain turquoise (as tropical), no reflections: sky-blue water read as sky,
        # mirrored trees made the far half look like grass (owner); glints instead
        if (px, py) in LILIES and season == "summer":                # in flower; pads alone in spring, yellowed in autumn
            return LILIES[(px, py)]
        if (px, py) in PADS and season != "winter":
            return OLD_PAD if season == "autumn" else PAD_C
        return mix(*WATER[season], (y - 5) / 4)
    if py < 5:
        low = y - treeline(x)
        if season == "winter":                                       # snow on the top of every tree, dark wood under it
            return TREE_SNOW if low < 1 else TREE_DARK
        return mix(*(AUTUMN[(px * 7 // 3) % 4] if season == "autumn" else WOOD[season]), low / 1.5)
    return mix(*BANK[season], (y - 5) / 5)


def scene():
    sc = Scene(W, H, seed=19)
    # --- the sky and what passes behind the far wood
    od.sky(sc, lambda x: 4, z=0, glow=3, sun={"morning": (1.5, 2), "evening": (11, 2)})
    # mixed clouds (owner): big ones high up, cut by the top edge; smaller ones lower, fully in view
    everything = sc.group("all", 4, min=1)                    # the old counter `all`: 1-4 crossings (clouds, birds)
    behind = od.weather_behind(sc, moon_at=(10, 0), pause=(60000, 300000), dry=2, also=everything,
                               least=ByValue("weather", {0: 1, 1: 1, 2: 2}),
                               specs=[(0.0, 3.0, 1.3, 45), (0.2, 2.4, 1.0, 40), (1.9, 2.2, .7, 32), (1.5, 1.8, .6, 28),
                                      (1.3, 1.4, .55, 20)])

    # --- the far wood, the pond, the lilies, the banks and the reeds (z 6); the evening / night shade over them and the
    # glints (z 8)
    _, _, day = od.ground(sc, ground, z=6, dusk_z=8)

    # --- glints of small waves: every open water pixel rests clear and now and then flashes pale, on its own rhythm;
    # not in winter (frozen)
    water = [(x, y) for y in range(H) for x in range(W) if pond(x, y)
             and (x, y) not in set(LILIES) | PADS | REEDS | CATTAILS]
    glints = sc.layer("glints", z=7, when="!season=winter", fade_ms=3000)
    glints.state([(0, 0, 0, 0)] * (W * H))
    g = od.lc((225, 255, 245), .85, floor=0)
    glints.flicker(Mask([(x, y) in water for y in range(H) for x in range(W)]), colours=[(*g[:3], 0)] * 4 + [g],
                   period_ms=Range(2500, 5000))

    # --- the dragonfly: hovers at a point, darts to another, now and then flies off and comes back; light and dry,
    # in spring and summer
    dfly = sc.layer("dragonfly", z=9, when=od.OUTDOORS + "+!season=autumn|winter", fade_ms=1500)
    spr = sc.sprite([[[od.lc(DF_TAIL), od.lc(DF_HEAD)]]])
    sc.obj(spr, dfly, Hover(POINTS, speed=2, dwell=Range(2000, 7000), leave_chance=.06, away=Range(8000, 16000)),
           motion="snap")

    # --- birds, rain / snow in front (snow lies on the treeline), lightning, brightness
    od.birds(sc, sc.layer("birds", z=10), rows=(0, 1), seed=19, pause=(8000, 25000),
             group=(sc.group("birds", 1), everything))
    od.weather_front(sc, behind, snow_on=od.tops(day["winter"]), max_lying=8)
    return sc


if __name__ == "__main__":
    main(scene, __file__)
