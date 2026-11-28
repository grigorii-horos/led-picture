#!/usr/bin/env python3
"""UFO (scene v2, 2026-11-28): a story on a loop of about 2.5 min.

- a flying saucer stands on its legs on a flat field; a beam comes on, one little green alien comes down it and
  walks off to the left, a few seconds later a second one comes down and walks off to the right; they come back
  one at a time, the second first (variable `walk`: rises 6 s, holds 8 s, falls 6 s; each alien is a Pass object
  whose condition `walk>=c` opens at its own time; its path starts and ends inside the saucer, hidden by it);
- the saucer takes off and the camera follows it (variable `alt`: climb 20 s, space 50-70 s, descent 20 s): the
  field drops away, clouds pass, the sky goes black; the Sun (2 x 2) stays, only drifting a little lower (owner:
  keep the perspective); in space big bodies drift past one at a time, shown in part as they cross the frame
  (Saturn with its rings, Jupiter, the Moon, Mars), comets cross diagonally, sideways and downwards, star dust
  drifts; then it all runs back and the saucer lands;
- `walk` and the flight are one event group fired strictly in turn (walk, fly, walk...), 3-5 s apart;
- on the ground the sky follows the time of day (the Sun by day, low in the morning and the evening, none at
  night) and the field the season (snow in winter); no weather.
The saucer, its lights, the beam and the star field are unshifted layers (modifiers are not moved by `dy`)."""
import math
import sys
from pathlib import Path as _P
sys.path.insert(0, str(_P(__file__).resolve().parents[2] / "tools" / "lib"))
from ledlib import mix, render                                           # noqa: E402
from scene import Scene, Range, Pass, Plane, ByVar, ByValue              # noqa: E402
import outdoors as od                                                    # noqa: E402

W, H = 13, 11
ALT = 40                                   # `alt` at the top: the ground layers are long gone by then
GROUND_Y = 9                               # the field: rows 9-10, flat (the saucer's legs stand on row 9)
CLEAR = (0, 0, 0, 0)


def px_of(cells):
    """{(x, y): rgba} -> a visible W*H RGBA list"""
    out = [CLEAR] * (W * H)
    for (x, y), c in cells.items():
        if 0 <= x < W and 0 <= y < H:
            out[y * W + x] = c
    return out


def sprite_of(sc, cells, w, h, phase_ms=200):
    """{(x, y): rgba} (one phase) or [{...}, ...] -> a sprite w x h"""
    phases = cells if isinstance(cells, list) else [cells]
    return sc.sprite([[[ph.get((x, y), CLEAR) for x in range(w)] for y in range(h)] for ph in phases],
                     phase_ms=phase_ms)


# --- the ground and the sky ----------------------------------------------------------------------------------------

GRASS = {"spring": ((95, 195, 60), (45, 140, 40)), "summer": ((60, 170, 45), (30, 115, 35)),
         "autumn": ((175, 145, 45), (120, 85, 30)), "winter": ((228, 235, 252), (185, 200, 235))}
FLOWERS = {(1, 10): (255, 90, 160), (4, 10): (255, 220, 0), (10, 10): (255, 255, 230), (12, 9): (255, 90, 160)}


def ground(season, x, y):
    px, py = round(x), round(y)
    if py < GROUND_Y:
        return None
    top, bot = GRASS[season]
    c = top if py == GROUND_Y else bot
    if season in ("spring", "summer") and (px, py) in FLOWERS:
        c = mix(c, FLOWERS[(px, py)], .8 if season == "spring" else .5)
    return c


SKY = {"night": ((12, 18, 60), (35, 45, 105), od.NIGHT), "morning": ((80, 130, 230), (255, 190, 160), od.MORNING),
       "evening": ((70, 55, 160), (255, 145, 75), od.EVENING), "day": ((40, 125, 255), (160, 215, 255), None)}
# the Sun, 2 x 2, by the time of day (top-left pixel, colour); none at night
SUN = {"morning": ((1, 5), (255, 210, 140), od.MORNING), "evening": ((10, 5), (255, 150, 60), od.EVENING),
       "day": ((1, 1), (255, 240, 170), "!time=night|morning|evening")}
SUN_DRIFT = 3 / ALT                         # rows the Sun sinks over the whole climb: it stays, only moves


def sky_frame(top, bot, stars):
    def s(x, y):
        c = mix(top, bot, max(0.0, min(1.0, y / (GROUND_Y - .5))))
        return mix(c, (200, 205, 255), .55) if stars and (round(x), round(y)) in od.STARS else c
    return od.frame_px(render(s, screen=True))


# --- the saucer --------------------------------------------------------------------------------------------------

DOME = {(5, 4): (90, 190, 235), (6, 4): (150, 230, 255), (7, 4): (90, 190, 235)}
HULL = {(x, 5): (175, 185, 200) for x in range(4, 9)}
RIM = {(x, 6): (105, 110, 125) for x in range(3, 10)}
LIGHTS = [(3, 6), (5, 6), (7, 6), (9, 6)]
LIGHT_COLS = [(255, 60, 60), (255, 220, 40), (80, 230, 255), (90, 255, 120)]
LEGS = {(4, 7): (90, 95, 105), (8, 7): (90, 95, 105), (3, 8): (90, 95, 105), (9, 8): (90, 95, 105)}
BEAM = {(x, y): a for x, y, a in ((5, 7, .3), (6, 7, .45), (7, 7, .3), (5, 8, .3), (6, 8, .45), (7, 8, .3))}
EXHAUST = {(5, 7): .35, (6, 7): .7, (7, 7): .35, (6, 8): .3}

# --- the aliens: 1 x 2 (head, body); paths of the top-left: y 7 = standing on the field, y 5 = inside the saucer
# (rows 5-6, behind the hull and the rim). (path, `walk` threshold, head, body)
WALK_TO, WALK_RISE, WALK_HOLD, WALK_FALL = 12, 6000, 8000, 6000
ALIENS = [
    ([(6, 5), (6, 7), (0, 7), (3, 7), (1, 7), (6, 7), (6, 5)], 1, (130, 255, 90), (40, 170, 50)),    # left, out first
    ([(6, 5), (6, 7), (11, 7), (10, 7), (6, 7), (6, 5)], 7, (90, 255, 170), (30, 150, 90)),  # right, later
]
FLY_RISE, FLY_HOLD, FLY_FALL = 20000, Range(50000, 70000), 20000


def alien_window(c):
    """ms the alien's condition `walk>=c` holds within a walk"""
    on = WALK_RISE * c / WALK_TO
    off = WALK_RISE + WALK_HOLD + WALK_FALL * (1 - c / WALK_TO)
    return off - on


def path_len(path):
    return sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(path, path[1:]))


# --- space: big bodies drawn larger than the picture, so each crossing shows a part of one ------------------------

def disc(w, h, cx, cy, r, col_at):
    """{(x, y): rgba} of a disc with soft edges; col_at(x, y, dx, dy) -> a screen colour"""
    out = {}
    for y in range(h):
        for x in range(w):
            d = math.hypot(x - cx, y - cy)
            a = max(0.0, min(1.0, r - d + .5))
            if a > .05:
                out[(x, y)] = od.lc(col_at(x, y, (x - cx) / r, (y - cy) / r), a)
    return out


def saturn():
    """19 x 11: a banded planet in a tilted ring (the back of the ring behind the planet, the front over it)"""
    w, h, cx, cy = 19, 11, 9, 5
    bands = [(235, 205, 150), (215, 180, 120), (240, 215, 165), (200, 160, 100)]
    out = disc(w, h, cx, cy, 3.6, lambda x, y, dx, dy: mix(bands[(y + 1) // 2 % 4], (60, 45, 30), max(0, dx) * .45))
    for y in range(h):
        for x in range(w):
            e = ((x - cx) / 9.2) ** 2 + ((y - cy + (x - cx) * .18) / 2.3) ** 2      # tilted ellipse
            if not .45 <= e <= 1.0:
                continue
            front = (y - cy + (x - cx) * .18) > 0
            if not front and (x, y) in out and math.hypot(x - cx, y - cy) < 3.4:
                continue                                                            # behind the planet
            col = (225, 215, 185) if e < .72 else (175, 160, 130)
            a = .85 if .5 < e < .95 else .5
            if e > .62 and e < .68:
                col, a = (90, 80, 65), .45                                           # the gap in the ring
            out[(x, y)] = od.lc(col, a)
    return out, w, h


def jupiter():
    w = h = 13
    bands = [(230, 205, 170), (190, 140, 100), (240, 225, 200), (175, 120, 85), (225, 195, 155), (200, 150, 110)]

    def col(x, y, dx, dy):
        c = bands[int((dy + 1) * 3.2) % 6]
        if math.hypot(x - 8, y - 8) < 1.3:
            c = (205, 95, 60)                                                        # the great red spot
        return mix(c, (50, 35, 25), max(0, dx) * .5)
    return disc(w, h, 6, 6, 6.1, col), w, h


def moon():
    w = h = 11
    craters = [(3, 3, 1.2), (7, 4, 1.6), (4, 7, 1.0), (7, 8, .9), (2, 6, .7)]

    def col(x, y, dx, dy):
        c = (205, 205, 212)
        for qx, qy, r in craters:
            if math.hypot(x - qx, y - qy) < r:
                c = (150, 150, 160)
        return mix(c, (30, 30, 40), max(0, dx + dy * .3) * .55)
    return disc(w, h, 5, 5, 5.1, col), w, h


def mars():
    w = h = 9

    def col(x, y, dx, dy):
        c = (215, 95, 50) if (x + 2 * y) % 5 else (160, 65, 35)
        if dy < -.7:
            c = (245, 245, 250)                                                      # the polar cap
        return mix(c, (40, 15, 10), max(0, dx) * .5)
    return disc(w, h, 4, 4, 4.1, col), w, h


# (body, path of its top-left, speed px/s): each shows a part as it crosses
BODIES = [
    (saturn, [(W + 2, -2), (-21, 0)]),                 # across the upper half, rings and all
    (jupiter, [(5, -15), (5, H + 2)]),                 # straight down, its left half in the frame
    (moon, [(-13, 5), (W + 2, 1)]),                    # rising slowly across the lower part
    (mars, [(W + 2, H - 4), (-11, H - 6)]),            # low, right to left
]
COMETS = [  # (head-and-tail cells, w, h, path, dir): diagonal, sideways (either way, mirrored), straight down
    ({(0, 2): 1, (1, 1): .65, (2, 0): .35, (1, 2): .3}, 3, 3, [(W + 1, -4), (-4, H + 1)], "fwd"),
    ({(0, 0): 1, (1, 0): .6, (2, 0): .35, (3, 0): .18}, 4, 1, [(W + 1, 3), (-5, 3)], "any"),
    ({(0, 0): 1, (1, 0): .6, (2, 0): .35, (3, 0): .18}, 4, 1, [(W + 1, 9), (-5, 9)], "any"),
    ({(0, 3): 1, (0, 2): .6, (0, 1): .35, (0, 0): .18}, 1, 4, [(11, -5), (11, H + 1)], "fwd"),
    ({(0, 3): 1, (0, 2): .6, (0, 1): .35, (0, 0): .18}, 1, 4, [(1, -5), (1, H + 1)], "fwd"),
]
STARS = [(4, 0), (8, 0), (12, 0), (6, 1), (8, 2), (0, 4), (11, 4), (2, 5), (12, 6), (0, 6), (10, 7), (5, 9), (8, 10),
         (3, 10)]


def scene():
    sc = Scene(W, H, seed=59)
    sc.var("walk", 0)
    sc.var("alt", 0)

    # --- the story: walk, fly, walk... each 3-5 s after the end of the last
    sc.event(Range(3000, 5000), "walk", WALK_TO, rise_ms=WALK_RISE, hold=WALK_HOLD, fall_ms=WALK_FALL,
             group="story", after_end=True, in_turn=True)
    sc.event(None, "alt", ALT, rise_ms=FLY_RISE, hold=FLY_HOLD, fall_ms=FLY_FALL, group="story")

    # --- space: a dark field with twinkling stars (z 0-1); the big bodies, comets, star dust (z 4-6)
    deep = sc.layer("space", z=0)
    deep.state(od.frame_px(render(lambda x, y: mix((3, 4, 16), (0, 0, 4), y / 10), screen=True)))
    star = sc.layer("stars", z=1, when="alt>=12", fade_ms=5000)
    star.state(px_of({p: od.lc((210, 215, 255), .45, floor=0) for p in STARS}))
    star.flicker(STARS, strength=.45, period_ms=Range(1500, 4500))

    bodies_l = sc.layer("bodies", z=4)
    bodies = sc.group("bodies", 1)                       # one big body at a time
    for make, path in BODIES:
        cells, w, h = make()
        sc.obj(sprite_of(sc, cells, w, h), bodies_l, Pass(path, Range(1, 1.3), dir="fwd",
                                                           pause=Range(20000, 60000), flip=False),
               when="alt>=36", fade_ms=2500, group=bodies)

    comets_l = sc.layer("comets", z=5)
    comets = sc.group("comets", 1)
    for cells, w, h, path, d in COMETS:
        head = {p: od.lc((255, 250, 230) if a == 1 else (160, 205, 255), a, floor=0) for p, a in cells.items()}
        sc.obj(sprite_of(sc, head, w, h), comets_l, Pass(path, Range(4, 7), dir=d, pause=Range(8000, 30000),
                                                          flip=d == "any"),
               when="alt>=36", fade_ms=400, group=comets)
    dust = sc.layer("dust", z=6, when="alt>=34", fade_ms=2000)
    sc.particles([od.lc((200, 205, 255), .5, floor=0), od.lc((255, 240, 220), .35, floor=0)], [Plane(dust)],
                 rate=.8, velocity=Range(1.2, 2.2), when="alt>=34")

    # --- the sky by the time of day (z 2), covering space until the climb is under way
    sky = sc.layer("sky", z=2, when="!alt>=10", fade_ms=6000)
    for nm, (top, bot, cond) in SKY.items():
        sky.state(sky_frame(top, bot, nm == "night"), when=cond, fade_ms=3000)
    sky.flicker(od.STARS, strength=ByValue("time", {"night": .35}), period_ms=Range(2500, 6000))

    # --- the Sun (z 3, in front of the sky, behind the bodies): 2 x 2 where the time of day puts it; on the climb it stays and only sinks 3 rows
    sun = sc.layer("sun", z=3, dy=ByVar("alt", scale=SUN_DRIFT))
    for nm, ((sx, sy), col, cond) in SUN.items():
        sun.state(px_of({(sx + i, sy + j): od.lc(col) for i in range(2) for j in range(2)}), when=cond, fade_ms=3000)

    # --- clouds passing on the way (z 8): they come in from the top at alt 3 and are gone at alt 25
    clouds = sc.layer("clouds", z=8, when="alt>=1", fade_ms=0, dy=ByVar("alt", scale=1, offset=-14))
    CLOUDS = [(1, 1, 4), (8, 3, 4), (3, 6, 5), (9, 8, 3), (0, 9, 3)]
    looks = {"day": (240, 244, 255), "evening": (255, 175, 165), "night": (70, 75, 100)}
    for td, col in looks.items():
        cells = {}
        for cx, cy, w in CLOUDS:
            for k in range(w):
                cells[(cx + k, cy)] = od.lc(col, .85 if 0 < k < w - 1 else .5, floor=0)
            for k in range(1, w - 1):
                cells[(cx + k, cy - 1)] = od.lc(col, .45, floor=0)
        clouds.state(px_of(cells), when=od.TOD[td], fade_ms=3000)

    # --- the field (z 9, its evening / night shade z 10), dropping away as the saucer climbs
    g, d, _ = od.ground(sc, ground, z=9)
    g.dy = d.dy = ByVar("alt", scale=1)

    # --- the saucer's legs (folded up on take-off), the beam, the aliens, the exhaust, the saucer
    legs = sc.layer("legs", z=11, when="!alt>=1", fade_ms=800)
    legs.state(px_of({p: od.lc(c) for p, c in LEGS.items()}))
    beam = sc.layer("beam", z=12, when="walk>0", fade_ms=600)
    beam.state(px_of({p: od.lc((150, 255, 190), a, floor=0) for p, a in BEAM.items()}))
    beam.flicker(list(BEAM), strength=.3, period_ms=Range(300, 800))
    aliens = sc.layer("aliens", z=13)
    for path, c, head, body in ALIENS:
        spr = sprite_of(sc, [{(0, 0): od.lc(head), (0, 1): od.lc(body)},
                             {(0, 0): od.lc(head), (0, 1): od.lc(mix(body, (0, 0, 0), .25))}], 1, 2, phase_ms=350)
        # the path ends inside the saucer 0.3 s before the alien's condition ends, then it fades in 0.2 s while
        # still hidden (from y 5 it would need over a second to reach the row above the dome)
        speed = path_len(path) / ((alien_window(c) - 300) / 1000)
        assert speed >= 1, f"alien path {path}: {speed:.2f} px/s, below the core's 1 px/s floor (it would come back early)"
        sc.obj(spr, aliens, Pass(path, speed, dir="fwd", pause=Range(0, 2000), flip=False, hidden_ends=True),
               when=f"walk>={c}", fade_ms=200, motion="snap")
    exhaust = sc.layer("exhaust", z=14, when="alt>=1", fade_ms=1200)
    exhaust.state(px_of({p: od.lc((255, 170, 80), a, floor=0) for p, a in EXHAUST.items()}))
    exhaust.flicker(list(EXHAUST), colours=[od.lc((255, 170, 80), .7, floor=0), od.lc((120, 220, 255), .6, floor=0),
                                            od.lc((255, 230, 150), .5, floor=0)], period_ms=Range(120, 300))
    saucer = sc.layer("saucer", z=15)
    saucer.state(px_of({p: od.lc(c) for p, c in {**DOME, **HULL, **RIM}.items()}))
    saucer.flicker(LIGHTS, colours=[od.lc(c) for c in LIGHT_COLS], period_ms=Range(350, 900))
    saucer.flicker(list(DOME), strength=.15, period_ms=Range(1500, 3000))

    sc.brightness(ByValue("time", {"day": 1, "night": -1}))
    sc.warmup(10000)
    return sc


if __name__ == "__main__":
    out = _P(__file__).resolve().parents[2] / ".build" / "scenes" / "13x11" / "ufo.lps"
    out.parent.mkdir(parents=True, exist_ok=True)
    scene().write(out)
    print(out)
