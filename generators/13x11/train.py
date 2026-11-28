#!/usr/bin/env python3
"""Train (scene v2; 2026-11-18, made for flags): far hills, a field, an embankment with the rails on row 8, a tree
cut by the left edge. The old drawing is kept pixel for pixel (map states by season, the evening / night shade laid
over it); the motion is redone with the scene model:

- now and then a train runs across, a passenger train (green carriages, a red loco) or a freight train (wagons in
  three colours), either way (a passing object, mirrored going left), one at a time; it lives until its last pixel
  has left the canvas;
- smoke puffs rise from the chimney (particles attached to the train: they stay in the air where they were puffed,
  drift with the wind and fade), so they trail behind the running train;
- at night the carriage windows and the cab window glow warm and the headlight is on (a lit copy attached to the
  train);
- the shared outdoor pieces (outdoors.py): sky by time and weather with twinkling stars, clouds, birds, the moon by
  its phase, rain clouds, rain / snow at three depths (snow lies on the embankment, the field and the tree),
  lightning by events, brightness by time and weather;
- warmup: the scene starts lived-in (a cloud on its way, snow lying).
Inventory and the check against the old scene: train.inventory.md."""
import math
import sys
from pathlib import Path as _P
sys.path.insert(0, str(_P(__file__).resolve().parents[2] / "tools" / "lib"))
from ledlib import mix                                                     # noqa: E402
from scene import Scene, ByValue, Range, Pass, Plane                       # noqa: E402
import outdoors as od                                                      # noqa: E402

W, H = 13, 11
RAIL_Y = 8


def far_hill(x):
    return 5.6 + .7 * math.sin(x * .55 + 1.0) + .3 * math.sin(x * 1.3)


FAR = {"spring": (120, 185, 120), "summer": (95, 160, 105), "autumn": (170, 150, 90), "winter": (200, 210, 235)}
FIELD = {"spring": ((95, 195, 60), (45, 140, 40)), "summer": ((70, 170, 45), (35, 115, 35)),
         "autumn": ((185, 150, 50), (125, 90, 30)), "winter": ((228, 235, 252), (190, 205, 238))}
TREE = {(0, 3): "c", (1, 3): "c", (0, 4): "c", (1, 4): "c", (2, 4): "c", (0, 5): "c", (1, 5): "c", (1, 6): "t",
        (1, 7): "t"}
CROWN = {"spring": (150, 220, 90), "summer": (30, 130, 40), "autumn": (255, 150, 0), "winter": None}


def ground(season, x, y):
    px, py = round(x), round(y)
    if (px, py) in TREE:
        if TREE[(px, py)] == "t" or (season == "winter" and (px, py) in ((1, 4), (0, 3), (2, 4))):
            return (70, 45, 25)
        if CROWN[season]:
            return CROWN[season]
    if py == RAIL_Y:                                             # the rails on their gravel bed: one row
        return (105, 95, 90) if season != "winter" else (165, 170, 195)
    if py > RAIL_Y:
        top, bot = FIELD[season]
        return mix(top, bot, (py - RAIL_Y - 1) / 1.5)
    if py >= far_hill(px):
        c = FAR[season]
        return mix(c, FIELD[season][0], (py - far_hill(px)) / 3)
    return None


# --- the trains, facing right (the object mirrors them for right -> left)
LOCO = ["...c.",                 # c chimney
        "kkbbb",                 # k cab, b boiler
        "kwbbb",                 # w cab window
        "d.d.d"]                 # d wheels
CAR = ["rrrr.", "ygyg.", "d..d."]          # passenger carriage: roof, windows / body, wheels; a gap
FREIGHT = [".....", "hhhh.", "hhhh.", "d..d."]
COLS = {"c": (40, 35, 40), "k": (150, 20, 25), "b": (210, 30, 30), "w": (150, 200, 230), "d": (35, 30, 35),
        "r": (60, 60, 70), "g": (30, 140, 70), "y": (175, 215, 235), "h": (140, 70, 35), "j": (40, 95, 175),
        "l": (225, 160, 30)}
NIGHT_COLS = {"w": (255, 220, 120), "y": (255, 215, 110)}           # lit windows
TRAIN_W, TRAIN_H = 20, 4
CHIMNEY = (18, -1)                         # where the smoke leaves, from the train's top-left
MS_PER_PX = 280                            # the old pace (~9 s across)


def body(kind):
    """the train's rows (3 carriages or wagons, then the loco)"""
    rows = []
    for row in range(TRAIN_H):
        line = ""
        for ci in range(3):
            src = CAR if kind == "passenger" else FREIGHT
            r = row - 1 if kind == "passenger" else row
            seg = src[r] if 0 <= r < len(src) else "....."
            line += seg.replace("h", "hjl"[ci])                   # freight wagons in three colours
        rows.append(line + LOCO[row])
    return rows


def train_sprite(sc, kind):
    return sc.sprite([[[od.lc(COLS[ch]) if ch != "." else (0, 0, 0, 0) for ch in line] for line in body(kind)]])


def lights_sprite(sc, kind):
    """the night lights alone: lit windows and the headlight, laid over the train"""
    rows = [[od.lc(NIGHT_COLS[ch]) if ch in NIGHT_COLS else (0, 0, 0, 0) for ch in line] for line in body(kind)]
    rows[2][TRAIN_W - 1] = od.lc((255, 248, 220))                 # the headlight
    return sc.sprite([rows])


def scene():
    sc = Scene(W, H, seed=41)
    # --- the sky and what passes behind the hills
    od.sky(sc, far_hill, z=0)
    od.clouds(sc, sc.layer("clouds", z=1), rows=((0.4, 2.6, .8), (1.6, 2.0, .6), (0.0, 3.4, 1.0)))
    od.overcast(sc, layer_z=2)
    od.moon(sc, 10, 1, z=3)
    bolts = sc.layer("bolts", z=4)
    rain_far = sc.layer("rain-far", z=5)

    # --- the hills, the rails, the field, the tree (z 6), the evening / night shade (z 7)
    _, _, day = od.ground(sc, ground, z=6)

    # --- the trains: one at a time, either way, smoke from the chimney, lights at night
    trains = sc.layer("train", z=8)
    grp = sc.group("trains", 1)
    speed = 1000 / MS_PER_PX
    smoke = [od.lc((225, 225, 230), .7, floor=0), od.lc((205, 205, 212), .55, floor=0)]
    for kind in ("passenger", "freight"):
        t = sc.obj(train_sprite(sc, kind), trains,
                   Pass([(-TRAIN_W, RAIL_Y - TRAIN_H), (W, RAIL_Y - TRAIN_H)], od.old_speed(Range(speed * .9, speed * 1.1)),
                        dir="any", pause=Range(15000, 50000), flip=True),
                   group=grp, motion="snap")
        sc.obj(lights_sprite(sc, kind), trains, attach=(t, 0, 0), when="time=night", motion="snap")
        sc.particles(smoke, [Plane(trains, share=2), Plane(trains, size=2, bright=.6)], rate=3,
                     velocity=Range(-1.1, -.6), drift=ByValue("weather", {0: 0, 1: .6, 4: 1.2}), wobble=.25,
                     life=Range(1800, 3000), attach=(t, *CHIMNEY), max_alive=12, fade_in_ms=Range(100, 250))

    # --- birds, rain / snow in front (snow lies on the rails, the field and the tree), lightning, brightness
    od.birds(sc, sc.layer("birds", z=9), rows=(0, 1, 2), seed=41)
    winter = day["winter"]
    snow_on = [(x, y) for x in range(W) for y in range(RAIL_Y, H)] + [(0, 3), (1, 4), (2, 4)]   # the bare tree's tops
    assert all(winter[y * W + x][3] == 255 for x, y in snow_on)
    od.precip(sc, rain_far, sc.layer("rain", z=20), snow_on=snow_on, land="scatter", max_lying=12)
    od.levels(sc)
    od.lightning(sc, bolts, sc.layer("light", z=22))
    sc.warmup(40000)
    return sc


if __name__ == "__main__":
    out = _P(__file__).resolve().parents[2] / ".build" / "scenes" / "13x11" / "train.lps"
    out.parent.mkdir(parents=True, exist_ok=True)
    scene().write(out)
    print(out)
