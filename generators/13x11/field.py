#!/usr/bin/env python3
"""Field (scene v2; 2026-11-22: tulips + lavender-wind + sunflowers merged, owner): a field in rows to the horizon,
a windmill on the horizon turning its sails. By the season: spring - rows of lavender, summer - sunflowers, autumn -
a harvested field (golden stubble in rows, two haystacks), winter - snow with the furrows showing. The old drawing
is kept pixel for pixel (map states by season, the evening / night shade laid over it); the motion is redone with
the scene model:

- the sails turn a quarter at a time (a sprite: four steps with a crossfade between them), faster as the weather gets
  rougher (calm / windy / storm), shaded in the evening and at night like the ground;
- waves of wind light run over the field by the weather level (none in winter);
- the shared outdoor pieces (outdoors.py): sky by time and weather with twinkling stars, clouds, birds, the moon by
  its phase, rain clouds above the field, rain / snow at three depths (snow lies scattered over the field), lightning
  by events, brightness by time and weather;
- warmup: the scene starts lived-in (a cloud on its way, snow lying).
Inventory and the check against the old scene: field.inventory.md."""
import math
import sys
from pathlib import Path as _P
sys.path.insert(0, str(_P(__file__).resolve().parents[2] / "tools" / "lib"))
from ledlib import mix, srgb, led                                       # noqa: E402
from scene import Scene, Still, Rect, Mask                              # noqa: E402
import outdoors as od                                                   # noqa: E402

W, H = 13, 11
HZ = 4.5                                    # the horizon: the field from row 5
# the windmill (from tulips): crisp pixel art; the tower is part of the ground, the sails an object
TOWER = {(9, 3), (10, 3), (11, 3), (9, 4), (10, 4), (11, 4)}
HUB = (10, 2)
TOWER_C, SAIL_C, HUB_C = (245, 215, 170), (55, 30, 15), (120, 40, 20)


def sails_at(step):
    """Each sail = 2 pixels out from the hub (along the max-norm, so diagonals keep 2 pixels);
    4 steps = a quarter turn, the picture repeats after it."""
    out = set()
    for q in range(4):
        aa = step * math.pi / 8 + q * math.pi / 2
        dx, dy = math.cos(aa), math.sin(aa)
        m = max(abs(dx), abs(dy))
        out |= {(HUB[0] + round(j * dx / m), HUB[1] + round(j * dy / m)) for j in (1, 2)}
    return out


# the field's rows converging to the horizon, pixel by pixel (owner 2026-11-23: the far rows were
# drawn by shares of a pixel - 4-5 in-between shades side by side read as mush): L = a row, '.' =
# the furrow between rows; every pixel one or the other
ROWS = ["...L..L..L...",          # row 5, at the horizon
        "..L...L...L..",
        "..LL..L..LL..",
        ".LL..LLL..LL.",
        "LL...LLL...LL",
        "L...LLLLL...L"]           # row 10


def rows_at(px, py):
    return 1.0 if ROWS[py - 5][px] == "L" else 0.0


HAYSTACKS = {(2, 6): 0, (3, 6): 0, (2, 5): 1, (10, 7): 0, (11, 7): 0, (10, 6): 1, (11, 6): 1}   # 0 body, 1 top


def ground(season, x, y):
    px, py = round(x), round(y)
    if (px, py) in TOWER:
        return TOWER_C if season != "winter" or py != 3 else (235, 238, 250)    # snow on the cap in winter
    if py < HZ:
        return None
    depth = (py - HZ) / (H - HZ)                                             # 0 far .. 1 near
    r = rows_at(px, py)
    if season == "spring":                                                   # lavender rows on grass
        lav = srgb(*mix(led(125, 0, 235), led(95, 0, 195), depth))
        c = mix(mix(srgb(100, 190, 72), srgb(72, 162, 54), depth), lav, r)
    elif season == "summer":                                                 # sunflowers from afar
        head = {5: 1.0, 6: 1.0, 7: .85, 8: .45, 9: .15, 10: 0.0}
        h = (px * 7 + py * 13) % 11 / 11                                     # a fixed per-pixel texture
        if h < head.get(py, 0):
            c = mix((255, 210, 0), (255, 150, 0), (h * 3) % 1)
            if py >= 7 and (px + py * 2) % 5 == 0:
                c = (130, 70, 20)                                            # a brown centre here and there
        else:
            c = mix((70, 170, 40), (30, 110, 30), (py - 5) / 5)
    elif season == "autumn":                                                 # harvested: stubble, haystacks
        hs = HAYSTACKS.get((px, py))
        if hs is not None:                                                   # rust-orange, apart from the gold
            return (235, 135, 35) if hs else (190, 90, 20)
        # golden stubble rows over brown earth furrows (owner 2026-11-23: the two read as one mud)
        c = mix(mix((120, 70, 30), (100, 55, 25), depth), mix((235, 200, 95), (215, 175, 70), depth), r)
    else:                                                                    # snow, the furrows showing
        c = mix(mix((235, 240, 255), (210, 220, 245), depth), mix((200, 208, 232), (175, 185, 215), depth), r * .6)
    return mix(c, (170, 210, 240), max(0, 1 - depth * 3) * .2)               # haze far away


# the sails' speed by the weather: each quarter-turn step held, then a 100 ms crossfade to the next (the old timing)
MILL = (("!weather>=1", 400), ("weather>=1+!weather>=4", 200), ("weather>=4", 80))
SX, SY = HUB[0] - 2, HUB[1] - 2             # the sails' 5 x 5 box


def sail_sprite(sc, tod, hold):
    """the turning sails as one sprite: per step `hold` ms of the step, then 100 ms of the mix with the next one"""
    sh = od.SHADE.get(tod)

    def frame(step):
        sl = sails_at(step)
        out = {}
        for (x, y) in sl | {HUB}:
            c = HUB_C if (x, y) == HUB else SAIL_C
            out[(x - SX, y - SY)] = od.lc(mix(c, sh[0], sh[1]) if sh else c)
        return out

    def blend(a, b):
        out = {}
        for p in set(a) | set(b):
            ca, cb = a.get(p), b.get(p)
            if ca and cb:
                out[p] = tuple(round((u + v) / 2) for u, v in zip(ca[:3], cb[:3])) + (255,)
            else:
                out[p] = (ca or cb)[:3] + (128,)
        return out
    unit = math.gcd(hold, 100)
    phases = []
    for step in range(4):
        a, b = frame(step), frame((step + 1) % 4)
        phases += [a] * (hold // unit) + [blend(a, b)] * (100 // unit)
    rows = [[[ph.get((x, y), (0, 0, 0, 0)) for x in range(5)] for y in range(5)] for ph in phases]
    return sc.sprite(rows, phase_ms=unit)


def scene():
    sc = Scene(W, H, seed=15)
    # --- the sky and what passes behind the mill
    od.sky(sc, lambda x: HZ, z=0)
    od.clouds(sc, sc.layer("clouds", z=1), rows=((0.1, 2.8, 1.1), (1.6, 1.8, .6), (0.8, 2.2, .8)))
    od.overcast(sc, layer_z=2, heavy_rows=3)                 # the rain clouds stay above the field
    od.moon(sc, 2, 0, z=3)
    bolts = sc.layer("bolts", z=4)
    rain_far = sc.layer("rain-far", z=5)

    # --- the field and the tower (z 6), the evening / night shade (z 7)
    od.ground(sc, ground, z=6)

    # --- the sails, by the weather and the time of day
    mill = sc.layer("mill", z=8)
    for wcond, hold in MILL:
        for tod, tcond in od.TOD.items():
            sc.obj(sail_sprite(sc, tod, hold), mill, Still((SX, SY)), when=wcond + "+" + tcond, fade_ms=400,
                   motion="snap")

    # --- waves of wind light over the field by the weather (not on the snow)
    field = Mask([y >= 5 for y in range(H) for x in range(W)])
    od.wind_waves(sc, 9, field, (255, 245, 210), wavelength=2 * math.pi / .55, when="!season=winter")

    # --- birds, rain / snow in front (snow lies scattered over the field), lightning, brightness
    od.birds(sc, sc.layer("birds", z=10), rows=(0, 1, 2), seed=15)
    od.precip(sc, rain_far, sc.layer("rain", z=20), snow_on=Rect(0, 5, W, 6), land="scatter", max_lying=14)
    od.levels(sc)
    od.lightning(sc, bolts, sc.layer("light", z=22))
    sc.warmup(40000)
    return sc


if __name__ == "__main__":
    out = _P(__file__).resolve().parents[2] / ".build" / "scenes" / "13x11" / "field.lps"
    out.parent.mkdir(parents=True, exist_ok=True)
    scene().write(out)
    print(out)
