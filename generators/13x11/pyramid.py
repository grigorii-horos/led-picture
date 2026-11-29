#!/usr/bin/env python3
"""Pyramid (2026-11-29): a pyramid is built in Egypt by the real time of day.

- the sky, sun, moon and stars follow `time` and `weather` (outdoors.py); sand, a strip of the Nile with a shimmer,
  a palm on each side;
- the building runs as one variable `b` (one event, about 40 min): it starts only in the morning or by day, so it
  is done before night; between two buildings (and all evening and night) the finished pyramid stands with a gilded
  capstone that glints, a caravan passes now and then, at night the workers sit at a campfire in front of it;
- a building: a sandstorm blows in from the left, the old pyramid sinks under it, the storm clears over an empty site,
  then two teams (left and right) haul blocks up the steps and the pyramid grows 9-7-5-3-1, a block (or a pair, one
  per side) at a time, bottom row first, from the middle outwards;
- `b` runs once from 0 up to TO and drops back to 0 at the end (the rest = the finished pyramid, so the drop shows
  nothing): 0 .. GONE the storm blows in, at GONE the blocks are gone, at CLEAR it clears, STEPS[i] puts step i.
  A scene has at most 32 condition literals, so the steps are 15 (a pair per step), not 25 single blocks."""
import random
import sys
from pathlib import Path as _P
sys.path.insert(0, str(_P(__file__).resolve().parents[2] / "tools" / "lib"))
from ledlib import mix                                                   # noqa: E402
from scene import Scene, Range, Pass, Plane, Rect                       # noqa: E402
import outdoors as od                                                    # noqa: E402

W, H = 13, 11
BASE_Y, BASE_X = 8, 2                     # the bottom row of the pyramid: y 8, x 2..10
ROWS = [9, 7, 5, 3, 1]
CX = 6
UNIT_MS = 150000                          # one step of `b` (a block or a pair) about every 2.5 min
GONE, CLEAR, FIRST = .15, .35, .6          # storm: blocks gone, storm clears, the first block
STAND = Range(10 * 60000, 25 * 60000)     # the finished pyramid stands this long by day before the next storm
DAYTIME = "!time=evening|night"

LIT, SHADE = (235, 195, 125), (185, 140, 85)    # the sunlit (left) and the shadow (right) face
GOLD = (255, 215, 90)
SAND, SAND_DARK = (225, 185, 120), (195, 155, 95)
NILE = (55, 115, 200)
TRUNK, FROND = (110, 75, 40), (40, 140, 50)
PALMS = {(0, 6): TRUNK, (0, 7): TRUNK, (0, 8): TRUNK, (0, 5): FROND, (1, 5): FROND, (1, 6): FROND,
         (12, 7): TRUNK, (12, 8): TRUNK, (11, 6): FROND, (12, 6): FROND, (11, 7): FROND}
TOD_SHADE = {"evening": ((40, 20, 50), .35, "time=evening"), "night": ((5, 8, 30), .55, "time=night")}


def horizon(x):
    return 8.5


def ground(season, x, y):
    px, py = round(x), round(y)
    if (px, py) in PALMS:
        return PALMS[(px, py)]
    if py >= 10:
        return NILE
    if py >= 9:
        return SAND_DARK if px in (3, 8) else SAND
    return None


def steps():
    """the steps: [(row, [x, ...])], bottom row first, each row from the middle out, a pair (left and right) at a
    time"""
    out = []
    for r, w in enumerate(ROWS):
        x0 = CX - w // 2
        out.append((r, [CX]))
        for d in range(1, w // 2 + 1):
            out.append((r, [CX - d, CX + d]))
    return out


def face(x):
    return LIT if x <= CX else SHADE


def thresholds(n, rng):
    """the `b` value at which each step is placed: one unit apart, give or take a third (irregular hauling)"""
    return [round(FIRST + i + (rng.uniform(-.3, .3) if i else 0), 2) for i in range(n)]


def worker_sprite(sc):
    return sc.sprite([[[od.lc((85, 50, 30))]]])


def scene():
    rng = random.Random(29)
    sc = Scene(W, H, seed=29)
    sc.var("b", 0)
    st = steps()
    ks = thresholds(len(st), rng)
    to = ks[-1] + 1.0
    sc.event(STAND, "b", to, rise_ms=round(to * UNIT_MS), hold=0, fall_ms=0, when=DAYTIME, after_end=True)

    # --- the sky, the moon, the ground (sand, the Nile, palms) with its own evening / night shade
    od.sky(sc, horizon, z=0)
    od.clouds(sc, sc.layer("clouds", z=1), rows=((0.6, 2.6, .9), (1.8, 2.0, .6)))
    od.moon(sc, 10, 1, z=2)
    od.ground(sc, ground, z=3)
    water = sc.layer("nile", z=5)
    water.state([(0, 0, 0, 0)] * (W * H))
    water.wave(Rect(0, 10, W, 1), "right", speed=1.2, width=3, colour=od.lc((150, 200, 255), .35, floor=0))

    # --- the pyramid: one small layer per step, shaded by the time of day; it shows at rest (the finished one) and
    # from its threshold on, and sinks under the storm (GONE)
    for i, ((r, xs), k) in enumerate(zip(st, ks)):
        y = BASE_Y - r
        x0, x1 = min(xs), max(xs)
        L = sc.layer(f"step{i}", z=6, when=f"!b>={GONE},b>={k}", fade_ms=2500, size=(x1 - x0 + 1, 1), at=(x0, y))
        for nm, cond in (("night", "time=night"), ("evening", "time=evening"), ("day", None)):   # the first that holds wins
            px = [(0, 0, 0, 0)] * (x1 - x0 + 1)
            for x in xs:
                c = face(x)
                if nm != "day":
                    c = mix(c, TOD_SHADE[nm][0], TOD_SHADE[nm][1])
                px[x - x0] = od.lc(c)
            L.state(px, when=cond, fade_ms=3000)
    # the gilded capstone of the finished pyramid glints
    tip_y = BASE_Y - len(ROWS) + 1
    cap = sc.layer("cap", z=7, when="!b", fade_ms=4000, size=(1, 1), at=(CX, tip_y))
    cap.state([od.lc(mix(GOLD, (5, 8, 30), .5))], when="time=night")
    cap.state([od.lc(mix(GOLD, (40, 20, 50), .3))], when="time=evening")
    cap.state([od.lc(GOLD)])
    cap.flicker([(CX, tip_y)], strength=.5, period_ms=Range(1500, 4000))

    # --- at night the workers sit at a campfire on the sand in front of the pyramid (owner 2026-11-29); it lights the
    # foot of the pyramid, single sparks rise over its face
    FIRE = (CX, 9)
    camp = sc.layer("camp", z=8, when="time=night", fade_ms=4000)
    cp = [(0, 0, 0, 0)] * (W * H)
    cp[FIRE[1] * W + FIRE[0]] = od.lc((255, 140, 40))
    for x in (4, 8, 9):                                         # the men round the fire, lit on the side that faces it
        cp[FIRE[1] * W + x] = od.lc((60, 30, 15), floor=0)
    camp.state(cp)
    camp.flicker([FIRE], colours=[od.lc((255, 80, 15)), od.lc((255, 150, 40)), od.lc((255, 200, 90))],
                 period_ms=Range(120, 350))
    camp.glow([FIRE], radius=1, strength=.15)
    sparks = sc.layer("sparks", z=9)
    sc.particles([od.lc((255, 170, 60), floor=0), od.lc((255, 220, 120), floor=0)], [Plane(sparks)], rate=.35,
                 velocity=Range(-1.8, -1.1), drift=.1, wobble=.3, life=Range(1800, 3200), area=Rect(FIRE[0], FIRE[1] - 1, 1, 1),
                 max_alive=5, motion="snap", when="time=night")

    # --- the teams: for the row being built, haulers come up the steps on each side with a block and walk back
    # without one (by day and at dusk, not at night)
    walk = worker_sprite(sc)
    crew = sc.layer("crew", z=10)
    starts = [next(i for i, (r, _) in enumerate(st) if r == row) for row in range(len(ROWS))]
    for row in range(len(ROWS)):
        lo = CLEAR if row == 0 else ks[starts[row]]
        cond = f"b>={lo}" + (f"+!b>={ks[starts[row + 1]]}" if row + 1 < len(ROWS) else "") + "+!time=night"
        y = BASE_Y - row
        for side in (-1, 1):
            # a man climbs the steps on the diagonal x + y = 9 (left) / x - y = 3 (right) to stand beside the row,
            # lingers there a moment (a short stretch along the row) and walks back down and away
            man = (1 + row, y) if side < 0 else (11 - row, y)
            far = -2 if side < 0 else W + 1
            foot = (1, BASE_Y) if side < 0 else (11, BASE_Y)
            path = [(far, BASE_Y), foot, man, (man[0] - side * .4, y), man, foot, (far, BASE_Y)]
            for n, (sp, pause) in enumerate(((Range(.5, .8), Range(3000, 9000)), (Range(.6, .9), Range(8000, 20000)))):
                sc.obj(walk, crew, Pass(path, speed=sp, dir="fwd", pause=pause), when=cond, fade_ms=1500,
                       motion="snap")

    # --- a caravan passes the finished pyramid now and then, by day
    camel = od.lc((160, 110, 60))
    rider = od.lc((235, 235, 240))
    t = (0, 0, 0, 0)
    cam = sc.sprite([[[t, rider, t, t], [camel, camel, camel, camel]], [[t, rider, t, t], [camel, camel, camel, t]]],
                    phase_ms=400)
    sc.obj(cam, sc.layer("caravan", z=11), Pass([(-5, 8), (W + 1, 8)], speed=.6, pause=Range(60000, 180000)),
           when=f"!b+{DAYTIME}", fade_ms=2000, motion="snap")

    # --- the sandstorm: a sand veil and streaks blowing right while b is between 0 and CLEAR
    storm = f"b+!b>={CLEAR}"
    veil = sc.layer("storm", z=20, when=storm, fade_ms=6000)
    veil.state([od.lc((215, 170, 105), .8, floor=0)] * (W * H))
    veil.wave(Rect(0, 0, W, H), "right", speed=6, width=4, colour=od.lc((245, 210, 150), .9, floor=0))
    gust = sc.layer("gust", z=21)
    sc.particles([od.lc((250, 220, 160), .9, floor=0), od.lc((200, 150, 90), .8, floor=0)],
                 [Plane(gust, share=2, speed=1, bright=.8), Plane(gust, share=1, speed=1.5, bright=1)],
                 rate=14, velocity=Range(7, 11), drift=.4, wobble=.3, max_alive=40, when=storm, axis="x")

    od.levels(sc)
    sc.warmup(30000)
    return sc


if __name__ == "__main__":
    out = _P(__file__).resolve().parents[2] / ".build" / "scenes" / "13x11" / "pyramid.lps"
    out.parent.mkdir(parents=True, exist_ok=True)
    scene().write(out)
    print(out)
