#!/usr/bin/env python3
"""Village (scene v2; 2026-11-22: village + winter-evening merged, owner): the big house of the village on the left
(red roof, ochre log walls, a window, a door), the fir of the winter evening on the right, a round crown cut by the
left edge, a meadow with a path. By the season: spring - fresh grass with flowers, summer - darker green, autumn -
faded grass, an orange crown, winter - snow on the roof and the ground, bare branches and a garland on the fir.
The old drawing is kept pixel for pixel (map states by season, the evening / night shade laid over it); the motion is
redone with the scene model:

- in the evening and at night the window glows warm and a TV flickers in it (per-pixel flicker over the palette of a
  "programme"; programmes switch by events), now and then the TV is off and a warm lamp shows;
- the garland bulbs (winter) wander over yellow / amber / orange / red, each on its own (flicker);
- waves of wind light run over the meadow by the weather level (not on the snow);
- a butterfly flits over the meadow on fine spring and summer days (a hovering object), swallows and other birds
  cross, laundry sways on a line while wash=true;
- the shared outdoor pieces (outdoors.py): sky by time and weather with twinkling stars, clouds, the moon by its
  phase, rain clouds, rain / snow at three depths (snow lies on the roof, the trees and the meadow), lightning by
  events, brightness by time and weather;
- warmup: the scene starts lived-in (a cloud on its way, snow lying).
Inventory and the check against the old scene: village.inventory.md."""
import sys
from pathlib import Path as _P
sys.path.insert(0, str(_P(__file__).resolve().parents[2] / "tools" / "lib"))
from ledlib import mix                                                   # noqa: E402
from scene import Scene, Range, Mask, Hover                              # noqa: E402
import outdoors as od                                                    # noqa: E402

W, H = 13, 11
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
MEADOW = {"spring": ((105, 210, 65), (70, 175, 40)), "summer": ((90, 200, 50), (60, 175, 35)),
          "autumn": ((175, 170, 65), (135, 130, 45)), "winter": ((225, 232, 250), (180, 192, 230))}
FLOWERS = {"spring": {(1, 10): (255, 140, 200), (2, 10): (255, 255, 230), (10, 10): (255, 230, 90), (12, 9): (255, 140, 200)},
           "summer": {(1, 10): (255, 80, 170), (2, 10): (255, 255, 230), (10, 10): (255, 80, 170), (12, 9): (255, 210, 0)},
           "autumn": {(2, 10): (230, 120, 20)}, "winter": {}}
CROWN = {"spring": (120, 215, 70), "summer": (40, 150, 45), "autumn": (240, 150, 20)}
BARE = {(1, 6): "b", (0, 5): "b", (2, 5): "b", (1, 4): "b", (0, 3): "s", (2, 4): "s"}   # winter: branches, snow
EVENING_NIGHT = "time=evening|night"


def ground(season, x, y, light):
    p = (round(x), round(y))
    ch = CELL.get(p)
    if ch == "O":
        return ((255, 200, 90), "lit") if light != "day" else WINDOW_DAY   # the lamp; the TV plays over it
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


# the TV "programmes" (from winter-evening), each in its own palette
TV_PALETTES = {
    "blue": [(150, 190, 255), (110, 160, 255), (190, 220, 255)],
    "crimson": [(255, 40, 110), (230, 20, 80), (255, 90, 150)],
    "violet": [(170, 70, 255), (130, 50, 230), (210, 120, 255)],
    "red": [(255, 50, 70), (255, 30, 50), (255, 90, 110)],
    "mixed": [(150, 190, 255), (255, 60, 140), (120, 255, 160), (255, 200, 80), (170, 80, 255)],
}
# the garland on the fir in winter (from winter-evening): bulbs always bright, the colours over
# yellow / amber / orange / red
BULBS = [(10, 4), (9, 5), (11, 6), (8, 7), (12, 7)]   # on the fir's pixels
PAL = [(255, 210, 40), (255, 160, 0), (255, 110, 10), (255, 40, 20)]
BASE = [0, 2, 3, 3, 1]


def px_of(cells):
    """{(x, y): rgba} -> a visible W*H RGBA list"""
    out = [(0, 0, 0, 0)] * (W * H)
    for (x, y), c in cells.items():
        out[y * W + x] = c
    return out


def tv_colours(pal):
    """a programme's palette at the old levels (.7..1): bright and dim shades alternating, so the flicker cuts in
    brightness as well as in colour (at most 8)"""
    out = []
    for c in pal:
        out += [od.lc(c), od.lc(tuple(v * .72 for v in c))]
    return out[:8]


def scene():
    sc = Scene(W, H, seed=13)
    # --- the sky and what passes behind the village
    od.sky(sc, lambda x: HZ, z=0)
    od.clouds(sc, sc.layer("clouds", z=1), rows=((0.4, 3.0, 1.0), (1.6, 2.2, .7), (0.0, 2.6, .9)), most=1)
    od.overcast(sc, layer_z=2, heavy_rows=4)
    od.moon(sc, 6, 0, z=3)
    bolts = sc.layer("bolts", z=4)
    rain_far = sc.layer("rain-far", z=5)

    # --- the house, the trees, the meadow (z 6) and the evening / night shade over them (z 7)
    _, _, day = od.ground(sc, ground, z=6)

    # --- waves of wind light over the meadow by the weather (not on the snow)
    meadow = Mask([y >= 9 and (x, y) not in CELL for y in range(H) for x in range(W)])
    od.wind_waves(sc, 8, meadow, (200, 245, 150), wavelength=10.5, when="!season=winter")

    # --- laundry on a line by the house while wash=true: the shirt and the towel sway
    laundry = sc.layer("laundry", z=9, when="wash", fade_ms=1500)
    line = {(x, 7): od.lc((200, 200, 205), .6) for x in (1, 2, 3)}
    cloth = {(2, 8): od.lc((40, 110, 255), .85), (3, 8): od.lc((255, 120, 190), .85)}
    laundry.state(px_of({**line, **cloth}))
    laundry.sway(list(cloth), amp_px=.3, period_ms=Range(1600, 2400))
    laundry.flicker(list(cloth), strength=.2, period_ms=Range(1600, 2400))

    # --- the window in the evening and at night: a TV (programmes by events) or, now and then, a warm lamp
    sc.var("prog", 0)
    sc.var("lamp", 0)
    names = list(TV_PALETTES)
    for i in range(1, len(names)):
        sc.event(Range(6000, 24000), "prog", i, rise_ms=0, hold=Range(3000, 6000), fall_ms=0, when=EVENING_NIGHT)
    sc.event(Range(30000, 70000), "lamp", 1, rise_ms=0, hold=Range(4000, 20000), fall_ms=0, when=EVENING_NIGHT)
    for i, nm in enumerate(names):
        cols = tv_colours(TV_PALETTES[nm])
        prog = "!prog>0.5" if i == 0 else f"prog>{i - .5}" + ("" if i == len(names) - 1 else f"+!prog>{i + .5}")
        tv = sc.layer(f"tv-{nm}", z=10, when=EVENING_NIGHT + "+!lamp+" + prog, fade_ms=0)
        tv.state(px_of({TV_WIN: cols[0]}))
        tv.flicker(TV_WIN, colours=cols, period_ms=Range(700, 1800))
    lamp = sc.layer("lamp", z=10, when=EVENING_NIGHT + "+lamp", fade_ms=600)
    lamp.state(px_of({TV_WIN: od.lc(tuple(v * .75 for v in (255, 170, 60)))}))

    # --- the garland on the fir (winter): every bulb wanders over the palette on its own
    gar = sc.layer("garland", z=11, when="season=winter", fade_ms=3000)
    gar.state(px_of({p: od.lc(PAL[b]) for p, b in zip(BULBS, BASE)}))
    gar.flicker(BULBS, colours=[od.lc(c) for c in PAL], period_ms=Range(1800, 4500))

    # --- a butterfly flitting over the meadow on fine spring and summer days
    bfly = sc.layer("butterfly", z=12, when=od.OUTDOORS + "+!season=autumn|winter", fade_ms=1500)
    spr = sc.sprite([[[od.lc((255, 170, 230))]], [[od.lc((255, 240, 225))]]], phase_ms=200)
    sc.obj(spr, bfly, Hover([(6, 9), (8, 10), (9, 9), (7, 9), (3, 9), (11, 10), (2, 9), (10, 9), (5, 10)],
                            speed=1.5, dwell=Range(300, 1500), leave_chance=.12, away=Range(6000, 16000)),
           motion="snap")

    # --- birds, rain / snow in front (snow lies on the top of every column), lightning, brightness
    od.birds(sc, sc.layer("birds", z=13), rows=(0, 1, 2, 3), seed=13,
             kinds=("swallow", "sparrows", "swallow", "pair", "crow", "single", "flock"))
    winter = day["winter"]
    tops = [(x, min(y for y in range(H) if winter[y * W + x][3] == 255)) for x in range(W)]
    od.precip(sc, rain_far, sc.layer("rain", z=20), snow_on=tops, max_lying=10)
    od.levels(sc)
    od.lightning(sc, bolts, sc.layer("light", z=22))
    sc.warmup(40000)
    return sc


if __name__ == "__main__":
    out = _P(__file__).resolve().parents[2] / ".build" / "scenes" / "13x11" / "village.lps"
    out.parent.mkdir(parents=True, exist_ok=True)
    scene().write(out)
    print(out)
