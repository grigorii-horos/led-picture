#!/usr/bin/env python3
"""UFO (scene v2, 2026-11-28): a story on a loop of about 2.5 min, the flight drawn as a "П" (up, right, down;
landing on the same spot is a convention, owner).

- on the ground: a flying saucer on its legs on a flat field; four little green aliens come down one by one on a
  lift (a small cabin from the underside): two walk off the picture (left, right) and two wander about in sight; a while later the two
  come back from the edges and go in, then the two in sight (variables `walk`: rises 12 s, holds 26 s, falls 12 s,
  and `ret` inside it; each alien is a Pass object whose condition opens at its own time; paths start and end
  inside the saucer, hidden by it);
- the flight (variable `alt`: climb 18 s, hold, descent 18 s; `east`: 0 -> EAST over 40 s while at the top, held
  through the descent and reset unseen on the ground): the field drops away and clouds pass while the sky is still
  blue, then it goes black with a few dim stars; at night the Moon (one pixel top right on the ground) grows to
  3 x 3 and slides down out of the picture on the climb; going right, Saturn with its rings, Jupiter with its red spot and a made-up pink planet pass one at a time, with empty space
  between them, each in part (a sheet wider
  than the picture, shifted by `east`); now and then a comet; on the descent they slide up and away, clouds and
  the field come back from below;
- the Sun: on the ground one pixel where the time of day puts it (bottom left, top right, bottom right; none at
  night); on the climb it grows to 2 x 2 and moves to the bottom left, where it stays in space (it and the stars
  do not move sideways: they are infinitely far);
- `walk` and the flight are one event group fired strictly in turn, 3-5 s apart; on the ground the sky follows
  the time of day and the field the season (snow in winter); no weather."""
import math
import sys
from pathlib import Path as _P
sys.path.insert(0, str(_P(__file__).resolve().parents[2] / "tools" / "lib"))
from ledlib import mix, render                                           # noqa: E402
from scene import Scene, Range, Pass, ByVar, ByValue                     # noqa: E402
import outdoors as od                                                    # noqa: E402

W, H = 13, 11
ALT, EAST = 40, 80                         # `alt` at the top; how far right the flight goes (px of the space strip)
CLIMB, CRUISE, DESCENT = 18000, 40000, 18000
GROUND_Y = 9                               # the field: rows 9-10, flat (the saucer's legs stand on row 9)
CLEAR = (0, 0, 0, 0)


def px_of(cells):
    """{(x, y): rgba} -> a visible W*H RGBA list"""
    out = [CLEAR] * (W * H)
    for (x, y), c in cells.items():
        if 0 <= x < W and 0 <= y < H:
            out[y * W + x] = c
    return out


def sheet_px(cells, size, at):
    """{(x, y) visible at rest: rgba} -> a sheet's RGBA list (size (w, h), top-left at `at`)"""
    w, h = size
    out = [CLEAR] * (w * h)
    for (x, y), c in cells.items():
        sx, sy = x - at[0], y - at[1]
        if 0 <= sx < w and 0 <= sy < h:
            out[sy * w + sx] = c
    return out


def sprite_of(sc, cells, w, h, phase_ms=200):
    """{(x, y): rgba} (one phase) or [{...}, ...] -> a sprite w x h"""
    phases = cells if isinstance(cells, list) else [cells]
    return sc.sprite([[[ph.get((x, y), CLEAR) for x in range(w)] for y in range(h)] for ph in phases],
                     phase_ms=phase_ms)


def moved(cells, dx, dy):
    return {(x + dx, y + dy): c for (x, y), c in cells.items()}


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
# the Sun on the ground (owner): one pixel, bottom left in the morning, top right by day, bottom right in the
# evening, none at night. On the climb it grows to 2 x 2 (at alt SUN_GROW) and moves to SPACE_SUN (the top-left of
# the 2 x 2, bottom left) over the whole climb, and back on the descent
SUN = {"morning": ((1, 7), (255, 240, 190), od.MORNING), "day": ((11, 1), (255, 240, 170), "!time=night|morning|evening"),
       "evening": ((11, 7), (255, 225, 150), od.EVENING)}   # light enough to show on the orange sky
SUN_GROW = 6
MOON_AT = (11, 1)                            # the Moon at night, where the Sun is by day (owner)
MOON_GROW = 4                                # it grows to 3 x 3 early in the climb
SPACE_SUN = ((1, 8), (255, 240, 170))         # at night it is not up on the ground; in space it shows down there


def sky_frame(top, bot, stars):
    def s(x, y):
        c = mix(top, bot, max(0.0, min(1.0, y / (GROUND_Y - .5))))
        return mix(c, (200, 205, 255), .55) if stars and (round(x), round(y)) in od.STARS else c
    return od.frame_px(render(s, screen=True))


# --- the saucer --------------------------------------------------------------------------------------------------

# a disc, not a cone (owner): a small dome on top, the widest row in the middle with the lights, a narrow underside
DOME = {(5, 4): (70, 160, 215), (6, 4): (150, 230, 255), (7, 4): (70, 160, 215)}
HULL = {(x, 5): (140, 148, 165) if x in (2, 10) else (180, 190, 205) for x in range(2, 11)}
RIM = {(x, 6): (100, 105, 120) for x in range(4, 9)}
LIGHTS = [(3, 5), (5, 5), (7, 5), (9, 5)]
LIGHT_COLS = [(255, 60, 60), (255, 220, 40), (80, 230, 255), (90, 255, 120)]
LEGS = {(4, 7): (90, 95, 105), (8, 7): (90, 95, 105), (3, 8): (90, 95, 105), (9, 8): (90, 95, 105)}   # 2 px above the field

# --- the aliens: 1 x 2 (head, body); paths of the top-left: y 7 = standing on the field, y 5 = inside the saucer
# (rows 5-6, behind the hull and the rim). They come out one by one: B (to the left edge), A (wanders left),
# D (to the right edge), C (wanders right); `ret` brings B and D back; then C and A go in as `walk` falls.
WALK_TO, WALK_RISE, WALK_HOLD, WALK_FALL = 12, 20000, 32000, 20000   # out every 5 s; ~72 s on the field
# back one at a time, at least 6 s apart (owner): `ret` falls slowly so D (~40 s into the walk) and B (~48 s) come back
# from beyond the edges, then C (~55 s) and A (~65 s) leave their corners as `walk` falls
RET_TO, RET_RISE, RET_HOLD, RET_FALL = 12, 6000, 2000, 16000
DOOR, OUT = (6, 5), (6, 7)                   # inside the saucer (rows 5-6, behind hull and rim); on the field
WALKERS = [   # (corner (outer x, inner x), `walk` threshold, head, body): they walk to their corner of the field and
    # linger there, slowly (not huddled by the saucer: owner), then go back in as `walk` falls past them
    ((0, 2), 4, (130, 255, 90), (40, 170, 50)),
    ((12, 10), 10, (90, 255, 170), (30, 150, 90)),
]
LINGER_SPEED = .6                            # px/s while lingering
GOERS = [     # (out path, `walk` threshold, back path, `ret` threshold, head, body)
    ([DOOR, OUT, (-3, 7)], 1, [(-3, 7), OUT, DOOR], 1, (170, 255, 110), (60, 180, 60)),
    ([DOOR, OUT, (W + 2, 7)], 7, [(W + 2, 7), OUT, DOOR], 7, (110, 240, 210), (40, 160, 120)),
]


def linger(corner, c):
    """the path of an alien that walks to its corner, paces between its two columns and comes back, as long as its
    window at about LINGER_SPEED"""
    on, off = window(c, WALK_TO, WALK_RISE, WALK_HOLD, WALK_FALL)
    budget = (off - on - 300) / 1000 * LINGER_SPEED
    outer, inner = corner
    back = abs(inner - OUT[0]) + (OUT[1] - DOOR[1])
    path, length, x = [DOOR, OUT, (inner, 7)], (OUT[1] - DOOR[1]) + abs(inner - OUT[0]), inner
    while True:
        nx = outer if x == inner else inner
        step = abs(nx - x)
        if length + step + abs(nx - inner) + back > budget:
            break
        path.append((nx, 7))
        length += step
        x = nx
    if x != inner:
        path.append((inner, 7))
    return path + [OUT, DOOR]


def window(c, to, rise, hold, fall):
    """ms a condition `var>=c` holds within one firing (rise, hold, fall)"""
    on = rise * c / to
    off = rise + hold + (fall * (1 - c / to) if fall else 0)
    return on, off


def path_len(path):
    return sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(path, path[1:]))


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
    """Saturn with its rings (owner: the disc alone did not read as Saturn). 19 x 11: a banded planet in a tilted ring (the back of the ring behind the planet, the front over it)"""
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




def jupiter(r=8.4):
    """a big banded disc with the red spot, centre (0, 0)-relative cells {(dx, dy): rgba}"""
    bands = [(230, 205, 170), (190, 140, 100), (240, 225, 200), (175, 120, 85), (225, 195, 155), (200, 150, 110)]
    out = {}
    n = int(r) + 1
    for y in range(-n, n + 1):
        for x in range(-n, n + 1):
            d = math.hypot(x, y)
            a = max(0.0, min(1.0, r - d + .5))
            if a <= .05:
                continue
            c = bands[int((y / r + 1) * 4.5) % 6]
            if math.hypot(x - 3, y - 2.5) < 1.6:
                c = (205, 95, 60)                                                     # the great red spot
            out[(x, y)] = od.lc(mix(c, (50, 35, 25), max(0, -x / r) * .45), a)
    return out


def dream(r=4.2):
    """a made-up planet (owner: need not be real): pink and violet with swirling lighter bands"""
    out = {}
    for y in range(-5, 6):
        for x in range(-5, 6):
            a = max(0.0, min(1.0, r - math.hypot(x, y) + .5))
            if a <= .05:
                continue
            swirl = math.sin(y * 1.3 + x * .45)
            c = mix((150, 70, 180), (235, 160, 225), (swirl + 1) / 2)
            out[(x, y)] = od.lc(mix(c, (40, 10, 50), max(0, -x / r) * .5), a)
    return out


COMETS = [  # (head-and-tail cells by alpha, w, h, path, dir): diagonal, sideways (either way, mirrored), downwards
    ({(0, 2): 1, (1, 1): .65, (2, 0): .35, (1, 2): .3}, 3, 3, [(W + 1, -4), (-4, H + 1)], "fwd"),
    ({(0, 0): 1, (1, 0): .6, (2, 0): .35, (3, 0): .18}, 4, 1, [(W + 1, 2), (-5, 2)], "any"),
    ({(0, 3): 1, (0, 2): .6, (0, 1): .35, (0, 0): .18}, 1, 4, [(11, -5), (11, H + 1)], "fwd"),
]
STARS = [(4, 0), (11, 1), (0, 4), (12, 7), (2, 9), (9, 10)]          # a few, dim (owner: less in space)


def scene():
    sc = Scene(W, H, seed=59)
    for v in ("walk", "ret", "alt", "east", "up"):
        sc.var(v, 0)

    # --- the story: walk, fly, walk... 3-5 s after the end of the last; `ret` once inside each walk; `east` once at
    # the top of each flight (it starts 1 s after the climb, ends 0.5 s before the descent, holds through it)
    sc.event(Range(3000, 5000), "walk", WALK_TO, rise_ms=WALK_RISE, hold=WALK_HOLD, fall_ms=WALK_FALL,
             group="story", after_end=True, in_turn=True)
    sc.event(None, "alt", ALT, rise_ms=CLIMB, hold=1000 + CRUISE + 500, fall_ms=DESCENT, group="story")
    sc.event(Range(4500, 6000), "ret", RET_TO, rise_ms=RET_RISE, hold=RET_HOLD, fall_ms=RET_FALL, when=f"walk>={WALK_TO}",
             after_end=True)
    # `up`: the saucer a pixel higher in flight (owner), quickly after take-off and back just before it lands: it
    # rises 0.6 s from the moment `alt` leaves 0 and falls 0.6 s ending as `alt` gets back under 1
    flight = CLIMB * (1 - 1 / ALT) + 1000 + CRUISE + 500 + DESCENT * (1 - 1 / ALT)
    sc.event(0, "up", 1, rise_ms=600, hold=round(flight - 1200 + 200), fall_ms=600, when="alt>=1", after_end=True)
    sc.event(1000, "east", EAST, rise_ms=CRUISE, hold=DESCENT + 2500, fall_ms=0, when=f"alt>={ALT}", after_end=True)

    # --- space: black, a few dim stars (z 0-1)
    sc.layer("space", z=0).state([(0, 0, 0, 255)] * (W * H))   # the background LEDs off (owner)
    star = sc.layer("stars", z=1, when="alt>=14", fade_ms=4000)
    star.state(px_of({p: od.lc((210, 215, 255), .3, floor=0) for p in STARS}))
    star.flicker(STARS, strength=.45, period_ms=Range(1500, 4500))

    # --- the sky by the time of day (z 2), until the clouds are passed
    sky = sc.layer("sky", z=2, when="!alt>=8", fade_ms=5000)
    for nm, (top, bot, cond) in SKY.items():
        sky.state(sky_frame(top, bot, nm == "night"), when=cond, fade_ms=3000)
    sky.flicker(od.STARS, strength=ByValue("time", {"night": .35}), period_ms=Range(2500, 6000))

    # --- the Sun (z 3): per time of day a 1-px Sun and a 2 x 2 one at the same moving point (the 2 x 2 takes over
    # at alt SUN_GROW), both moving from their place to SPACE_SUN over the climb; at night one in space
    (tx, ty), _ = SPACE_SUN
    for nm, ((sx, sy), col, cond) in SUN.items():
        move = dict(dx=ByVar("alt", scale=(tx - sx) / ALT), dy=ByVar("alt", scale=(ty - sy) / ALT))
        small = sc.layer(f"sun-{nm}", z=3, when=f"{cond}+!alt>={SUN_GROW}", fade_ms=0, **move)
        small.state(px_of({(sx, sy): od.lc(col)}))
        big = sc.layer(f"sun-{nm}-big", z=3, when=f"{cond}+alt>={SUN_GROW}", fade_ms=0, **move)
        big.state(px_of({(sx + i, sy + j): od.lc(col) for i in range(2) for j in range(2)}))
    (sx, sy), col = SPACE_SUN
    # at night it waits just under the horizon, behind the field (2 rows lower than its place in space); the field
    # drops away and uncovers it as it rises to its place over the climb (owner)
    L = sc.layer("sun-space", z=3, when=od.NIGHT, fade_ms=3000, dy=ByVar("alt", scale=-2 / ALT, offset=2))
    L.state(px_of({(sx + i, sy + j): od.lc(col) for i in range(2) for j in range(2)}))

    # --- the Moon (z 4): at night one pixel top right on the ground; on the climb it grows to a round 3 x 3 (at alt
    # MOON_GROW) and slides down out of the picture (gone by alt ~18; no fading: owner)
    mx, my = MOON_AT
    sink = ByVar("alt", scale=.6)
    small = sc.layer("moon", z=4, when=f"{od.NIGHT}+!alt>={MOON_GROW}", fade_ms=0, dy=sink)
    small.state(px_of({MOON_AT: od.lc((225, 228, 240))}))
    big = sc.layer("moon-big", z=4, when=f"{od.NIGHT}+alt>={MOON_GROW}", fade_ms=0, dy=sink)
    disc = {(mx + i, my + j): od.lc((225, 228, 240) if (i, j) != (1, 0) and (i, j) != (-1, 1) else (160, 162, 175),
                                    .5 if abs(i) + abs(j) == 2 else 1)
            for i in (-1, 0, 1) for j in (-1, 0, 1)}                   # soft corners, two dark spots
    big.state(px_of(disc))

    # --- the planets (z 5): a strip wider than the picture, right of it at the top; `east` scrolls it through
    psize, pat = (EAST + 20, 15), (-2, -2)
    planets = sc.layer("planets", z=5, when="alt>=1", fade_ms=0, size=psize, at=pat,
                       dy=ByVar("alt", scale=1, offset=-ALT), dx=ByVar("east", scale=-1))
    # one at a time, with about half a picture of empty space between them (owner)
    sat, _, _ = saturn()
    cells = moved(sat, 25 - 9, 3 - 5)
    cells.update(moved(jupiter(), 55, 6))           # higher; its red spot low and to the side (owner)
    cells.update(moved(dream(), 86, 3))
    planets.state(sheet_px(cells, psize, pat))

    # --- comets (z 6), now and then, while out in space
    comets_l = sc.layer("comets", z=6, dy=ByVar("alt", scale=1, offset=-ALT))   # they go up and away with space
    comets = sc.group("comets", 1)
    for cells_a, w, h, path, d in COMETS:
        head = {p: od.lc((255, 250, 230) if a == 1 else (160, 205, 255), a, floor=0) for p, a in cells_a.items()}
        sc.obj(sprite_of(sc, head, w, h), comets_l, Pass(path, Range(4, 7), dir=d, pause=Range(25000, 60000),
                                                          flip=d == "any"),
               when="alt>=20", fade_ms=0, group=comets)

    # --- clouds (z 8): passed in the first part of the climb, while the sky is still blue (gone at alt 11)
    clouds = sc.layer("clouds", z=8, when="alt>=1", fade_ms=0, dy=ByVar("alt", scale=2, offset=-12))
    CLOUDS = [(1, 1, 4), (8, 3, 4), (3, 6, 5), (9, 8, 3), (0, 9, 3)]
    looks = {"day": (240, 244, 255), "evening": (255, 175, 165), "night": (70, 75, 100)}
    for td, col in looks.items():
        cc = {}
        for cx, cy, w in CLOUDS:
            for k in range(w):
                cc[(cx + k, cy)] = od.lc(col, .85 if 0 < k < w - 1 else .5, floor=0)
            for k in range(1, w - 1):
                cc[(cx + k, cy - 1)] = od.lc(col, .45, floor=0)
        clouds.state(px_of(cc), when=od.TOD[td], fade_ms=3000)

    # --- the field (z 9, its evening / night shade z 10), dropping away as the saucer climbs
    g, d, _ = od.ground(sc, ground, z=9)
    g.dy = d.dy = ByVar("alt", scale=1)

    # --- the saucer's legs (folded up on take-off), the lift, the aliens, the saucer (no exhaust: owner)
    legs = sc.layer("legs", z=11, when="!alt>=1", fade_ms=0)
    legs.state(px_of({p: od.lc(c) for p, c in LEGS.items()}))
    # the lift (owner): a 3 x 2 cabin (two glassy side walls, the alien rides in the middle). Down: it leaves the
    # saucer with the alien and sinks into the field (its layer is below the field) as the alien steps out. Up: it
    # rises out of the field just in time to meet the alien and carries it in. One cabin per trip, at that alien's
    # speed.
    lifts = sc.layer("lift", z=8)
    wall = od.lc((170, 200, 230), .75)
    platform = sprite_of(sc, {(0, 0): wall, (0, 1): wall, (2, 0): wall, (2, 1): wall}, 3, 2)
    LIFT_X, TOP = DOOR[0] - 1, DOOR[1]              # the cabin around an alien at the door

    def lift_down(cond, v):
        sc.obj(platform, lifts, Pass([(LIFT_X, TOP), (LIFT_X, H + 3)], v, dir="fwd", pause=Range(60000, 60000),
                                     flip=False, hidden_ends=True), when=cond, fade_ms=200, motion="snap")

    def lift_up(cond, v, path):
        # starts so far below the field that it reaches the door row together with the alien
        start = TOP + path_len(path)            # same speed, same time: as far below as the alien walks
        sc.obj(platform, lifts, Pass([(LIFT_X, start), (LIFT_X, TOP)], v, dir="fwd", pause=Range(60000, 60000),
                                     flip=False, hidden_ends=True), when=cond, fade_ms=200, motion="snap")
    aliens = sc.layer("aliens", z=13)

    def alien(head, body):
        return sprite_of(sc, [{(0, 0): od.lc(head), (0, 1): od.lc(body)},
                              {(0, 0): od.lc(head), (0, 1): od.lc(mix(body, (0, 0, 0), .25))}], 1, 2, phase_ms=350)

    def timed(path, on, off):
        """the speed that ends the path inside the saucer 0.3 s before the condition closes (it then fades in
        0.2 s, still hidden: from y 5 it needs about a second to reach the row above the dome)"""
        return path_len(path) / ((off - on - 300) / 1000)

    for corner, c, head, body in WALKERS:
        path = linger(corner, c)
        on, off = window(c, WALK_TO, WALK_RISE, WALK_HOLD, WALK_FALL)
        v = timed(path, on, off)
        sc.obj(alien(head, body), aliens, Pass(path, v, dir="fwd", pause=Range(0, 2000), flip=False,
                                               hidden_ends=True), when=f"walk>={c}", fade_ms=200, motion="snap")
        lift_down(f"walk>={c}", v)
        lift_up(f"walk>={c}", v, path)
    for out, c, back, rc, head, body in GOERS:
        spr = alien(head, body)
        # out: walks off the edge and is dropped there; the long pause keeps it from coming out again this walk
        sc.obj(spr, aliens, Pass(out, 1.2, dir="fwd", pause=Range(70000, 70000), flip=False, hidden_ends=True),
               when=f"walk>={c}", fade_ms=200, motion="snap")
        lift_down(f"walk>={c}", 1.2)
        on, off = window(rc, RET_TO, RET_RISE, RET_HOLD, RET_FALL)
        v = timed(back, on, off)
        sc.obj(spr, aliens, Pass(back, v, dir="fwd", pause=Range(70000, 70000), flip=False,
                                 hidden_ends=True), when=f"ret>={rc}", fade_ms=200, motion="snap")
        lift_up(f"ret>={rc}", v, back)
    saucer = sc.layer("saucer", z=15, dy=ByVar("up", scale=-1))   # a pixel higher in flight (owner)
    saucer.state(px_of({p: od.lc(c) for p, c in {**DOME, **HULL, **RIM}.items()}))
    saucer.flicker(LIGHTS, colours=[od.lc(c) for c in LIGHT_COLS], period_ms=Range(1800, 3200))   # smooth (owner)
    saucer.flicker(list(DOME), strength=.15, period_ms=Range(1500, 3000))

    sc.brightness(ByValue("time", {"day": 1, "night": -1}))
    sc.warmup(14000)
    return sc


if __name__ == "__main__":
    out = _P(__file__).resolve().parents[2] / ".build" / "scenes" / "13x11" / "ufo.lps"
    out.parent.mkdir(parents=True, exist_ok=True)
    scene().write(out)
    print(out)
