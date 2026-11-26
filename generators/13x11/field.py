#!/usr/bin/env python3
"""Field (2026-11-22: tulips + lavender-wind + sunflowers merged, owner): a field in rows to the
horizon, a windmill on the horizon turning its sails. By the season: spring - rows of lavender,
summer - sunflowers, autumn - a harvested field (golden stubble in rows, two haystacks), winter -
snow with the furrows showing. Waves of wind light run over the field (the owner liked them on
sakura's grass) - faint when calm, stronger with the weather level, none in winter; the sails
turn faster as the weather gets rougher. Sky, moon, clouds, rain clouds, rain / snow, lightning,
day / night brightness - by the values (scenery.py)."""
import sys
from pathlib import Path as _P
sys.path.insert(0, str(_P(__file__).resolve().parents[2] / "tools" / "lib"))
import math
from ledlib import W, H, mix, render_overlay, Anim, srgb, led
import scenery as sc

HZ = 4.5                                    # the horizon: the field from row 5
VX = 6.0                                    # vanishing point x
# the windmill (from tulips): crisp pixel art; the tower is part of the ground, the sails a layer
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


A = Anim("@ease linear\n@hold 0\n@fade 100\n")
sc.sky(A, lambda x: HZ)
sc.moon(A, 2, 0)
sc.clouds(A, rows=((0.1, 2.8, 1.1), (1.6, 1.8, .6), (0.8, 2.2, .8)))
sc.overcast(A, heavy_rows=3)                       # the rain clouds stay above the field
sc.ground(A, ground)                               # the field and the tower: in front of the clouds

# the sails: a quarter turn = 4 steps; the rougher the weather, the faster (variants: dusk / night)
A.layer("mill")
SHADE = {"evening": ((40, 20, 50), .35), "night": ((5, 8, 30), .35)}   # as the ground (scenery.SHADE)


def sail_frames(light):
    out = []
    for step in range(4):
        sl = sails_at(step)
        sh = SHADE.get(light)

        def smp(x, y, sl=sl, sh=sh):
            p = (round(x), round(y))
            c = HUB_C if p == HUB else SAIL_C if p in sl else None
            if c is None:
                return None
            return (mix(c, sh[0], sh[1]) if sh else c, 1.0)
        out.append(render_overlay(smp))
    return out


A.variants(("evening", sc.EVENING), ("night", sc.NIGHT))
MILL_NEXT = "mill-calm mill-windy mill-storm"
for nm, cond, hold in (("mill-calm", "!weather>=1", 400), ("mill-windy", "weather>=1+!weather>=4", 200),
                       ("mill-storm", "weather>=4", 80)):
    A.seg(nm, A.add(sail_frames("day"), f"--- hold {hold} fade 100", [f"--- hold {hold} fade 100"] * 4,
                    variants={"evening": sail_frames("evening"), "night": sail_frames("night")}), MILL_NEXT, when=cond)

# waves of wind light over the field (sakura's grass, owner: very nice): by the weather level
A.layer("wind", when="!season=winter")


def wind_frames(n, amp):
    out = []
    for k in range(n):
        a = 2 * math.pi * k / n

        def smp(x, y, a=a):
            if round(y) < HZ or (round(x), round(y)) in TOWER:
                return None
            w = max(0.0, math.sin(x * .55 - a + y * .35)) ** 3
            return ((255, 245, 210), amp * w) if w > .02 else None
        out.append(render_overlay(smp, floor=0))
    return out


WIND_NEXT = "wind-calm wind-breeze wind-strong"
A.seg("wind-calm", A.add(wind_frames(60, .12)), WIND_NEXT, when="!weather>=1")
A.seg("wind-breeze", A.add(wind_frames(40, .3)), WIND_NEXT, when="weather>=1+!weather>=4")
A.seg("wind-strong", A.add(wind_frames(25, .42)), WIND_NEXT, when="weather>=4")

sc.birds(A, (0, 1, 2), seed=15)
sc.precip(A)
A.write("field", "field (tulips + lavender + sunflowers): rows towards the horizon, a windmill on the horizon; in spring\n"
        "lavender, in summer sunflowers, in autumn a harvested field with haystacks, in winter snow; wind waves over the field and\n"
        "windmill sails follow the weather level; sky, moon, clouds, storm clouds, precipitation follow the flags")
