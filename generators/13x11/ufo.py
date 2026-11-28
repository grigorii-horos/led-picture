#!/usr/bin/env python3
"""UFO (scene v2, 2026-11-28): a story on a loop of about 2.5 min.

- a flying saucer stands on its legs on a field; a beam comes on and two or three little green aliens come down it,
  walk about the field and go back in (variable `walk`: rises 3 s, holds 16 s, falls 3 s; the aliens are Pass
  objects whose paths end inside the saucer just before their condition ends);
- the saucer takes off and the camera follows it (variable `alt`: climb 20 s, space 50-70 s, descent 20 s): the
  field drops away, clouds pass, the sky goes black, the Sun, the Moon, Saturn and Mars slide in from the top
  (each layer shifted by its own share of `alt`, so the far ones drift slower); in space comets, a small planet and
  drifting star dust pass; then it all runs back and the saucer lands;
- `walk` and the flight are one event group fired strictly in turn (walk, fly, walk...), each 3-5 s after the end
  of the last;
- on the ground the sky follows the time of day and the field the season (snow in winter); no weather.
The saucer, its lights, the beam and the star field are unshifted layers (modifiers are not moved by `dy`)."""
import math
import sys
from pathlib import Path as _P
sys.path.insert(0, str(_P(__file__).resolve().parents[2] / "tools" / "lib"))
from ledlib import mix, render                                                   # noqa: E402
from scene import Scene, Range, Pass, Plane, ByVar, ByValue              # noqa: E402
import outdoors as od                                                    # noqa: E402

W, H = 13, 11
ALT = 40                                   # `alt` at the top: the ground layers are long gone by then
CLEAR = (0, 0, 0, 0)


def px_of(cells):
    """{(x, y): rgba} -> a visible W*H RGBA list"""
    out = [CLEAR] * (W * H)
    for (x, y), c in cells.items():
        if 0 <= x < W and 0 <= y < H:
            out[y * W + x] = c
    return out


# --- the ground: a field, low hills behind, flowers by season --------------------------------------------------

def horizon(x):
    return 8.4 - .7 * math.exp(-((x - 2) / 2.2) ** 2) - .5 * math.exp(-((x - 10.5) / 2.0) ** 2)


GRASS = {"spring": ((95, 195, 60), (45, 140, 40)), "summer": ((60, 170, 45), (30, 115, 35)),
         "autumn": ((175, 145, 45), (120, 85, 30)), "winter": ((228, 235, 252), (185, 200, 235))}
FLOWERS = {(1, 10): (255, 90, 160), (4, 10): (255, 220, 0), (8, 10): (255, 255, 230), (11, 9): (255, 90, 160),
           (12, 10): (255, 220, 0)}


def ground(season, x, y):
    px, py = round(x), round(y)
    if py < horizon(px):
        return None
    top, bot = GRASS[season]
    c = mix(top, bot, max(0.0, min(1.0, (py - horizon(px)) / 2.5)))
    if season in ("spring", "summer") and (px, py) in FLOWERS:
        c = mix(c, FLOWERS[(px, py)], .8 if season == "spring" else .5)
    return c


# --- the saucer --------------------------------------------------------------------------------------------------

DOME = {(5, 4): (90, 190, 235), (6, 4): (150, 230, 255), (7, 4): (90, 190, 235)}
HULL = {(x, 5): (175, 185, 200) for x in range(4, 9)}
RIM = {(x, 6): (105, 110, 125) for x in range(3, 10)}
LIGHTS = [(3, 6), (5, 6), (7, 6), (9, 6)]
LIGHT_COLS = [(255, 60, 60), (255, 220, 40), (80, 230, 255), (90, 255, 120)]
LEGS = {(4, 7): (90, 95, 105), (8, 7): (90, 95, 105), (3, 8): (90, 95, 105), (9, 8): (90, 95, 105)}
BEAM = {(x, y): a for x, y, a in ((5, 7, .3), (6, 7, .45), (7, 7, .3), (5, 8, .3), (6, 8, .45), (7, 8, .3))}
EXHAUST = {(5, 7): .35, (6, 7): .7, (7, 7): .35, (6, 8): .3}

# --- the aliens: 1 x 2 (a bright head, a green body), paths of the sprite's top-left; y 7 = standing on the field,
# y 4 = inside the saucer (behind the dome and the hull). (path, `walk` threshold, pause after a walk ms)
ALIEN_PATHS = [
    ([(6, 4), (6, 7), (1, 7), (3, 7), (0, 7), (2, 7), (6, 7), (6, 4)], 1, (0, 2000)),
    ([(6, 4), (6, 7), (11, 7), (9, 7), (12, 7), (10, 7), (6, 7), (6, 4)], 5, (0, 2000)),
    ([(6, 4), (6, 7), (8, 7), (2, 7), (5, 7), (6, 7), (6, 4)], 9, (100000, 260000)),   # about every other loop
]
WALK_TO, WALK_RISE, WALK_HOLD, WALK_FALL = 12, 3000, 16000, 3000   # a walk of ~22 s
FLY_RISE, FLY_HOLD, FLY_FALL = 20000, Range(50000, 70000), 20000


def alien_window(c):
    """ms the alien's condition `walk>=c` holds within a walk"""
    on = WALK_RISE * c / WALK_TO
    off = WALK_RISE + WALK_HOLD + WALK_FALL * (1 - c / WALK_TO)
    return off - on


def path_len(path):
    return sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(path, path[1:]))


# --- space: bodies drawn where they stand at the top; each comes in from the top at its own altitude ------------

SUN = {(0, 8): .9, (1, 8): 1, (2, 8): .6, (0, 9): 1, (1, 9): 1, (2, 9): .9, (0, 10): .9, (1, 10): .9, (2, 10): .5,
       (3, 9): .25, (3, 8): .15, (1, 7): .3, (0, 7): .2, (2, 7): .15}
MOON = {(1, 1): (200, 200, 205), (2, 1): (225, 225, 230), (1, 2): (215, 215, 220), (2, 2): (170, 170, 178),
        (3, 2): (205, 205, 210), (2, 3): (195, 195, 200), (1, 3): (150, 150, 158)}
SATURN = {(10, 1): (230, 190, 120), (11, 1): (215, 170, 100), (10, 2): (205, 160, 90), (11, 2): (185, 140, 80),
          (9, 2): (240, 220, 170), (12, 1): (240, 220, 170)}
SATURN_ALPHA = {(9, 2): .7, (12, 1): .7}
MARS = {(10, 9): (200, 80, 45), (11, 9): (150, 55, 30), (10, 10): (130, 45, 25), (11, 10): (90, 30, 18)}
STARS = [(4, 0), (8, 0), (12, 0), (6, 1), (8, 2), (0, 4), (11, 4), (2, 5), (12, 6), (0, 6), (10, 7), (5, 9), (8, 10),
         (3, 10)]


def body_layer(sc, name, z, cells, enter):
    """a space body: drawn at its place at the top; dy = s * (alt - ALT) brings it in from the top at alt `enter`"""
    low = max(y for _, y in cells)
    s = (low + 1) / (ALT - enter)
    L = sc.layer(name, z=z, when="alt>=1", fade_ms=0, dy=ByVar("alt", scale=s, offset=-s * ALT))
    L.state(px_of(cells))
    return L


def scene():
    sc = Scene(W, H, seed=59)
    sc.var("walk", 0)
    sc.var("alt", 0)

    # --- the story: walk, fly, walk... each 3-5 s after the end of the last
    sc.event(Range(3000, 5000), "walk", WALK_TO, rise_ms=WALK_RISE, hold=WALK_HOLD, fall_ms=WALK_FALL,
             group="story", after_end=True, in_turn=True)
    sc.event(None, "alt", ALT, rise_ms=FLY_RISE, hold=FLY_HOLD, fall_ms=FLY_FALL, group="story")

    # --- space (z 0..6): a dark field with twinkling stars, the bodies, comets, a small planet, star dust
    deep = sc.layer("space", z=0)
    deep.state(od.frame_px(render(lambda x, y: mix((3, 4, 16), (0, 0, 4), y / 10), screen=True)))
    star = sc.layer("stars", z=1, when="alt>=12", fade_ms=5000)
    star.state(px_of({p: od.lc((210, 215, 255), .45, floor=0) for p in STARS}))
    star.flicker(STARS, strength=.45, period_ms=Range(1500, 4500))
    body_layer(sc, "sun", 2, {p: od.lc((255, 225, 80), a, floor=0) for p, a in SUN.items()}, enter=20)
    body_layer(sc, "moon", 3, {p: od.lc(c) for p, c in MOON.items()}, enter=24)
    body_layer(sc, "saturn", 3, {p: od.lc(c, SATURN_ALPHA.get(p, 1)) for p, c in SATURN.items()}, enter=28)
    body_layer(sc, "mars", 3, {p: od.lc(c) for p, c in MARS.items()}, enter=31)

    passing = sc.layer("passing", z=4, when="alt>=38", fade_ms=800)
    comet = sc.sprite([[[od.lc((120, 160, 255), .35, floor=0) if (x, y) == (2, 0) else
                         od.lc((170, 210, 255), .65, floor=0) if (x, y) == (1, 1) else
                         od.lc((170, 210, 255), .3, floor=0) if (x, y) == (1, 2) else
                         od.lc((255, 250, 230)) if (x, y) == (0, 2) else CLEAR for x in range(3)] for y in range(3)]])
    comets = sc.group("comets", 1)
    for path in ([(W + 1, -4), (-4, H + 1)], [(W + 1, 2), (-4, H + 4)], [(8, -4), (-4, 8)]):
        sc.obj(comet, passing, Pass(path, Range(4, 7), dir="fwd", pause=Range(6000, 18000), flip=False),
               when="alt>=38", fade_ms=400, group=comets)
    planet = sc.sprite([[[od.lc((70, 140, 255)), od.lc((60, 200, 120))], [od.lc((40, 90, 200)), od.lc((50, 110, 220))]]])
    sc.obj(planet, passing, Pass([(7, -3), (6, H + 1)], .45, dir="fwd", pause=Range(15000, 40000), flip=False),
           when="alt>=38", fade_ms=1500)
    dust = sc.layer("dust", z=5, when="alt>=34", fade_ms=2000)
    sc.particles([od.lc((200, 205, 255), .5, floor=0), od.lc((255, 240, 220), .35, floor=0)], [Plane(dust)],
                 rate=.8, velocity=Range(1.2, 2.2), when="alt>=34")

    # --- the sky by the time of day (z 7), covering space until the climb is under way
    sky = od.sky(sc, horizon, z=7)
    sky.cond, sky.fade_ms = sc._cond("!alt>=10"), 6000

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
    alien = sc.sprite([[[od.lc((120, 255, 90))], [od.lc((40, 170, 50))]],
                       [[od.lc((120, 255, 90))], [od.lc((30, 140, 45))]]], phase_ms=350)
    for path, c, pause in ALIEN_PATHS:
        # the path ends inside the saucer 0.3 s before the alien's condition ends (then it fades in 0.2 s, still
        # hidden: from there it would need ~0.6 s to reach the row above the dome)
        speed = path_len(path) / ((alien_window(c) - 300) / 1000)
        assert speed >= 1, f"alien path {path}: {speed:.2f} px/s, below the core's 1 px/s floor (it would come back early)"
        sc.obj(alien, aliens, Pass(path, speed, dir="fwd", pause=Range(*pause), flip=False, hidden_ends=True), when=f"walk>={c}",
               fade_ms=200, motion="snap")
    exhaust = sc.layer("exhaust", z=14, when="alt>=1", fade_ms=1200)
    exhaust.state(px_of({p: od.lc((255, 170, 80), a, floor=0) for p, a in EXHAUST.items()}))
    exhaust.flicker(list(EXHAUST), colours=[od.lc((255, 170, 80), .7, floor=0), od.lc((120, 220, 255), .6, floor=0),
                                            od.lc((255, 230, 150), .5, floor=0)], period_ms=Range(120, 300))
    saucer = sc.layer("saucer", z=15)
    saucer.state(px_of({p: od.lc(c) for p, c in {**DOME, **HULL, **RIM}.items()}))
    saucer.flicker(LIGHTS, colours=[od.lc(c) for c in LIGHT_COLS], period_ms=Range(350, 900))
    saucer.flicker(list(DOME), strength=.15, period_ms=Range(1500, 3000))

    sc.brightness(ByValue("time", {"day": 1, "night": -1}))
    sc.warmup(15000)
    return sc


if __name__ == "__main__":
    out = _P(__file__).resolve().parents[2] / ".build" / "scenes" / "13x11" / "ufo.lps"
    out.parent.mkdir(parents=True, exist_ok=True)
    scene().write(out)
    print(out)
