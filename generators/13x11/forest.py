#!/usr/bin/env python3
"""Forest (scene v2; remake of the static 'forest' from the first slideshow): blue sky with a sun, two fir trees
drawn on the pixel grid (rows 1-1-3-3-5-5 wide), a big near fir on the right cut by the screen edge (objects may be
cut by the edges, owner), grass below. By the season: spring - fresh grass with a few flowers, summer - dark grass (the
old drawing), autumn - faded grass, winter - snow on the ground and on the tiers of the firs:

- wind light runs over the crowns: calm usually, now and then a windy minute (an event; always windy at weather
  >= 4) with stronger, faster light, eased in and out over 4 s; not on the snow;
- by day the sun's glow breathes (a sprite on the sky, 10 s), the clouds drift over it; at sunrise and sunset it stands
  low between the trees; at night the moon and stars;
- pairs and flocks of birds fly in front of the trees (two sets, one bird at a time), a squirrel runs across the
  grass either way or stops in the middle flicking its tail, a butterfly flutters between the left trunks or by
  the middle trunk (events, spring and summer) - only while it is light and dry;
- the shared outdoor pieces (outdoors.py): sky by time and weather, clouds, the moon by its phase, rain clouds, rain /
  snow at three depths over the whole width (snow lies on the fir tops and the grass), lightning by events, the shade
  of the evening and the night, brightness by time and weather;
- warmup: the scene starts lived-in (a cloud on its way, snow lying).
Inventory and the check against the old scene: forest.inventory.md."""
import math
import sys
from pathlib import Path as _P
sys.path.insert(0, str(_P(__file__).resolve().parents[2] / "tools" / "lib"))
from ledlib import mix, smooth, render                                   # noqa: E402
from scene import Scene, Range, Mask, Pass, Hover, Still, main  # noqa: E402
import outdoors as od                                                    # noqa: E402

W, H = 13, 11
GROUND = 9                                  # grass from this row
# fir trees: (centre x, top y, colour top, colour bottom); half-width = rows below top // 2
# each tree its own green so they don't merge: far left lighter, middle deeper
FIRS = [(2, 3, (90, 200, 60), (60, 170, 45)), (6, 1, (15, 125, 40), (5, 95, 30))]   # middle: deeper green (owner)
# crowns end a row above the grass, trunks show under every tree (the near one is
# 2 px wide, its right half off-screen)
TRUNKS = {(2, 8), (6, 8), (12, 8)}
# the near one: centre off-screen on the right, wider steps, darker (closer, in shade)
BIG = (13, 0, (15, 95, 35), (5, 65, 25))
# row 5 between the two left trees read as one flat run of 3 leaf pixels: its middle one
# a bit bluer separates the trees (owner)
GAP = {(4, 5)}
SUN = (3, 1)                                # left, clear of the big tree (owner)
SQUIRREL_C, TAIL_C = (230, 110, 25), (180, 80, 20)
BFLY = ((255, 245, 150), (255, 255, 230))   # the butterfly's two colours, 200 ms each
# the ground by season; summer dark, as in the first version (owner); winter since 2026-12-22 (owner: it snowed over
# green grass)
GRASS = {"spring": ((70, 170, 45), (40, 125, 28)), "summer": ((25, 95, 15), (15, 75, 10)),
         "autumn": ((170, 155, 58), (120, 105, 40)), "winter": ((232, 238, 252), (200, 212, 240))}
FLOWERS = {(4, 10): (255, 255, 235), (8, 9): (255, 215, 40), (10, 10): (255, 255, 235)}      # spring
# the haze of the forest behind, in the gap under the crowns (so it does not read as open sky, owner)
HAZE = {"spring": (50, 155, 115), "summer": (40, 150, 120), "autumn": (125, 120, 85), "winter": (95, 125, 175)}
SNOW_TIER = (225, 232, 250)
INSECTS = "+!season=autumn|winter"          # the butterfly's months, as in village
GLOW_PHASES = 40                            # the sun's breath: 40 steps of 250 ms = the old 10 s


def fir(px, py, cx, top, extra=0):
    """Rows widen by 2 every 2 rows (1-1-3-3-5-5); extra = wider for the near tree."""
    d = py - top
    return d >= 0 and py < GROUND - 1 and abs(px - cx) <= d // 2 + extra


def crown_px(px, py):
    """the crowns the wind light runs over (the old condition)"""
    return py < GROUND - 1 and (any(fir(px, py, fx, ft) for fx, ft, *_ in FIRS) or fir(px, py, 13, 0, 1))


def tree_px(px, py):
    return (any(fir(px, py, fx, ft) for fx, ft, *_ in FIRS) or fir(px, py, 13, 0, 1)
            or (px, py) in TRUNKS or (px, py) == (0, 6))


def sky_px(px, py):
    return py < 6 and not tree_px(px, py)   # clouds only over open sky (over the sun too)


def snowy(px, py, cx, top, extra=0):
    """winter: the snow on a fir: its tip and the ends of each tier's upper row (the middle stays green, so the tree
    does not turn into stripes)"""
    d = py - top
    return d % 2 == 0 and abs(px - cx) >= d // 2 + extra - (1 if extra else 0)


def clear_sky(y):
    return mix(*od.SKIES["clear"][:2], y / GROUND)


def ground(season, x, y):
    """the firs, the trunks, the haze between them and the grass by season (None: open sky)"""
    px, py = x, y = round(x), round(y)                 # by the pixel centre: crisp edges
    if sky_px(px, py):
        return None
    winter = season == "winter"
    # low down the sky fades into the haze of the forest behind
    c = mix(clear_sky(y), HAZE[season], smooth(min(1.0, max(0.0, (y - 5.5) / 3))))
    if py >= GROUND:
        c = mix(*GRASS[season], (py - GROUND) / 1.5)
        if season == "spring":
            c = FLOWERS.get((px, py), c)
    for cx, top, c0, c1 in FIRS:
        if fir(px, py, cx, top):
            c = mix(c0, c1, (py - top) / (GROUND - top))
            if winter and snowy(px, py, cx, top):
                c = SNOW_TIER
            elif (py - top) % 2 == 0:
                c = mix(c, (200, 255, 150), .2)                                  # lit top of each tier
    if (px, py) == (0, 6):                                                         # soften the left tree's edge
        c = mix(mix(FIRS[0][2], FIRS[0][3], 3 / 6), (60, 150, 210), .45)
    if (px, py) in GAP:
        c = mix(c, (60, 150, 210), .45)                                           # bluer: where the two left trees meet
    if (px, py) in TRUNKS:
        c = (95, 45, 15)                                                           # a touch darker (owner)
    cx, top, c0, c1 = BIG
    if fir(px, py, cx, top, extra=1):
        c = mix(c0, c1, (py - top) / GROUND)
        if winter and snowy(px, py, cx, top, extra=1):
            c = SNOW_TIER
        elif (py - top) % 2 == 0:
            c = mix(c, (150, 230, 120), .15)
    return c


def sun_sprite(sc):
    """the sun with its breathing glow: the open sky it lights, a phase per 250 ms (10 s round)"""
    def frame(breath):
        glow = 1.8 + .35 * breath

        def s(x, y):
            r2 = (round(x) - SUN[0]) ** 2 + (round(y) - SUN[1]) ** 2
            c = mix(clear_sky(y), (255, 225, 130), (.4 + .08 * breath) * math.exp(-r2 / (2 * glow ** 2)))
            return mix(c, (255, 240, 160), math.exp(-r2 / (2 * .8 ** 2)))         # bright core
        return od.frame_px(render(s, screen=True, ss=1))
    frames = [frame(math.sin(2 * math.pi * k / GLOW_PHASES)) for k in range(GLOW_PHASES)]
    plain = od.frame_px(render(lambda x, y: clear_sky(y), screen=True, ss=1))
    cells = {(x, y) for y in range(H) for x in range(W) if sky_px(x, y) and any(f[y * W + x] != plain[y * W + x] for f in frames)}
    x0, y0 = min(x for x, _ in cells), min(y for _, y in cells)
    x1, y1 = max(x for x, _ in cells), max(y for _, y in cells)
    rows = [[[f[y * W + x] if (x, y) in cells else (0, 0, 0, 0) for x in range(x0, x1 + 1)] for y in range(y0, y1 + 1)]
            for f in frames]
    return sc.sprite(rows, phase_ms=10000 // GLOW_PHASES), (x0, y0)


def squirrel_sprite(sc, plan):
    """the squirrel (2 x 2, facing right: body bottom right, the tail behind it bobbing up / down a phase each, 250 ms
    = a pixel's step) by a plan of phases: 'r' running, 's' sitting (the tail flicking), '.' not shown"""
    body, tail = od.lc(SQUIRREL_C), od.lc(TAIL_C)
    out = []
    for k, ch in enumerate(plan):
        f = [[(0, 0, 0, 0)] * 2 for _ in range(2)]
        if ch != ".":
            f[1][1] = body
            f[0 if k % 2 == 0 else 1][0] = tail
        out.append(f)
    return sc.sprite(out, phase_ms=250)


def scene():
    sc = Scene(W, H, seed=17)
    # --- the sky; by day its sun is an object with a breathing glow, at sunrise and sunset it stands low in the gaps
    # between the trees; what passes over it, behind the trees
    sky = od.sky(sc, lambda x: GROUND, z=0, glow=5.5, sun={"clear": None, "morning": (.5, 4.3), "evening": (9, 4.5)})
    spr, at = sun_sprite(sc)
    sc.obj(spr, sky, Still(at), when="!time=night|evening|morning+!" + od.WET, fade_ms=3000, motion="snap")
    everything = sc.group("all", 3, min=1)                         # the old counter `all`: at most 3 crossings at once
    behind = od.weather_behind(sc, moon_at=(9, 1), pause=(8000, 40000), also=everything,
                               specs=[(0.3, 2.4, .8, 40), (1.6, 1.8, .6, 30), (0.0, 2.0, .7, 45), (1.0, 1.3, .5, 22)])

    # --- the firs, the trunks, the haze between them and the grass (z 6); the evening / night shade over them and the
    # wind light (z 8)
    od.ground(sc, ground, z=6, dusk_z=8)

    # --- wind light over the crowns: calm, or a windy minute now and then (always windy at weather >= 4); not on the snow
    sc.var("windy", 0)
    sc.event(60000, "windy", 1, rise_ms=0, hold=56000, fall_ms=0, chance=.25)
    crowns = Mask([crown_px(x, y) for y in range(H) for x in range(W)])
    for name, cond, amp, speed in (("calm", "!windy+!weather>=4+!season=winter", .22, .75),
                                   ("windy", "windy+!season=winter,weather>=4+!season=winter", .47, 1.75)):
        L = sc.layer(f"wind-{name}", z=7, when=cond, fade_ms=4000)
        L.state([(0, 0, 0, 0)] * (W * H))
        L.wave(crowns, "right", speed=speed, width=4, colour=od.lc((190, 255, 150), amp, floor=0))

    # --- the squirrel on the grass: runs across either way, or (left to right) stops in the middle 2 s flicking its
    # tail; the stop run is three pieces on one 4 px/s clock (sprite phases of 250 ms = a pixel's step): the parent
    # starts 8 px further left and shows only for the last leg (from 4 s), its attached child 8 px ahead for the first
    # leg (0-2 s), a linked sitter at x 6 for the 2 s between
    animals = sc.layer("animals", z=9, when=od.OUTDOORS, fade_ms=1000)
    grp = sc.group("animals", 1)
    sc.obj(squirrel_sprite(sc, "rr"), animals, Pass([(-2, GROUND - 1), (W, GROUND - 1)], 4, dir="any",
                                                    pause=Range(25000, 90000), flip=True),
           group=(grp, everything), motion="snap")
    plan = 28
    runner = sc.obj(squirrel_sprite(sc, "." * 16 + "r" * (plan - 16)), animals,
                    Pass([(-10, GROUND - 1), (W + 3, GROUND - 1)], 4, dir="fwd", pause=Range(60000, 170000),
                         flip=False), group=(grp, everything), motion="snap")
    sc.obj(squirrel_sprite(sc, "r" * 8 + "." * (plan - 8)), animals, attach=(runner, 8, 0), motion="snap")
    sc.obj(squirrel_sprite(sc, "." * 8 + "s" * 8 + "." * (plan - 16)), animals, Still((6, GROUND - 1)),
           link=runner, motion="snap")

    # --- the butterfly: between the left trunks (8 s) or by the middle trunk (6 s), now and then, one at a time; not in
    # autumn and winter
    sc.var("bfly_a", 0)
    sc.var("bfly_b", 0)
    sc.event(Range(14000, 42000), "bfly_a", 1, rise_ms=0, hold=8000, fall_ms=0, when="!bfly_b")
    sc.event(Range(40000, 90000), "bfly_b", 1, rise_ms=0, hold=6000, fall_ms=0, when="!bfly_a")
    bfly = sc.sprite([[[od.lc(c)]] for c in BFLY], phase_ms=200)
    for var, spots in (("bfly_a", [(4, 8), (3, 8), (5, 8), (4, 7), (3, 9), (4, 9), (5, 9)]),
                       ("bfly_b", [(8, 8), (9, 8), (8, 9), (9, 7), (9, 9), (8, 7)])):
        sc.obj(bfly, animals, Hover(spots, speed=1.5, dwell=Range(200, 700)), when=var + INSECTS, fade_ms=800,
               motion="snap")

    # --- birds in front of the trees (two sets, one bird at a time), rain / snow in front (snow lies on the fir tops
    # and the grass), lightning, brightness
    birds = sc.layer("birds", z=10)
    flock = sc.group("birds", 1)
    od.birds(sc, birds, rows=(1, 2), seed=6, pause=(8000, 25000), group=(flock, everything))
    od.birds(sc, birds, rows=(0, 3, 4), seed=7, pause=(12000, 35000), group=(flock, everything))
    tops = [(x, min(y for y in range(H) if (tree_px(x, y) and (x, y) not in TRUNKS) or y >= GROUND))
            for x in range(W)]
    od.weather_front(sc, behind, snow_on=tops, max_lying=10)
    return sc


if __name__ == "__main__":
    main(scene, __file__)
