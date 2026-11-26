#!/usr/bin/env python3
"""Village (2026-11-22: village + winter-evening merged, owner): the big house of the village on
the left (red roof, cream walls, two windows, a door), the fir of the winter evening on the right
(where the tree and the small house were), a fence; a meadow. By the season: spring - fresh grass
with flowers, summer - sunflowers by the fence, autumn - faded grass, dry stalks, winter - snow on
the roof and the ground and a garland on the fir. In the evening and at night one window glows
warm and a TV flickers in the other (every season). Waves of wind over the grass by the weather
level, butterflies and swallows on fine days, laundry while wash=true. Sky, moon, clouds, rain
clouds, rain / snow, lightning, day / night brightness - by the values (scenery.py)."""
import sys
from pathlib import Path as _P
sys.path.insert(0, str(_P(__file__).resolve().parents[2] / "tools" / "lib"))
import math
import random
from ledlib import W, H, mix, render_overlay, Anim, EMPTY, sprite, butterfly as butterfly_clip
import scenery as sc

HZ = 8.5                                          # the meadow from row 9
# the village drawn pixel by pixel (owner 2026-11-22: think in pixels, not pictures): every
# pixel's role from this map; '.' = sky / meadow by the row
MAP = ["............."
       , "............."
       , "............."
       , "XX........E.."
       , "XXX..R...EEE."
       , "XXX.RRR..EEE."
       , "XX.RRRRREEEEE"
       , "T...WOW.EEEEE"
       , "T...WDW...T.."
       , ".....P......."
       , "....PPP......"]
# X: a round crown on the left, cut by the edge (owner 2026-11-22), T trunks, P a path to the door
# (earth, apart from the grass; the sunflowers over a fence read as a 2x2 square - gone, owner)
CELL = {(x, y): ch for y, row in enumerate(MAP) for x, ch in enumerate(row) if ch != "."}
ROOF, SNOW_ROOF = (230, 35, 20), (220, 228, 248)
WALL = (185, 135, 45)                             # ochre logs: apart from the red roof and the snow
WINDOW_DAY, DOOR = (90, 190, 255), (90, 45, 20)
FIR, FIR_TRUNK_C = (25, 115, 50), (90, 55, 35)
TV_WIN = (5, 7)                                   # one window in the middle: the TV or a warm lamp
HOUSE = {p for p, ch in CELL.items() if ch in "RWOD"}
MEADOW = {"spring": ((105, 210, 65), (70, 175, 40)), "summer": ((90, 200, 50), (60, 175, 35)),
          "autumn": ((175, 170, 65), (135, 130, 45)), "winter": ((225, 232, 250), (180, 192, 230))}
FLOWERS = {"spring": {(1, 10): (255, 140, 200), (2, 10): (255, 255, 230), (10, 10): (255, 230, 90), (12, 9): (255, 140, 200)},
           "summer": {(1, 10): (255, 80, 170), (2, 10): (255, 255, 230), (10, 10): (255, 80, 170), (12, 9): (255, 210, 0)},
           "autumn": {(2, 10): (230, 120, 20)}, "winter": {}}
CROWN = {"spring": (120, 215, 70), "summer": (40, 150, 45), "autumn": (240, 150, 20)}
BARE = {(1, 6): "b", (0, 5): "b", (2, 5): "b", (1, 4): "b", (0, 3): "s", (2, 4): "s"}   # winter: branches, snow


def in_fir(x, y):
    return CELL.get((round(x), round(y))) == "E"


def ground(season, x, y, light):
    p = (round(x), round(y))
    ch = CELL.get(p)
    if ch == "O":
        return ((255, 200, 90), "lit") if light != "day" else WINDOW_DAY   # the lamp; the TV layer plays over it
    if ch == "R":
        if season != "winter":
            return ROOF
        # snow on the roof stays pale at dusk / night - it catches the moonlight (under the night
        # shade it went the colour of the sky, owner)
        return {"night": ((125, 135, 180), "lit"), "evening": ((190, 180, 210), "lit")}.get(light, SNOW_ROOF)
    if ch == "W":
        return WALL
    if ch == "D":
        return DOOR
    if ch == "E":
        return FIR
    if ch == "T":
        return FIR_TRUNK_C
    if ch == "X":                                 # the left tree's crown by the season
        if season == "winter":
            b = BARE.get(p)
            return None if b is None else (80, 55, 35) if b == "b" else (230, 236, 252)
        return CROWN[season]
    if ch == "P":                                 # the path: earth; in winter trodden grey snow
        return (150, 160, 190) if season == "winter" else (150, 95, 45)
    if p[1] < HZ:
        return None
    f = FLOWERS[season].get(p)
    if f:
        return f
    a, b = MEADOW[season]
    return mix(a, b, (p[1] - HZ) / 3)


A = Anim("@ease linear\n@hold 0\n@fade 100\n")
sc.sky(A, lambda x: HZ)
sc.moon(A, 6, 0)
sc.clouds(A, rows=((0.4, 3.0, 1.0), (1.6, 2.2, .7), (0.0, 2.6, .9)), layers=1)
sc.overcast(A, heavy_rows=4)
sc.ground(A, ground)                              # the house, the fir, the meadow: in front of the clouds

# waves of wind light over the meadow, by the weather level (not on the snow)
A.layer("wind", when="!season=winter")


def wind_frames(n, amp):
    out = []
    for k in range(n):
        a = 2 * math.pi * k / n

        def smp(x, y, a=a):
            p = (round(x), round(y))
            if p[1] < 9 or p in CELL:
                return None
            w = max(0.0, math.sin(x * .6 - a + y * .4)) ** 3
            return ((200, 245, 150), amp * w) if w > .02 else None
        out.append(render_overlay(smp, floor=0))
    return out


WIND_NEXT = "wind-calm wind-breeze wind-strong"
A.seg("wind-calm", A.add(wind_frames(60, .12)), WIND_NEXT, when="!weather>=1")
A.seg("wind-breeze", A.add(wind_frames(40, .3)), WIND_NEXT, when="weather>=1+!weather>=4")
A.seg("wind-strong", A.add(wind_frames(25, .42)), WIND_NEXT, when="weather>=4")

sc.birds(A, (0, 1, 2, 3), seed=13, kinds=("swallow", "sparrows", "swallow", "pair", "crow", "single", "flock"))
A.layer("butterfly", when=sc.OUTDOORS + "+season=spring|summer")
A.seg("no-butterfly", A.add([EMPTY], "--- hold 6000±4000 fade 600"), "no-butterfly:1 butterfly-a:2")
A.seg("butterfly-a", butterfly_clip(6.5, 9.6, [("x", 1.2, 9), ("x", .3, 1.7), ("y", .3, 5), ("y", .15, 1.3)], 12,
                                    cols=((255, 170, 230), (255, 255, 255)), fade=600), "no-butterfly")

# the TV in the right window in the evening and at night, every season (from winter-evening):
# "programmes" of 3-6 s, each in its own palette, sometimes a warm lamp instead
TV_PALETTES = {
    "blue": [(150, 190, 255), (110, 160, 255), (190, 220, 255)],
    "crimson": [(255, 40, 110), (230, 20, 80), (255, 90, 150)],
    "violet": [(170, 70, 255), (130, 50, 230), (210, 120, 255)],
    "red": [(255, 50, 70), (255, 30, 50), (255, 90, 110)],
    "mixed": [(150, 190, 255), (255, 60, 140), (120, 255, 160), (255, 200, 80), (170, 80, 255)],
}


def window_frames(cols_lvls):
    out = []
    for col, lvl in cols_lvls:
        out.append(render_overlay(lambda x, y, col=col, lvl=lvl: (tuple(v * lvl for v in col), 1.0)
                                  if (round(x), round(y)) == TV_WIN else None))
    return out


def programme(palette, seed, secs):
    rng = random.Random(seed)
    seq = []
    while len(seq) < secs * 10:
        n, col, lvl = rng.randint(3, 8), rng.choice(palette), rng.uniform(.7, 1)
        seq += [(col, lvl)] * n
    return window_frames(seq[:secs * 10])


A.layer("tv", when="time=evening|night")
names = list(TV_PALETTES)
for i, (name, pal) in enumerate(TV_PALETTES.items()):
    nxt = " ".join(f"tv-{m}:2" for m in names if m != name) + " lamp:1"
    A.seg(f"tv-{name}", A.add(programme(pal, 40 + i, 3 + i % 4),
                              props=["--- fade 0"] + ["--- hold 0 fade 100"] * (10 * (3 + i % 4) - 1)), nxt)
A.seg("lamp", A.add(window_frames([((255, 170, 60), .75)]), "--- hold 12000±8000 fade 600"),
      " ".join(f"tv-{m}:1" for m in names))

# the garland on the fir in winter (from winter-evening): bulbs always bright, the colours play
# over yellow / amber / orange / red - a flow, a step, random
BULBS = [(10, 4), (9, 5), (11, 6), (8, 7), (12, 7)]   # on the fir's pixels
PAL = [(255, 210, 40), (255, 160, 0), (255, 110, 10), (255, 40, 20)]
BASE = [0, 2, 3, 3, 1]


def pal_at(ph):
    ph %= len(PAL)
    i = int(ph)
    return mix(PAL[i], PAL[(i + 1) % len(PAL)], ph - i)


def garland(phases):
    return sprite({p: pal_at(ph) for p, ph in zip(BULBS, phases)})


_gr = random.Random(31)
RND = [[_gr.randrange(len(PAL)) for _ in BULBS] for _ in range(12)]
A.layer("garland", when="season=winter")
A.seg("garland-flow", A.add([garland([BASE[i] + len(PAL) * k / 80 for i in range(len(BULBS))]) for k in range(80)],
                            props=["--- hold 0 fade 100"] * 80), "garland-flow:2 garland-step:1 garland-random:1")
A.seg("garland-step", A.add([garland([BASE[i] + (k // 6) * (1 if i % 2 else -1) for i in range(len(BULBS))]) for k in range(54)],
                            props=["--- hold 0 fade 100"] * 54), "garland-flow")
A.seg("garland-random", A.add([garland(BASE if k < 5 or k >= 55 else RND[k // 5]) for k in range(60)],
                              props=["--- hold 0 fade 100"] * 60), "garland-flow")


def laundry_frames():
    """A line by the house with a blue shirt and a pink towel swaying (while wash=true)."""
    out = []
    for k in range(20):
        sw = math.sin(2 * math.pi * k / 20)

        def s(x, y, sw=sw):
            px, py = round(x), round(y)
            if py == 7 and 1 <= px <= 3:            # the line from the tree to the house
                return ((200, 200, 205), .6)
            if py == 8 and px == 2:
                return ((40, 110, 255), .85 + .15 * sw)
            if py == 8 and px == 3:
                return ((255, 120, 190), .85 - .15 * sw)
            return None
        out.append(render_overlay(s))
    return out


A.layer("laundry", when="wash")
A.seg("laundry", A.add(laundry_frames()))
sc.precip(A)
A.write("village", "village (village + winter-evening): a big house, a spruce on the right, a fence, a meadow; in spring flowers, in summer\n"
        "sunflowers by the fence, in autumn withered grass, in winter snow and a garland on the spruce; in the evening and at night a window is lit,\n"
        "in another a TV flickers; wind waves over the grass, butterflies, swallows, laundry; weather - follows the flags")
