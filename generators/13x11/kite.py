#!/usr/bin/env python3
"""Kite (2026-11-18, the first scene made for flags): a kid on a hill flies a kite, a tree cut
by the right edge. Everything follows the flags (scenery.py): the sky by time of day and
weather, the moon at night, the ground and the tree by season, rain / snow, clouds, birds.
The kite flies only when it is light and dry; with wind > 6 m/s it swings wider and faster."""
import sys
from pathlib import Path as _P
sys.path.insert(0, str(_P(__file__).resolve().parents[2] / "tools" / "lib"))
import math
from ledlib import W, H, mix, render_overlay, Anim
import scenery as sc

F = 200                                     # 20 s per kite loop, 100 ms frames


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


HAND = (4.0, 6.0)
KID = {(3, 6): (255, 190, 140), (3, 7): (40, 90, 255)}       # head, shirt (stands on the hilltop)
KITE = {(0, -1): (255, 40, 40), (-1, 0): (255, 40, 40), (0, 0): (255, 220, 0), (1, 0): (40, 120, 255),
        (0, 1): (255, 40, 40)}


def kite_frames(windy):
    out = []
    for k in range(F):
        t = k / 10
        a, b = (1.6, .5) if windy else (.8, .3)
        px_, py_ = (5.0, 2.5) if windy else (10.0, 5.0)        # periods (s), whole loops in 20 s
        kx = 8.5 + a * math.sin(2 * math.pi * t / px_) + b * math.sin(2 * math.pi * t / (px_ / 4))
        ky = (2.0 if windy else 2.6) + (.6 if windy else .4) * math.sin(2 * math.pi * t / py_)
        kx, ky = round(kx), round(ky)                          # crisp kite on whole pixels
        tail = []
        for i in range(1, 5):                                  # the tail streams away from the wind
            tx = kx - i * (.9 if windy else .4) + .5 * math.sin(2 * math.pi * t + i * 1.3)
            tail.append(((round(tx), ky + 1 + i), (255, 60, 60) if i % 2 else (255, 220, 0)))
        sx0, sy0, sx1, sy1 = HAND[0], HAND[1], kx, ky + 1

        def s(x, y, kx=kx, ky=ky, tail=tail, sx1=sx1, sy1=sy1):
            p = (round(x), round(y))
            if p in KID:
                return (KID[p], 1.0)
            d = (p[0] - kx, p[1] - ky)
            if d in KITE:
                return (KITE[d], 1.0)
            for tp, tc in tail:
                if p == tp:
                    return (tc, .85)
            # the string: a faint straight line from the hand to the kite
            vx, vy = sx1 - sx0, sy1 - sy0
            u = max(0.0, min(1.0, ((x - sx0) * vx + (y - sy0) * vy) / (vx * vx + vy * vy)))
            dist = math.hypot(x - sx0 - u * vx, y - sy0 - u * vy)
            return ((235, 235, 240), .45) if dist < .3 else None
        out.append(render_overlay(s))
    return out


A = Anim("@ease linear\n@hold 0\n@fade 100\n")
sc.sky(A, hill)
sc.moon(A, 9, 1)
sc.clouds(A)
sc.overcast(A)                            # rain clouds by the weather, the moon behind them
sc.ground(A, ground)
A.layer("kite", when=sc.OUTDOORS)
A.variants(("windy", "weather=1"))                # a breeze: the same moment, swinging wider
A.seg("kite", A.add(kite_frames(False), variants={"windy": kite_frames(True)}))
sc.birds(A, (0, 1, 2), seed=31)
sc.precip(A)
A.write("kite", "kite: a child on a hill flies a kite, a tree on the right cut off by the edge; everything follows\n"
        "the flags - sky by time of day and weather, moon at night by phase, ground and tree by season,\n"
        "rain / snow, clouds, birds; the kite only when it is light and dry, sways more in the wind")
