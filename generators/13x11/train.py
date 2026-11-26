#!/usr/bin/env python3
"""Train (2026-11-18, made for flags): far hills, a field, an embankment with the rails on row 8;
now and then a train runs across - a passenger train (green carriages, windows lit at night,
a headlight) or a freight train, either way. The smoke is part of the sprite: the puffs drift
back as fast as the train runs, so they stay in the air and rise. Sky, moon, ground by season,
weather, clouds and birds follow the flags (scenery.py)."""
import sys
from pathlib import Path as _P
sys.path.insert(0, str(_P(__file__).resolve().parents[2] / "tools" / "lib"))
import math
from ledlib import W, H, mix, Anim, EMPTY, ClipSpec, led_hex
import scenery as sc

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


# --- the trains, facing right (the board mirrors them for right -> left)
LOCO = ["...c.",                 # c chimney
        "kkbbb",                 # k cab, b boiler
        "kwbbb",                 # w cab window
        "d.d.d"]                 # d wheels
CAR = ["rrrr.", "ygyg.", "d..d."]          # passenger carriage: roof, windows / body, wheels; a gap
FREIGHT = [".....", "hhhh.", "hhhh.", "d..d."]


def train_sprite(kind, night):
    cols = {"c": (40, 35, 40), "k": (150, 20, 25), "b": (210, 30, 30), "w": (255, 220, 120) if night else (150, 200, 230),
            "d": (35, 30, 35), "r": (60, 60, 70), "g": (30, 140, 70),
            "y": (255, 215, 110) if night else (175, 215, 235), "h": (140, 70, 35), "j": (40, 95, 175),
            "l": (225, 160, 30)}
    cars = 3
    body = []
    for row in range(4):                                       # rows 4..7 of the sprite: the train
        line = ""
        for ci in range(cars):
            src = CAR if kind == "passenger" else FREIGHT
            r = row - 1 if kind == "passenger" else row
            seg = src[r] if 0 <= r < len(src) else "....."
            line += seg.replace("h", "hjl"[ci])                   # freight wagons in three colours
        line += LOCO[row]
        body.append(line)
    w, h = len(body[0]), 8
    chimney_x = w - 2
    phases = []
    for ph in range(2):                                        # a puff every 2 steps, drifting back
        px = {}
        for a in range(ph, 12, 2):                             # puff age in steps: rises, then trails flat
            x, y = chimney_x - a, 3 - min(2, (a + 1) // 2)
            al = max(.2, .8 - a * .06)
            for dx in (0, 1):                                  # 2 px wide: a cloud, not a dotted line
                if 0 <= x + dx < w and (x + dx, y) not in px:
                    px[(x + dx, y)] = led_hex((225, 225, 230), al * (1 if dx == 0 else .6))
        for yy, line in enumerate(body):
            for xx, ch in enumerate(line):
                if ch != ".":
                    px[(xx, yy + 4)] = led_hex(cols[ch])
        if night:
            px[(w - 1, 6)] = led_hex((255, 255, 220))          # headlight
        phases.append(px)
    return w, h, phases


def run(kind, night, direction, ms=280):
    w, h, phases = train_sprite(kind, night)
    x0, x1 = (-w, W) if direction > 0 else (W, -w)
    return ClipSpec(w, h, phases, [(0, x0, RAIL_Y - 8), ((W + w) * ms, x1, RAIL_Y - 8)], phase_ms=ms,
                    snap=True, flip=direction < 0)


A = Anim("@ease linear\n@hold 0\n@fade 100\n")
sc.sky(A, far_hill)
sc.moon(A, 10, 1)
sc.clouds(A, rows=((0.4, 2.6, .8), (1.6, 2.0, .6), (0.0, 3.4, 1.0)))
sc.overcast(A)                            # rain clouds by the weather, the moon behind them
sc.ground(A, ground)
A.layer("train")
A.variants(("night", "time=night"))                # lit windows and the headlight, the same run
runs = {f"{k}-{'lr' if d > 0 else 'rl'}": (k, d) for k in ("passenger", "freight") for d in (1, -1)}
nxt = " ".join(["train-none:2"] + [f"train-{r}" for r in runs])
A.seg("train-none", A.add([EMPTY], "--- hold 15000±10000 fade 0", variants={"night": [EMPTY]}), nxt)
for r, (k, d) in runs.items():
    A.seg(f"train-{r}", A.add(run(k, False, d), variants={"night": run(k, True, d)}), "train-none")
sc.birds(A, (0, 1, 2), seed=41)
sc.precip(A)
A.write("train", "train: distant hills, a field, an embankment with rails; sometimes a train passes - passenger\n"
        "(at night the windows and headlight are lit) or freight, in both directions; smoke puffs stay in the air;\n"
        "sky, moon, ground by season, weather, clouds, birds - follow the flags")
