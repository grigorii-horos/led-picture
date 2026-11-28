#!/usr/bin/env python3
"""Sakura through the seasons (scene v2): the old drawing (hills, trunk, crown, flowers, winter branches with
snow) as map states by season; the motion redone with the scene model.

- spring: pink petals come off the crown, fall with a small sway and lie on the grass (particles on a surface),
  each melting on its own; with wind (weather >= 1) a gust event now and then blows the lying ones away
  (relaunch by the `gust` variable, up and to the right), tears a few more off the crown, runs thin light streaks
  left to right over the sky and the grass (Pass objects that keep the speed they were born with) and waves over
  the grass and the crown; petals fade in where they come off the crown;
- summer: green crown; autumn: leaves fall straight down and lie in calm, are torn off sideways in a light wind
  (lying ones too), none fall in a strong wind; winter: bare branches with snow;
- wind ripple over the crown by the weather level (wave + flicker), clouds and birds crossing (objects), the moon by
  its phase at night (behind the rain), overcast, rain / snow at three depths over the whole width, storm dusk and
  lightning (events: the bolt behind the tree, a linked light over everything, the brightness jump), tints and
  brightness by the time of day;
- warmup: the scene starts already lived-in (petals lying, a cloud on its way).
Inventory and the check against the old scene: sakura.inventory.md."""
import math
import sys
from pathlib import Path as _P
sys.path.insert(0, str(_P(__file__).resolve().parents[2] / "tools" / "lib"))
from ledlib import mix, render_overlay                                       # noqa: E402
from scene import Scene, ByValue, ByVar, Range, Rect, Mask, Plane, Pass     # noqa: E402
import outdoors as od                                                       # noqa: E402

W, H = 13, 11
CX = 6                      # tree axis on an LED column
TOP = [7, 7, 7, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8]     # the first grass row of each column (owner 2026-11-21)
SPRING = "!season=summer|autumn|winter"          # spring is the default (no value)


def hill(x):
    return TOP[max(0, min(W - 1, round(x)))] - .5


def crown(x, y):
    return ((x - CX) / 4.4) ** 2 + ((y - 3.3) / 2.9) ** 2 <= 1


def is_trunk(x, y):
    px, py = round(x), round(y)
    return (px == CX and 5 <= py <= round(hill(CX))) or (px, py) in {(5, 5), (7, 5), (8, 4)}


PETAL, PETAL_GROUND = (205, 95, 150), (235, 120, 175)
FLOWERS = {(2, 9): (255, 210, 40), (4, 9): (255, 60, 50), (9, 9): (90, 120, 255),
           (11, 9): (255, 140, 30), (0, 10): (255, 230, 190), (7, 10): (255, 210, 40), (12, 10): (255, 60, 120)}
SEASON = {
    "spring": dict(crown=((255, 185, 220), (255, 210, 232), (250, 150, 200)), rip=((255, 232, 244), (225, 120, 180)),
                   fall=(PETAL, PETAL_GROUND), grass=((110, 210, 70), (70, 160, 50)), flowers=True),
    "summer": dict(crown=((120, 205, 75), (150, 225, 100), (60, 150, 50)), rip=((190, 245, 150), (40, 120, 40)),
                   fall=None, grass=((90, 190, 55), (55, 145, 40)), flowers=True),
    "autumn": dict(crown=((255, 195, 70), (255, 220, 105), (250, 165, 55)), rip=((255, 238, 160), (240, 150, 45)),
                   fall=((235, 130, 30), (250, 165, 45)), grass=((175, 185, 70), (135, 140, 50)), flowers=False),
    "winter": dict(crown=None, rip=None, fall=None, grass=((232, 238, 252), (200, 212, 240)), flowers=False)}
BARE = {(4, 4), (3, 3), (6, 4), (6, 3), (5, 2), (7, 3), (9, 3), (8, 2), (10, 3), (6, 2)}
SNOW_ON = {(3, 2), (5, 1), (8, 1), (10, 2), (6, 1), (4, 3)}
COND = {"spring": None, "summer": "season=summer", "autumn": "season=autumn", "winter": "season=winter"}
ORDER = ("summer", "autumn", "winter", "spring")       # the first state that holds wins; spring = the rest


def sky_px(x, y):
    return mix((70, 140, 255), (190, 225, 255), y / 8)


def ground_px(season, x, y):
    """hills, grass, trunk, flowers, winter branches: what stands in front of the clouds (None = sky)"""
    S = SEASON[season]
    c = None
    if y > hill(x):
        c = mix(*S["grass"], (y - hill(x)) / 2.5)
    if season == "winter":
        if (round(x), round(y)) in SNOW_ON:
            c = (240, 244, 255)
        elif (round(x), round(y)) in BARE:
            c = (70, 38, 28)
    if is_trunk(x, y):
        c = (70, 38, 28)
    fl = FLOWERS.get((round(x), round(y))) if S["flowers"] else None
    return fl or c


def crown_px(season, x, y):
    """the crown's fixed pattern (the old one with the wind at rest)"""
    S = SEASON[season]
    if not crown(x, y) or is_trunk(x, y):
        return None
    u = x * 1.1 + y * .9
    w = 0.5 + 0.5 * math.sin(u) * math.cos(y * .9 - x * .4)
    c0, c1, c2 = S["crown"]
    c = mix(mix(c0, c1, w), c2, .35 + .3 * math.sin(u * .7 + 1))
    rip = math.sin(x * 1.3 + y * .7)
    return mix(c, S["rip"][0], .14 * rip) if rip > 0 else mix(c, S["rip"][1], -.12 * rip)


def layer_px(fn):
    return od.frame_px(render_overlay(lambda x, y: (lambda c: (c, 1.0) if c else None)(fn(x, y)), ss=1))


def field_cells():
    """grass cells under the crown where petals and leaves lie (as before: x 2..10, not the trunk or a flower,
    not touching the crown)"""
    return [(gx, gy) for gx in range(2, 11) for gy in range(5, 11)
            if gy >= hill(gx) + .1 and (gx, gy) not in FLOWERS and not is_trunk(gx, gy)
            and not any(crown(gx + dx, gy + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1))]


def scene():
    sc = Scene(W, H, seed=11)
    # --- the sky and what passes behind the tree
    sc.layer("sky", z=0).state(layer_px(lambda x, y: sky_px(x, y)))
    clouds = sc.layer("clouds", z=1)
    od.clouds(sc, clouds)
    od.overcast(sc, layer_z=2)
    moon = 3                                       # the moon layer (made below, once the light layer exists)
    bolts = sc.layer("bolts", z=4)                 # lightning bolts: behind the tree, in front of the overcast
    rain_far = sc.layer("rain-far", z=5)

    # --- the tree and the ground
    ground = sc.layer("ground", z=6)
    for sn in ORDER:
        ground.state(layer_px(lambda x, y, sn=sn: ground_px(sn, x, y)), when=COND[sn], fade_ms=3000)
    crn = sc.layer("crown", z=7)
    for sn in ("summer", "autumn", "spring"):
        crn.state(layer_px(lambda x, y, sn=sn: crown_px(sn, x, y)), when=COND[sn] or SPRING, fade_ms=3000)
    crown_mask = Mask([crown(x, y) and not is_trunk(x, y) for y in range(H) for x in range(W)])

    # --- wind: the weather level ripples the crown; a gust (spring, summer, winter with wind) now and then
    sc.var("gust", 0)
    # the pause counts from the end of the last gust (owner 2026-11-28: bounded waits): 22-37 s, as before on average
    sc.event(Range(22000, 37000), "gust", 8, rise_ms=1500, hold=Range(1500, 2500), fall_ms=2000,
             when="weather>=1+!season=autumn", after_end=True)
    crn.wave(crown_mask, "right", speed=ByValue("weather", {1: 2.5, 4: 5}), width=4,
             strength=ByValue("weather", {0: 0, 1: .16, 3: .2, 4: .28}))
    crn.flicker(crown_mask, strength=ByValue("weather", {0: 0, 1: .1, 4: .22}), period_ms=Range(500, 1300))
    crn.wave(crown_mask, "right", speed=6, width=3, strength=ByVar("gust", scale=.04))
    grass = Mask([y > hill(x) and not is_trunk(x, y) and (x, y) not in FLOWERS for y in range(H) for x in range(W)])
    ground.wave(grass, "right", speed=9, width=3, strength=ByVar("gust", scale=.05))
    wind = sc.layer("wind", z=8)
    # thin light streaks racing left -> right while the gust blows (the old five rows, 3.5 px fading to the tail):
    # each born at the gust's speed of the moment keeps it (speed_at='spawn') and leaves; none start once it drops
    streak = sc.sprite([[[od.lc((255, 255, 255), a, floor=0) for a in (.11, .22, .34, .45)]]])
    # (row, how far left of the picture it starts: the rows enter one after another, px/s over the gust)
    for row, back, fast in ((1, 0, 2), (3, 5, 2.6), (6, 9, 1.6), (2, 13, 3), (9, 3, 2.2)):
        sc.obj(streak, wind, Pass([(-4 - back, row), (W, row)], speed=ByVar("gust", scale=1, offset=fast), dir="fwd",
                                  pause=Range(200, 1200), flip=False, speed_at="spawn"),
               when="gust>5", fade_ms=400)

    # --- petals (spring) and leaves (autumn): particles that lie on the grass
    parts = sc.layer("parts", z=9)
    field = sc.surface(field_cells(), max_lying=10)
    petal = [od.lc(PETAL), od.lc(PETAL_GROUND)]
    sc.particles(petal, [Plane(parts, surface=field, land="scatter")], rate=.3, velocity=Range(.75, 1.2),
                 wobble=.3, drift=ByVar("gust", scale=2), area=Rect(2, 2, 9, 4), lie_ms=Range(16000, 26000),
                 melt_ms=3000, max_alive=12, relaunch=("gust", 1), relaunch_velocity=Range(-2.5, -1),
                 fade_in_ms=Range(600, 1000), motion="snap", when=SPRING)
    sc.particles(petal, [Plane(parts)], rate=ByVar("gust", scale=.25), velocity=Range(-.6, .3), wobble=.3,
                 drift=ByVar("gust", scale=1.8), area=Rect(2, 2, 9, 4), life=Range(2500, 3500), max_alive=8,
                 fade_in_ms=Range(200, 400), motion="snap", when=SPRING)
    leaf = [od.lc(c) for c in SEASON["autumn"]["fall"]]
    sc.particles(leaf, [Plane(parts, surface=field, land="scatter")], rate=.28, velocity=Range(.8, 1.2),
                 drift=ByValue("weather", {0: 0, 1: 4, 3: 5.5}), area=Rect(2, 5, 9, 1), lie_ms=Range(16000, 26000),
                 melt_ms=3000, max_alive=10, relaunch=("weather", 0), fade_in_ms=Range(600, 1000), motion="snap",
                 when="season=autumn+!weather>=1")
    sc.particles(leaf, [Plane(parts)], rate=.3, velocity=Range(.5, 1.0), wobble=.4,
                 drift=ByValue("weather", {1: 4, 3: 5.5}), area=Rect(2, 2, 9, 4), max_alive=10,
                 fade_in_ms=Range(300, 500), motion="snap", when="season=autumn+weather>=1+!weather>=4")

    # --- birds, rain / snow in front, the time of day, the moon, lightning
    od.birds(sc, sc.layer("birds", z=10))
    od.precip(sc, rain_far, sc.layer("rain", z=11))
    od.tints(sc, z=20)
    od.levels(sc)
    light = sc.layer("light", z=22)                # above the tints: the moon's lift and the lightning's flash
    od.moon(sc, 11, 0, z=moon, lift=light)
    od.lightning(sc, bolts, light)
    sc.warmup(40000)
    return sc


if __name__ == "__main__":
    out = _P(__file__).resolve().parents[2] / ".build" / "scenes" / "13x11" / "sakura.lps"
    out.parent.mkdir(parents=True, exist_ok=True)
    scene().write(out)
    print(out)
