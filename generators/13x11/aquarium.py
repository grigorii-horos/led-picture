#!/usr/bin/env python3
"""Aquarium (scene v2): teal-to-blue water, sand with pink coral and coloured pebbles, swaying green weed, colourful
fish at three depths, rising bubbles. The scene reads no values (as before). The old drawing is kept pixel for pixel;
the motion is redone with the scene model:

- light rays: slanted soft rays drift slowly to the right, each on its own (passing objects, up to three at once);
- the three weed stalks sway, each on its own period (11, 12, 13 s), smoothly split between two pixels;
- fish: three layers (two of big fish, one of small ones), each its own fish one at a time, both ways, at their old
  rows and speeds, whole pixels, bobbing as before, mirrored swimming left;
- bubbles: now and then a short column of bubbles rises from the coral (variable `bub_c` by an event), more rarely one
  on the left (`bub_l`), never both at once; each bubble sways, fades in at the bottom and out near the top;
- warmup: the scene starts lived-in.
Inventory and the check against the old scene: aquarium.inventory.md."""
import math
import sys
from pathlib import Path as _P
sys.path.insert(0, str(_P(__file__).resolve().parents[2] / "tools" / "lib"))
from ledlib import mix, render, sprite_px                                 # noqa: E402
from scene import Scene, Range, Rect, Pass, Still, Plane                  # noqa: E402
import outdoors as od                                                    # noqa: E402

W, H = 13, 11
CORAL = {(9, 9): (255, 80, 110), (10, 9): (255, 110, 140), (9, 8): (255, 90, 120), (10, 8): (255, 140, 160),
         (8, 9): (255, 120, 60)}
PEBBLES = {(3, 10): (230, 230, 240), (5, 10): (255, 150, 60), (7, 10): (180, 120, 255), (12, 10): (255, 210, 90)}
# weed stalks: (x, top row, colour, sway period s)
WEED = [(1, 4, (40, 190, 60), 12), (2, 6, (90, 220, 70), 11), (11, 5, (40, 190, 60), 13)]
WEED_PHASES = 48
# fish shapes facing right: (dx, dy) offsets from the head -> colour key
# (a 3-pixel line looked like a stick, owner)
BIG = [(0, 0, "h"), (-1, 0, "s"), (-1, -1, "b"), (-1, 1, "b"), (-2, 0, "b"), (-3, -1, "t"), (-3, 1, "t")]
SMALL = [(0, 0, "h"), (-1, 0, "b"), (-2, -1, "t"), (-2, 1, "t")]
CLOWN = {"h": (255, 120, 0), "s": (255, 255, 255), "b": (255, 120, 0), "t": (255, 90, 0)}
YELLOW = {"h": (255, 225, 0), "s": (255, 225, 0), "b": (255, 225, 0), "t": (255, 150, 0)}
SMALLC = {"h": (255, 40, 60), "b": (60, 90, 255), "t": (60, 90, 255)}
TANG = {"h": (40, 90, 255), "s": (255, 220, 0), "b": (40, 90, 255), "t": (255, 220, 0)}     # blue with yellow
PINK = {"h": (255, 90, 200), "b": (180, 60, 255), "t": (255, 90, 200)}                  # small, pink-violet
# the old fish layers: (name, pause ms, [(shape, colours, row, direction, seconds across, bob phase)])
FISH = [("fish-1", (1000, 8000), [(BIG, CLOWN, 2.5, 1, 24, 0), (BIG, CLOWN, 3.5, -1, 20, 1), (BIG, TANG, 4.0, 1, 22, 2)]),
        ("fish-2", (2000, 10000), [(BIG, YELLOW, 5.8, -1, 24, 3), (BIG, YELLOW, 6.5, 1, 26, 4), (BIG, TANG, 5.0, -1, 21, 5)]),
        ("fish-3", (1000, 6000), [(SMALL, SMALLC, 8.0, 1, 12, 0), (SMALL, SMALLC, 7.2, -1, 11, 1),
                                  (SMALL, PINK, 7.6, 1, 10, 2), (SMALL, PINK, 1.5, -1, 13, 3)])]
BOB, BOB_MS = .35, 8000
BUBBLE = (220, 250, 255)
RAY_W = 9


def base(x, y):
    """the old picture without the rays and the weed"""
    px, py = round(x), round(y)
    c = mix((40, 210, 220), (10, 60, 190), y / 10)
    if py == 10:
        c = (230, 200, 130)
    return CORAL.get((px, py)) or PEBBLES.get((px, py)) or c


def ray_sprite(sc):
    """one old ray alone (sin^8 of (x + .5 y) .8, towards (150,240,255) x .25 (1 - y/10)), rows 0-9, a veil"""
    def smp(x, y):
        u = .8 * (x - (6 - .5 * y))                               # from the ray's middle (x + .5 y = 6)
        k = math.cos(u) ** 8 if abs(u) < math.pi / 2 else 0.0
        a = k * .25 * (1 - y / 10)
        return ((150, 240, 255), a) if a > 0 else None
    return od.sprite_of(sc, [sprite_px(smp, RAY_W, 10, ss=4, ssx=8, floor=0)], RAY_W, 10)


def weed_sprite(sc, wx, top, col, period):
    """a stalk swaying: bend .6 sin x (9.5 - y) / 5 (the old curve), the stalk split between two pixels by where its
    centre is; a phase per period / WEED_PHASES"""
    c = od.lc(col)
    phases = []
    for k in range(WEED_PHASES):
        s = math.sin(2 * math.pi * k / WEED_PHASES + wx)
        rows = []
        for y in range(top, 10):
            cx = 1 + .6 * s * max(0, (9.5 - y) / 5)              # in sprite columns (the stalk at column 1)
            rows.append([(*c[:3], round(255 * max(0.0, 1 - abs(cx - j)))) for j in range(3)])
        phases.append(rows)
    return sc.sprite(phases, phase_ms=period * 1000 // WEED_PHASES)


def fish_sprite(sc, shape, cols):
    mnx, mny = min(d[0] for d in shape), min(d[1] for d in shape)
    w, h = 1 - mnx, max(d[1] for d in shape) - mny + 1
    warm = lambda c: (255, 246, 228, 255) if min(c[:3]) >= 250 else c      # the white stripe warm (docs/drawing.md)
    px = {(dx - mnx, dy - mny): warm(od.lc(cols[key])) for dx, dy, key in shape}
    return sc.sprite([[[px.get((x, y), (0, 0, 0, 0)) for x in range(w)] for y in range(h)]]), mnx, mny


def fish_path(mnx, mny, row, dirn, secs, ph):
    """the old crossing (head from -3 to W + 3.5, or W + 2 to -4.5), the sprite's top-left, bobbing .35 px over 8 s
    -> (path points every .5 s, speed px/s)"""
    x0, x1 = (-3.0 + mnx, W + 3.5 + mnx) if dirn > 0 else (W + 2.0, -4.5)
    top = row + mny
    n = int(secs * 2)
    pts = [(x0 + (x1 - x0) * k / n, top + BOB * math.sin(2 * math.pi * (k * secs / n * 1000 / BOB_MS + ph / (2 * math.pi))))
           for k in range(n + 1)]
    return pts, abs(x1 - x0) / secs


def scene():
    sc = Scene(W, H, seed=31)
    rest = od.frame_px(render(base, screen=True, ss=1))
    decor = set(CORAL) | set(PEBBLES)

    # --- water and sand, the rays over the water, the weed, the coral and pebbles in front
    sc.layer("water", z=0).state(rest)
    sc.obj(ray_sprite(sc), sc.layer("rays", z=1), Pass([(-RAY_W, 0), (W, 0)], od.old_speed(Range(.26, .4)), dir="fwd",
                                                       pause=Range(5000, 40000), flip=False), max_alive=3)
    weed = sc.layer("weed", z=2)
    for wx, top, col, period in WEED:
        sc.obj(weed_sprite(sc, wx, top, col, period), weed, Still((wx - 1, top)))
    sc.layer("decor", z=3).state([p if (i % W, i // W) in decor else (0, 0, 0, 0) for i, p in enumerate(rest)])

    # --- fish: three layers, one fish of each at a time, both ways, whole pixels, bobbing
    fish_group = sc.group("fish", 2, min=1)             # the old counter `fish`: 1-2 over the three layers
    for z, (name, pause, fishes) in enumerate(FISH, start=4):
        layer, grp = sc.layer(name, z=z), (sc.group(name, 1), fish_group)
        n = len(fishes)
        for shape, cols, row, dirn, secs, ph in fishes:
            spr, mnx, mny = fish_sprite(sc, shape, cols)
            path, speed = fish_path(mnx, mny, row, dirn, secs, ph)
            sc.obj(spr, layer, Pass(path, od.old_speed(speed), dir="fwd", pause=Range(pause[0] * n, pause[1] * n), flip=True),
                   group=grp, motion="snap")

    # --- bubbles: short columns from the coral now and then, rarely on the left, one column at a time
    bubbles = sc.layer("bubbles", z=7)
    sc.var("bub_c")
    sc.var("bub_l")
    sc.event(Range(6000, 12000), "bub_c", 1, rise_ms=0, hold=Range(2300, 3300), fall_ms=0, when="!bub_l")
    sc.event(Range(20000, 45000), "bub_l", 1, rise_ms=0, hold=Range(2200, 3200), fall_ms=0, when="!bub_c")
    col = od.lc(BUBBLE, .8, floor=0)
    for when, x, rate, vel, life in (("bub_c", 9, .9, Range(-1.95, -1.65), Range(3800, 4600)),
                                     ("bub_l", 3, .7, Range(-1.45, -1.25), Range(5000, 6000))):
        sc.particles([col], [Plane(bubbles)], rate=rate, velocity=vel, wobble=.4, life=life, area=Rect(x, 9, 1, 1),
                     max_alive=8, fade_in_ms=400, when=when)
    sc.warmup(60000)
    return sc


if __name__ == "__main__":
    out = _P(__file__).resolve().parents[2] / ".build" / "scenes" / "13x11" / "aquarium.lps"
    out.parent.mkdir(parents=True, exist_ok=True)
    scene().write(out)
    print(out)
