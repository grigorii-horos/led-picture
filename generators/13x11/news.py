#!/usr/bin/env python3
"""News (scene v2, 2026-11-29): the whole picture is a TV screen (no bezel: owner) showing the news, on a loop.

- the anchor (10 s): head and shoulders behind a desk in a blue studio, the mouth moving as they talk, now and
  then a blink; the channel's logo in the corner, a ticker running along the bottom, and a small box over the
  shoulder previewing the next story;
- a burst of static (0.6 s), then a story (18 s), static, the anchor again...
- eight stories, picked at random but never one of the last two (an event group with no_repeat=2): the weather
  (as it really is: sun, clouds, rain or snow by `weather` and `season`), football (a shot into the net), a rocket
  launch, traffic in the city, a whale jumping, fireworks over the city, the stock market (now and then a crash), and a cat after a
  ball of yarn;
- timing: one group fired strictly in turn (anchor, story slot); the story is picked when the anchor starts (so the
  preview box knows it) and holds through the slot. `slot` ramps 0 -> 12 over the first 6 s of a story, which the
  stories use as their own clock (the rocket lifts off at 12)."""
import math
import sys
from pathlib import Path as _P
sys.path.insert(0, str(_P(__file__).resolve().parents[2] / "tools" / "lib"))
from ledlib import mix                                                   # noqa: E402
from scene import Scene, Range, Pass, Still, Plane, Rect, ByVar                 # noqa: E402
import outdoors as od                                                    # noqa: E402

W, H = 13, 11
CLEAR = (0, 0, 0, 0)
ANCHOR_MS, GAP_MS, STORY_MS, RAMP_MS = 10000, 600, 18000, 6000
STORIES = ["weather", "football", "rocket", "traffic", "whale", "fireworks", "stocks", "cat"]


def px_of(cells):
    out = [CLEAR] * (W * H)
    for (x, y), c in cells.items():
        if 0 <= x < W and 0 <= y < H:
            out[y * W + x] = c
    return out


def fill(c, x0=0, y0=0, x1=W - 1, y1=H - 1):
    return {(x, y): c for x in range(x0, x1 + 1) for y in range(y0, y1 + 1)}


def grad(top, bot, y0=0, y1=H - 1, x0=0, x1=W - 1):
    return {(x, y): od.lc(mix(top, bot, (y - y0) / max(1, y1 - y0))) for x in range(x0, x1 + 1) for y in range(y0, y1 + 1)}


def sprite_of(sc, phases, w, h, phase_ms=200):
    phases = phases if isinstance(phases, list) else [phases]
    return sc.sprite([[[ph.get((x, y), CLEAR) for x in range(w)] for y in range(h)] for ph in phases], phase_ms=phase_ms)


def L(c, a=1.0):
    return od.lc(c, a)


def story(k):
    """the condition of story k on screen"""
    return f"slot>0+s{k}"


# --- the anchor --------------------------------------------------------------------------------------------------

SKIN, HAIR, SUIT, SHIRT, TIE = (240, 200, 170), (45, 30, 22), (45, 50, 70), (235, 235, 240), (200, 40, 40)


def anchor_layers(sc, z):
    """the studio and the anchor over the whole screen (owner: no bezel, a more detailed anchor and studio)"""
    on = "anchor>0"
    bg = sc.layer("studio", z=z, when=on, fade_ms=0)
    cells = grad((12, 25, 75), (25, 50, 125), 0, 7)
    for y in range(0, 8):                                                                  # studio light strips
        cells[(0, y)] = L(mix((40, 80, 170), (90, 150, 230), y / 7))
        cells[(12, y)] = L(mix((40, 80, 170), (90, 150, 230), y / 7))
    for x, y in ((2, 2), (3, 5), (10, 4), (9, 6), (2, 6)):                                 # a faint city map behind
        cells[(x, y)] = L((50, 90, 170))
    cells.update(fill(L((150, 160, 185)), 0, 8, W - 1, 8))                                 # the desk's lit edge
    cells.update(fill(L((30, 45, 95)), 0, 9, W - 1, 9))                                    # the desk front
    bg.state(px_of(cells))
    person = sc.layer("anchor", z=z + 1, when=on, fade_ms=0)
    p = {}
    p.update(fill(L(HAIR), 5, 1, 7, 1))                                                    # hair
    p[(4, 2)] = p[(8, 2)] = L(HAIR)
    p.update(fill(L(SKIN), 5, 2, 7, 4))                                                    # the face, 3 x 3
    p[(5, 3)] = p[(7, 3)] = L((45, 30, 30))                                                # eyes
    p[(6, 3)] = L(mix(SKIN, (120, 70, 50), .25))                                            # the nose
    p[(6, 5)] = L(mix(SKIN, (120, 70, 50), .15))                                            # the neck
    p[(5, 5)] = p[(7, 5)] = L(SHIRT)                                                       # the collar
    p.update(fill(L(SUIT), 3, 6, 9, 7))                                                    # shoulders
    p[(4, 6)] = p[(8, 6)] = L(mix(SUIT, (255, 255, 255), .15))                              # lapels
    p[(6, 6)] = L(SHIRT)
    p[(6, 7)] = L(TIE)
    p[(4, 8)] = p[(8, 8)] = L(SKIN)                                                        # hands on the desk
    p[(6, 8)] = p[(7, 8)] = L((245, 245, 235))                                             # papers
    person.state(px_of(p))
    person.flicker([(6, 4)], colours=[L((130, 55, 50)), L((70, 25, 25)), L(SKIN), L((100, 40, 35))],
                   period_ms=Range(140, 260))                                           # talking
    person.flicker([(5, 3), (7, 3)], colours=[L((45, 30, 30))] * 7 + [L(SKIN)], period_ms=Range(2500, 4000))  # blinks
    logo = sc.layer("logo", z=z + 2, when=on, fade_ms=0)
    logo.state(px_of({(0, 0): L((220, 30, 30)), (1, 0): L((240, 240, 240)), (2, 0): L((220, 30, 30))}))
    logo.blink([(2, 0)], on_ms=700, off_ms=500)                                            # the "live" dot
    ticker = sc.layer("ticker", z=z + 2, when=on, fade_ms=0)
    # a still ticker (owner: the running light read as a lamp): a red strip with white dashes like words
    strip = fill(L((150, 20, 25)), 0, 10, W - 1, 10)
    strip.update({(x, 10): L((235, 225, 220)) for x in (1, 2, 4, 5, 6, 8, 10, 11)})
    ticker.state(px_of(strip))
    # the preview box (4 x 3, top right) showing the next story
    box = sc.layer("preview", z=z + 3, when=on, fade_ms=0)
    for k, icon in enumerate(PREVIEWS):
        cells = {(9 + x, y): L(c) for (x, y), c in icon.items()}
        box.state(px_of(cells), when=f"s{k}", fade_ms=0)


B, Y, G, R, Wt, D = (40, 120, 230), (255, 215, 60), (40, 150, 50), (220, 40, 40), (240, 240, 240), (15, 15, 30)
PREVIEWS = [  # 4 x 3 icons, one per story
    {**{(x, y): B for x in range(4) for y in range(3)}, (0, 0): Y, (1, 0): Y, (0, 1): Y, (2, 1): Wt, (3, 1): Wt},
    {**{(x, y): G for x in range(4) for y in range(3)}, (1, 1): Wt, (3, 0): Wt, (3, 1): Wt, (3, 2): Wt},
    {**{(x, y): D for x in range(4) for y in range(3)}, (1, 0): R, (1, 1): Wt, (1, 2): (255, 150, 40)},
    {**{(x, y): (70, 70, 80) for x in range(4) for y in range(3)}, (0, 1): R, (1, 1): R, (3, 2): Y},
    {**{(x, y): B for x in range(4) for y in range(3)}, (1, 1): (60, 70, 90), (2, 1): (60, 70, 90), (3, 0): (60, 70, 90)},
    {**{(x, y): D for x in range(4) for y in range(3)}, (1, 0): (255, 80, 200), (0, 1): Y, (2, 1): (80, 220, 255),
     (1, 2): (90, 255, 120)},
    {**{(x, y): D for x in range(4) for y in range(3)}, (0, 2): G, (1, 1): G, (2, 1): G, (3, 0): (90, 255, 120)},
    {**{(x, y): (120, 80, 50) for x in range(4) for y in range(3)}, (0, 0): (255, 150, 40), (2, 0): (255, 150, 40),
     (0, 1): (255, 150, 40), (1, 1): (255, 150, 40), (2, 1): (255, 150, 40), (3, 2): R},
]


# --- the stories -------------------------------------------------------------------------------------------------

def weather(sc, z, k):
    on = story(k)
    sky = sc.layer("w-sky", z=z, when=on, fade_ms=0)
    sky.state(px_of(grad((120, 130, 150), (170, 175, 185))), when="weather>=2", fade_ms=0)
    sky.state(px_of(grad((40, 125, 255), (160, 215, 255))), fade_ms=0)
    sun = sc.layer("w-sun", z=z + 1, when=on + "+!weather>=2", fade_ms=0)
    sun.state(px_of(fill(L((255, 225, 90)), 2, 2, 3, 3)))
    sun.flicker([(1, 1), (4, 1), (1, 4), (4, 4)], colours=[L((255, 225, 90), .6), CLEAR], period_ms=Range(800, 1400))
    cl = sc.layer("w-clouds", z=z + 2, when=on + "+weather>=1", fade_ms=0)
    cloud = sprite_of(sc, {**fill(L((245, 245, 250)), 1, 0, 3, 0), **fill(L((235, 238, 245)), 0, 1, 4, 1)}, 5, 2)
    for row, sp in ((2, 1.4), (5, 1.0)):
        sc.obj(cloud, cl, Pass([(-6, row), (W + 1, row)], sp, dir="fwd", pause=Range(500, 2500), flip=False),
               when=on + "+weather>=1", fade_ms=0)
    ground = sc.layer("w-ground", z=z + 3, when=on, fade_ms=0)
    ground.state(px_of(fill(L((230, 236, 250)), 0, 8, W - 1, 10)), when="season=winter", fade_ms=0)
    ground.state(px_of(fill(L((60, 160, 50)), 0, 8, W - 1, 10)), fade_ms=0)
    fall = sc.layer("w-fall", z=z + 4, when=on, fade_ms=0)
    sc.particles([L((175, 195, 235), .85)], [Plane(fall)], rate=10, velocity=Range(6, 9), drift=.5,
                 when=on + "+weather>=2+!season=winter")
    sc.particles([L((240, 245, 255))], [Plane(fall)], rate=3, velocity=Range(1, 1.8), wobble=.4,
                 when=on + "+weather>=2+season=winter")


def football(sc, z, k):
    """a shot every few seconds (event `kick`: rises while the ball flies, holds through the celebration); the
    crowd and the net come alive only when the ball is in the net (owner)"""
    on = story(k)
    shot = [(-2, 8), (3, 7), (6, 6), (9, 5), (11, 5)]
    speed = 3
    to_goal = sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(shot, shot[1:])) - 1   # to the goal line x 10
    sc.event(Range(2500, 4000), "kick", 10, rise_ms=round(to_goal / speed * 1000), hold=2500, fall_ms=0, when=on,
             after_end=True)
    goal = on + "+kick>=10"
    f = sc.layer("f-field", z=z, when=on, fade_ms=0)
    cells = {(x, y): L((50, 150, 50) if (y // 2) % 2 else (40, 130, 45)) for x in range(W) for y in range(3, H)}
    crowd = [(220, 40, 40), (240, 240, 240), (60, 60, 75), (40, 90, 220), (60, 60, 75), (255, 210, 60)]
    cells.update({(x, y): L((60, 60, 75)) for x in range(W) for y in range(0, 3)})       # the stands
    cells.update({(x, y): L(crowd[(x * 2 + y * 3) % 6], .7) for x in range(W) for y in (1, 2)})   # the crowd, still
    cells.update({(10, y): L(Wt) for y in range(4, 8)})                                    # the goal
    cells.update({(11, y): L((170, 170, 180), .6) for y in range(4, 8)})
    cells[(11, 4)] = L(Wt)
    f.state(px_of(cells))
    cheer = sc.layer("f-goal", z=z + 1, when=goal, fade_ms=0)
    cheer.state(px_of({**{(x, y): L(crowd[(x + y) % 6]) for x in range(W) for y in (1, 2)},
                       **{(11, y): L((170, 170, 180), .6) for y in range(5, 8)}}))
    cheer.flicker([(x, y) for x in range(W) for y in (1, 2)], colours=[L(c) for c in crowd], period_ms=Range(250, 600))
    cheer.flicker([(11, y) for y in range(5, 8)], colours=[L((170, 170, 180), .6), L(Wt)], period_ms=Range(200, 400))
    play = sc.layer("f-play", z=z + 2, when=on, fade_ms=0)
    ball = sprite_of(sc, {(0, 0): L(Wt)}, 1, 1)
    sc.obj(ball, play, Pass(shot, speed, dir="fwd", pause=Range(1000, 1000), flip=False, hidden_ends=True),
           when=on + "+kick>0", fade_ms=0)   # into the net and on out of the picture
    player = sprite_of(sc, [{(0, 0): L(SKIN), (0, 1): L((220, 40, 40))}, {(0, 0): L(SKIN), (0, 1): L((180, 30, 30))}],
                       1, 2, phase_ms=200)
    sc.obj(player, play, Pass([(-3, 6), (7, 6)], 2.2, dir="fwd", pause=Range(1000, 1000), flip=False,
                              hidden_ends=True), when=on + "+kick>0", fade_ms=0, motion="snap")


def rocket(sc, z, k):
    """a launch: at slot 8 ignition (fire at the base, smoke billowing out along the ground both ways and up), at 12
    lift-off: the rocket speeds up (event `boost`), a flame and sparks under it, a smoke trail behind (owner: fire and
    smoke wrap the rocket as it goes)"""
    on = story(k)
    lit, go = on + "+slot>=8", on + "+slot>=12"
    # from lift-off, once per story: 4 s of speeding up, then held past the story's end (so it cannot start again)
    sc.event(0, "boost", 10, rise_ms=4000, hold=9000, fall_ms=0, when=go, after_end=True)
    bg = sc.layer("r-sky", z=z, when=on, fade_ms=0)
    cells = grad((5, 8, 30), (30, 40, 90), 0, 8)
    cells.update(fill(L((80, 80, 90)), 0, 9, W - 1, 10))                                   # the ground, a row lower
    for x, y in ((1, 1), (6, 0), (11, 2), (3, 4), (10, 5)):
        cells[(x, y)] = L((230, 230, 220), .5)
    cells.update({(8, y): L((150, 60, 40)) for y in range(2, 9)})                          # the tower
    for y in (3, 5, 7):
        cells[(7, y)] = L((150, 60, 40))
    bg.state(px_of(cells))
    body = {(0, 0): L(R), (0, 1): L(Wt), (0, 2): L(Wt), (0, 3): L((200, 200, 210))}
    pad = sc.layer("r-pad", z=z + 1, when=on + "+!slot>=12", fade_ms=0)
    pad.state(px_of({(5, 5 + y): c for (_, y), c in body.items()}))
    # the fire at the base: from ignition until the rocket is well up
    fire = sc.layer("r-fire", z=z + 2, when=lit + "+!boost>=6", fade_ms=0)
    base = [(4, 8), (5, 8), (6, 8), (3, 9), (4, 9), (5, 9), (6, 9), (7, 9)]
    fire.state(px_of({p: L((255, 170, 50), .9) for p in base}))
    fire.flicker(base, colours=[L((255, 240, 170)), L((255, 190, 60)), L((255, 110, 30)), L((255, 220, 120), .7)],
                 period_ms=Range(90, 200))
    smoke = sc.layer("r-smoke", z=z + 3, when=on, fade_ms=0)
    grey = [L((210, 210, 215), .7), L((170, 170, 180), .6), L((130, 130, 140), .5)]
    for v in (Range(1.2, 2.5), Range(-2.5, -1.2)):                                          # out along the ground
        sc.particles(grey, [Plane(smoke, size=1.4)], rate=6, velocity=v, drift=-.25, wobble=.4,
                     life=Range(1800, 3200), area=Rect(4, 8, 3, 2), axis="x", fade_in_ms=200, when=lit)
    sc.particles(grey, [Plane(smoke, size=1.3)], rate=3, velocity=Range(-1.2, -.5), wobble=.7,
                 life=Range(2000, 3500), area=Rect(3, 8, 5, 1), fade_in_ms=300, when=lit)  # and up
    fly = sc.layer("r-fly", z=z + 4, when=on, fade_ms=0)
    ship = sc.obj(sprite_of(sc, body, 1, 4), fly,
                  Pass([(5, 5), (5, -8)], ByVar("boost", scale=.8, offset=.4), dir="fwd", pause=Range(15000, 15000),
                       flip=False, hidden_ends=True), when=go, fade_ms=0)
    flame = [{(1, 0): L((255, 250, 210)), (0, 0): L((255, 170, 50)), (2, 0): L((255, 170, 50)),
              (1, 1): L((255, 190, 60)), (1, 2): L((255, 110, 30), .6)},
             {(1, 0): L((255, 240, 180)), (0, 0): L((255, 120, 30), .8), (2, 0): L((255, 200, 80)),
              (0, 1): L((255, 120, 30), .5), (1, 1): L((255, 220, 110)), (1, 2): L((255, 150, 40), .5),
              (2, 2): L((255, 90, 20), .3)},
             {(1, 0): L((255, 250, 220)), (0, 0): L((255, 200, 80)), (2, 0): L((255, 120, 30), .8),
              (1, 1): L((255, 160, 40)), (2, 1): L((255, 120, 30), .5), (0, 2): L((255, 90, 20), .3)}]
    sc.obj(sprite_of(sc, flame, 3, 3, phase_ms=90), fly, attach=(ship, -1, 4), when=go, fade_ms=0)
    sc.particles([L((255, 200, 60)), L((255, 120, 30)), L((255, 240, 180))], [Plane(fly)], rate=12,
                 velocity=Range(3, 6), life=Range(200, 500), attach=(ship, 0, 6), when=go)
    trail = sc.layer("r-trail", z=z + 3, when=on, fade_ms=0)
    sc.particles(grey, [Plane(trail, size=1.2)], rate=7, velocity=Range(.2, .8), wobble=.6, life=Range(1500, 2800),
                 attach=(ship, 0, 6), fade_in_ms=150, when=go)


def traffic(sc, z, k):
    on = story(k)
    bg = sc.layer("t-city", z=z, when=on, fade_ms=0)
    cells = grad((20, 25, 60), (60, 50, 90), 0, 5)
    for x0, x1, top in ((0, 2, 2), (3, 4, 1), (5, 7, 3), (8, 9, 0), (10, 12, 2)):
        cells.update(fill(L((35, 35, 50)), x0, top, x1, 5))
    cells.update(fill(L((60, 60, 65)), 0, 6, W - 1, 9))
    for x in range(0, W, 3):
        cells[(x, 7)] = L((220, 220, 200))                                                 # the middle line
    cells.update(fill(L((90, 90, 95)), 0, 10, W - 1, 10))
    bg.state(px_of(cells))
    windows = [(1, 3), (3, 2), (4, 4), (6, 4), (8, 1), (9, 3), (11, 3), (12, 4)]
    bg.flicker(windows, colours=[L((255, 210, 100))] * 3 + [L((35, 35, 50))], period_ms=Range(3000, 7000))
    cars = sc.layer("t-cars", z=z + 1, when=on, fade_ms=0)
    for row, path, sp in ((6, [(W + 1, 6), (-3, 6)], 3.0), (8, [(-3, 8), (W + 1, 8)], 2.4)):
        lead = (255, 240, 180) if path[0][0] < 0 else (255, 60, 50)
        for i, col in enumerate(((220, 40, 40), (40, 110, 230), (240, 200, 40))):
            front = 1 if path[0][0] < 0 else 0
            spr = sprite_of(sc, {(0, 0): L(col), (1, 0): L(col), (front, 0): L(mix(col, lead, .5))}, 2, 1)
            sc.obj(spr, cars, Pass(path, sp * (1 + .15 * i), dir="fwd", pause=Range(800 + 900 * i, 2500 + 900 * i),
                                   flip=False), when=on, fade_ms=0)
    light = sc.layer("t-light", z=z + 2, when=on, fade_ms=0)
    light.state(px_of({(12, 6): L((30, 30, 30)), (12, 5): L((30, 30, 30))}))
    light.flicker([(12, 5)], colours=[L(R)] * 3 + [L((30, 30, 30))] * 3, period_ms=Range(4000, 4000))
    light.flicker([(12, 6)], colours=[L((30, 30, 30))] * 3 + [L((60, 230, 90))] * 3, period_ms=Range(4000, 4000))


def whale(sc, z, k):
    on = story(k)
    bg = sc.layer("wh-sea", z=z, when=on, fade_ms=0)
    cells = grad((120, 190, 255), (200, 230, 255), 0, 5)
    cells.update(grad((30, 110, 200), (10, 50, 120), 6, 10))
    bg.state(px_of(cells))
    bg.wave(Rect(0, 6, W, 5), "right", speed=2, width=3, colour=L((90, 170, 240)))
    beast = sc.layer("wh-whale", z=z + 1, when=on, fade_ms=0)
    # a bigger whale (owner: it did not read), 7 x 3, head to the right: dark back, white belly, an eye, the tail
    # fluke up behind; it breaches high, whole above the horizon against the light sky, spray falling off its tail
    back, belly = (35, 50, 80), (235, 240, 248)
    body = {(0, 0): back, (2, 0): back, (3, 0): back, (4, 0): back, (5, 0): back,
            (1, 1): back, (2, 1): back, (3, 1): back, (4, 1): back, (5, 1): (245, 245, 250), (6, 1): back,
            (2, 2): belly, (3, 2): belly, (4, 2): belly, (5, 2): belly}
    jump = [(-2, 9), (0, 5), (2, 2), (4, 1), (6, 3), (7, 6), (8, 9)]   # out of the water and back in mid-picture
    whale_o = sc.obj(sprite_of(sc, {p: L(c) for p, c in body.items()}, 7, 3), beast,
                     Pass(jump, 3, dir="fwd", pause=Range(800, 1500), flip=False, hidden_ends=True), when=on,
                     fade_ms=0, motion="snap")
    sc.particles([L((235, 245, 255)), L((190, 225, 255), .8)], [Plane(beast)], rate=8, velocity=Range(1.5, 3),
                 life=Range(400, 900), attach=(whale_o, 0, 1), when=on)
    front = sc.layer("wh-front", z=z + 2, when=on, fade_ms=0)
    front.state(px_of(fill(L((25, 95, 185), .95), 0, 7, W - 1, 10)))
    front.wave(Rect(0, 7, W, 1), "right", speed=2.5, width=2, colour=L((200, 230, 255)))
    splash = sc.layer("wh-splash", z=z + 3, when=on, fade_ms=0)
    sc.particles([L((230, 245, 255)), L((180, 220, 255), .8)], [Plane(splash)], rate=3, velocity=Range(-3, -1.5),
                 life=Range(400, 800), area=Rect(2, 7, 9, 1), when=on)


def fireworks(sc, z, k):
    on = story(k)
    bg = sc.layer("fw-city", z=z, when=on, fade_ms=0)
    cells = grad((5, 5, 25), (25, 20, 50), 0, 7)
    for x0, x1, top in ((0, 1, 7), (2, 3, 6), (4, 6, 8), (7, 8, 5), (9, 10, 7), (11, 12, 6)):
        cells.update(fill(L((20, 20, 30)), x0, top, x1, 10))
    bg.state(px_of(cells))
    bg.flicker([(1, 8), (2, 7), (3, 9), (5, 9), (7, 6), (8, 8), (10, 9), (11, 7), (12, 9)],
               colours=[L((255, 210, 100))] * 3 + [L((20, 20, 30))], period_ms=Range(3000, 7000))
    sky = sc.layer("fw-sky", z=z + 1, when=on, fade_ms=0)
    # several kinds of firework (owner), each a list of 7 x 7 phases (centre 3, 3) after the rising spark; every
    # launch spot runs its own sequence of kinds with its own pauses, so the mix keeps changing
    C = 3

    def rise():
        return [{(C, 6): L((255, 230, 180))}, {(C, 5): L((255, 230, 180))}, {(C, 4): L((255, 240, 200), .9)},
                {(C, 3): L((255, 255, 230))}]

    def ring(col):
        c, dim = L(col), L(col, .45)
        return [{(C, C): c, (C - 1, C): c, (C + 1, C): c, (C, C - 1): c, (C, C + 1): c},
                {(C - 2, C): c, (C + 2, C): c, (C, C - 2): c, (C, C + 2): c, (C - 1, C - 1): c, (C + 1, C - 1): c,
                 (C - 1, C + 1): c, (C + 1, C + 1): c},
                {(C - 2, C): dim, (C + 2, C): dim, (C, C - 2): dim, (C, C + 2): dim, (C - 1, C - 1): dim,
                 (C + 1, C + 1): dim},
                {(C - 2, C + 1): dim, (C + 2, C + 1): dim}]

    def double(a, b):
        A, Bc = L(a), L(b)
        return [{(C, C): A, (C - 1, C): A, (C + 1, C): A, (C, C - 1): A, (C, C + 1): A},
                {(C - 1, C - 1): A, (C + 1, C - 1): A, (C - 1, C + 1): A, (C + 1, C + 1): A,
                 (C - 3, C): Bc, (C + 3, C): Bc, (C, C - 3): Bc, (C, C + 3): Bc},
                {(C - 2, C - 2): Bc, (C + 2, C - 2): Bc, (C - 2, C + 2): Bc, (C + 2, C + 2): Bc,
                 (C - 3, C): L(b, .5), (C + 3, C): L(b, .5), (C, C + 3): L(b, .5)},
                {(C - 2, C - 1): L(b, .35), (C + 2, C - 1): L(b, .35), (C, C + 3): L(b, .3)}]

    def willow():
        g, d1, d2 = L((255, 200, 80)), L((255, 170, 60), .6), L((230, 140, 40), .35)
        top = [(C - 2, C - 1), (C - 1, C - 2), (C, C - 2), (C + 1, C - 2), (C + 2, C - 1)]
        return [{(C, C): L((255, 240, 190)), (C - 1, C - 1): g, (C + 1, C - 1): g},
                {p: g for p in top} | {(C - 3, C): g, (C + 3, C): g}]+[
                {(x, y + k): (d1 if k < 2 else d2) for (x, y) in top + [(C - 3, C), (C + 3, C)]} for k in (1, 2, 3)]

    def crackle():
        w = L((255, 255, 235))
        spots = [[(1, 1), (4, 2), (2, 4), (5, 5), (3, 0)], [(0, 3), (5, 1), (3, 5), (1, 2), (6, 4)],
                 [(2, 1), (4, 4), (0, 5), (6, 2), (3, 3)], [(1, 4), (5, 3), (2, 0), (4, 6)]]
        return [{(C, C): w, (C - 1, C): w, (C + 1, C): w}] + [{p: L((255, 255, 235), .9 - .2 * i) for p in sp}
                                                               for i, sp in enumerate(spots)]

    def palm(col):
        c, dim = L(col), L(col, .5)
        return [{(C, C): c, (C - 1, C - 1): c, (C + 1, C - 1): c},
                {(C - 2, C - 2): c, (C + 2, C - 2): c, (C, C - 2): c, (C - 2, C): c, (C + 2, C): c},
                {(C - 3, C - 2): c, (C + 3, C - 2): c, (C, C - 3): c, (C - 3, C + 1): dim, (C + 3, C + 1): dim},
                {(C - 3, C - 1): dim, (C + 3, C - 1): dim, (C - 3, C + 2): L(col, .3), (C + 3, C + 2): L(col, .3)}]

    def chrysanthemum(a, b):
        A = L(a)
        full = [(C + dx, C + dy) for dx in range(-3, 4) for dy in range(-3, 4) if 2 <= abs(dx) + abs(dy) <= 3
                and not (abs(dx) == 3 and abs(dy) == 3)]
        return [{(C, C): A, (C - 1, C): A, (C + 1, C): A, (C, C - 1): A, (C, C + 1): A},
                {p: A for p in full}, {p: L(b) for p in full}, {p: L(b, .5) for p in full[::2]},
                {p: L(b, .25) for p in full[::3]}]

    dark = [{}]
    kinds = {"ring-pink": ring((255, 80, 200)), "ring-cyan": ring((80, 220, 255)),
             "double": double((255, 210, 60), (255, 70, 60)), "willow": willow(), "crackle": crackle(),
             "palm": palm((90, 255, 120)), "chrys": chrysanthemum((255, 120, 220), (120, 160, 255))}

    def show(seq, gaps):
        phases = []
        for name, gap in zip(seq, gaps):
            phases += rise() + kinds[name] + dark * gap
        return sprite_of(sc, phases, 7, 7, phase_ms=170)
    spots = [((-1, 0), ["ring-pink", "willow", "chrys"], [3, 5, 2]),
             ((3, -1), ["crackle", "double", "palm", "ring-cyan"], [6, 2, 4, 3]),
             ((7, 1), ["chrys", "ring-cyan", "willow"], [4, 3, 6]),
             ((5, 2), ["palm", "crackle", "double"], [8, 5, 7])]
    for (x, y), seq, gaps in spots:
        sc.obj(show(seq, gaps), sky, Still((x, y)), when=on, fade_ms=0)


def stocks(sc, z, k):
    on = story(k)
    bg = sc.layer("s-board", z=z, when=on, fade_ms=0)
    cells = fill(L((8, 12, 30)), 0, 0, W - 1, H - 1)
    for x in range(0, W, 3):
        for y in range(1, 10):
            cells[(x, y)] = L((25, 35, 70))
    for y in (3, 6, 9):
        cells.update({(x, y): L((25, 35, 70)) for x in range(W)})
    bg.state(px_of(cells))
    bg.flicker([(11, 1)], colours=[L((90, 255, 120))] * 3 + [L((255, 60, 60))] * 2, period_ms=Range(5000, 5000))
    chart = sc.layer("s-chart", z=z + 1, when=on, fade_ms=0)

    def line_of(ys):
        """a chart: green where it rises or holds, red where it falls; a drop of several rows is drawn as a red
        stroke down (a crash reads as one cliff)"""
        out = {}
        for x, y in enumerate(ys):
            prev = ys[x - 1] if x else y
            up = y <= prev
            for yy in range(min(prev, y) if not up else y, max(prev, y) + 1 if not up else y + 1):
                out[(x, yy - 1)] = L((90, 255, 120) if up else (255, 60, 50))
        return out
    calm = [7, 7, 6, 6, 5, 6, 5, 4, 4, 5, 6, 6, 5, 4, 3, 3, 4, 3, 2, 2, 3, 4, 4, 3, 2, 2, 1, 2, 3, 3]
    crash = [7, 6, 6, 5, 5, 4, 4, 3, 3, 2, 2, 2, 1, 1, 2, 5, 8, 10, 10, 9, 10, 10, 9, 10, 10, 10, 9, 10, 10, 10]
    n = len(calm)
    charts = [sprite_of(sc, line_of(ys), n, 11) for ys in (calm, crash)]
    # the two charts alternate from one stocks story to the next (a crossing outlasts the story: one per story)
    # the chart is on screen from the first frame (its start already drawn: owner) and slides left so that its last
    # day reaches the right edge as the story ends
    sc.obj(charts[0], chart, Pass([(0, 0), (-n - 1, 0)], (n - W) / (STORY_MS / 1000), dir="fwd",
                                  pause=Range(0, 500), flip=False, hidden_ends=True),
           when=on, fade_ms=0, variants=charts)


def cat(sc, z, k):
    on = story(k)
    bg = sc.layer("c-room", z=z, when=on, fade_ms=0)
    cells = grad((230, 200, 150), (200, 160, 110), 0, 7)
    cells.update({(x, y): L((150, 95, 55) if (x + y) % 4 else (125, 80, 45)) for x in range(W) for y in range(8, H)})
    cells.update(fill(L((120, 170, 220)), 9, 2, 11, 4))                                    # a window
    bg.state(px_of(cells))
    play = sc.layer("c-play", z=z + 1, when=on, fade_ms=0)
    o = (255, 150, 40)
    run = [{(0, 0): L(o), (2, 0): L(o), (0, 1): L(o), (1, 1): L(o), (2, 1): L(o), (3, 1): L(o), (6, 1): L(R)},
           {(0, 0): L(o), (2, 0): L(o), (0, 1): L(o), (1, 1): L(o), (2, 1): L(o), (3, 0): L(o), (6, 1): L(R)}]
    sc.obj(sprite_of(sc, run, 7, 2, phase_ms=180), play, Pass([(-8, 6), (W + 1, 6)], 3.5, dir="any",
                                                               pause=Range(800, 2000), flip=True),
           when=on, fade_ms=0, motion="snap")


def scene():
    sc = Scene(W, H, seed=71)
    for v in ["anchor", "slot", "kick", "boost"] + [f"s{k}" for k in range(len(STORIES))]:
        sc.var(v, 0)
    # the show: anchor, story, anchor... with a burst of static between
    sc.event(GAP_MS, "anchor", 1, rise_ms=0, hold=ANCHOR_MS, fall_ms=0, group="show", after_end=True, in_turn=True)
    sc.event(None, "slot", 12, rise_ms=RAMP_MS, hold=STORY_MS - RAMP_MS, fall_ms=0, group="show")
    # the story is picked as the anchor starts and holds until the static after it; never one of the last two
    hold = ANCHOR_MS + GAP_MS + STORY_MS + GAP_MS // 2
    for k in range(len(STORIES)):
        if k == 0:
            sc.event(0, "s0", 1, rise_ms=0, hold=hold, fall_ms=0, when="anchor>0", group="stories", after_end=True,
                     no_repeat=2)
        else:
            sc.event(None, f"s{k}", 1, rise_ms=0, hold=hold, fall_ms=0, group="stories")

    static = sc.layer("static", z=0)
    static.state(px_of(fill(L((90, 90, 95)))))
    static.flicker(Rect(0, 0, W, H), colours=[L((30, 30, 35)), L((120, 120, 125)), L((200, 200, 205)),
                                              L((60, 60, 65))], period_ms=Range(80, 180))
    z = 2
    for k, make in enumerate((weather, football, rocket, traffic, whale, fireworks, stocks, cat)):
        make(sc, z, k)
        z += 5
    anchor_layers(sc, z)
    sc.warmup(3000)
    return sc


if __name__ == "__main__":
    out = _P(__file__).resolve().parents[2] / ".build" / "scenes" / "13x11" / "news.lps"
    out.parent.mkdir(parents=True, exist_ok=True)
    scene().write(out)
    print(out)
