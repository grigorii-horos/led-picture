#!/usr/bin/env python3
"""One big hot-air balloon close up (scene v2): a pixel-exact envelope wide at the top and narrowing down, in
horizontal red / yellow stripes, shaded on the right; ropes, a basket, a burner. High up in a blue sky (no ground);
clouds, birds and now and then far mountains drift by below it. The scene reads no values (as before). The old
drawing is kept pixel for pixel; the motion is redone with the scene model:

- the balloon holds its place in the centre; the wind pushes it a pixel down (variable `dip` by an event: it sinks,
  after a second the burner comes on, it rises back and the burner burns a second more) or, more rarely, a pixel left
  or right (`drift_l`, `drift_r`), one shift at a time 6-10 s after the end of the last one (one event group); the positions are map states crossfading over 100 ms as the old frames did;
- every 4-10 min an airliner (variable `fly`) crosses straight behind the balloon, either way, with a 1/3 trace and a
  blinking tail light; before it the air stirs (a pixel one way and the other), then the wake shakes the balloon
  (a hovering copy jumping whole pixels around the centre, the burner flaring now and then), and it calms back;
- three cloud layers (far big and slow, behind the mountains; middle and near in front of them), at most two clouds
  at once; far and near mountain ridges (the old named and random ones) come by now and then, right to left; two
  bird layers (high, low), one bird at a time;
- warmup: the scene starts lived-in.
Inventory and the check against the old scene: balloon.inventory.md."""
import math
import random as _random
import sys
from pathlib import Path as _P
sys.path.insert(0, str(_P(__file__).resolve().parents[2] / "tools" / "lib"))
from ledlib import mix, render, render_overlay, cloud_cross, sprite_px    # noqa: E402
from scene import Scene, Range, Pass, Still, Hover                       # noqa: E402
import outdoors as od                                                    # noqa: E402

W, H = 13, 11
# envelope rows: (y, first x, last x)
ENVELOPE = [(0, 4, 8), (1, 3, 9), (2, 3, 9), (3, 4, 8), (4, 5, 7)]
NECK = (6, 5)
ROPES = {(5, 6), (7, 6)}
# basket 3 x 2 with a darker rim on top (1 row read weakly, owner)
BASKET = {(5, 7): 1, (6, 7): 1, (7, 7): 1, (5, 8): 0, (6, 8): 0, (7, 8): 0}
# horizontal stripes by row (vertical ones with a blue middle merged with the sky, owner)
STRIPES = {0: (255, 30, 20), 1: (255, 200, 0), 2: (255, 30, 20), 3: (255, 200, 0), 4: (255, 30, 20)}
ROPE_C, BASKET_C, RIM_C = (90, 50, 20), (190, 105, 35), (105, 50, 15)
BX, BW, BH = 3, 7, 9                       # the balloon's box: x 3-9, rows 0-8
# the airliner: 22 x 7, nose right, a 2-px fuselage; K fin, S fuselage, N nose, W wing, r red, w white light
PLANE = ["wK....................",
         "KKK...................",
         "KKKK..................",
         "SSSSSSSSSSSSSSSSSSSSN.",
         "SSSSSSSSSSSSSSSSSSSSSN",
         ".........WWWWW........",
         "..........WWWWWr......"]
PLANE_W, PLANE_TOP = 22, 2
PLANE_C = {"K": (0, 0, 0), "S": (0, 0, 0), "N": (0, 0, 0), "W": (0, 0, 0),   # black: those LEDs go out
           "r": (255, 30, 30), "w": (255, 246, 228)}
PLANE_SPEED = (W + PLANE_W) / 10           # px/s: the old 10 s across
# the wake's spots (the balloon's top-left): up to 2 px either side, a pixel up, 2 down; the 1-px ones twice
WAKE = [(BX + dx, dy) for dx, dy in ((0, 0), (-1, 0), (1, 0), (0, 1), (0, -1), (-1, 1), (1, 1), (-2, 0), (2, 0),
                                     (0, 2), (-2, 1), (2, 1), (-1, 0), (1, 0), (0, 1), (0, -1))]
SKY_LOW = (155, 210, 255)
FAR = dict(rock=(75, 85, 150), snow=(245, 248, 255), haze=.22)
NEAR = dict(rock=(45, 60, 95), snow=(230, 236, 252), haze=.06)
TINTS = [(0, 0, 0), (12, -4, 10), (-8, -4, -18), (10, 6, -10)]        # bluish, violet, slate, warm grey
_rr = _random.Random("peaks")


def envelope(px, py):
    for y, x0, x1 in ENVELOPE:
        if py == y and x0 <= px <= x1:
            return True
    return False


def balloon(dx, dy, fl):
    """the old balloon layer frame: shifted by (dx, dy), burner flame 0..1 -> visible RGBA list"""
    def s(x, y):
        px, py = round(x), round(y)
        bx, by = px - dx, py - dy
        c = None
        if envelope(bx, by):
            c = STRIPES[by]
            if bx >= 7:
                c = mix(c, (0, 0, 0), .18 if bx == 7 else .3)                      # shade on the right (owner 2026-11-22: a bit softer - the crosstalk compensation brought it out)
            if by == 0 and bx <= 6:
                c = mix(c, (255, 255, 255), .25)                                   # light on the top left
        if (bx, by) == NECK:
            c = mix((80, 35, 10), (255, 235, 120), fl)                             # burner: dark neck, bright flame
        if (bx, by) == (NECK[0], NECK[1] + 1) and fl > 0:
            return ((255, 140, 0), fl)                                             # flame below the neck
        if (bx, by) in ROPES:
            c = ROPE_C
        if (bx, by) in BASKET:
            c = RIM_C if BASKET[(bx, by)] else BASKET_C
        return (c, 1.0) if c else None
    return od.frame_px(render_overlay(s))          # the usual floor (the old floor=0 was for the airliner's black)


def flame(dx, dy):
    """the burner alone, full: the neck lit and the flame under it"""
    f = balloon(dx, dy, 1.0)
    keep = {(NECK[0] + dx, NECK[1] + dy), (NECK[0] + dx, NECK[1] + 1 + dy)}
    return [p if (i % W, i // W) in keep else (0, 0, 0, 0) for i, p in enumerate(f)]


def ridge(peaks, hs, rock, snow, haze, slope=1.15):
    """A ridge sprite, hs rows tall, standing on the bottom row: peaks [(x, height, snowy)];
    light from the left (the right slopes darker), the foot fades into the haze."""
    w = max(cx for cx, _h, _s in peaks) + max(h for _c, h, _s in peaks) / slope + 2
    w = int(math.ceil(w)) + 1

    def top(x):
        return max(h - abs(x - cx) * slope for cx, h, _s in peaks)

    def smp(x, y):
        ht = top(x)
        up = hs - .5 - y                                     # height above the foot
        if up > ht:
            return None
        cx, h, snowy = max(peaks, key=lambda q: q[1] - abs(x - q[0]) * slope)
        c = rock
        if x > cx:
            c = mix(c, (0, 0, 0), .22)                       # the shaded side
        if snowy and up > ht - (1.3 if h > 2.5 else .9) and up > h * .45:
            c = snow if x <= cx else mix(snow, (120, 140, 190), .35)
        c = mix(c, SKY_LOW, haze * max(0.0, 1 - up / max(1.0, ht)) * .6 + haze * .3)
        return (c, 1.0)
    return w, sprite_px(smp, w, hs)


def random_ridges(n, hmax, secs, look, snow_p):
    """n random ridges (owner 2026-11-21: more variety): 1-4 peaks, heights, steepness, snow, the rock's tint and the
    speed all differ; snow is likelier on the higher peaks -> [(peaks, secs, look)] (the old draws, same seed)"""
    out = []
    for _ in range(n):
        k = _rr.choice((1, 2, 2, 3, 3, 4))
        slope = _rr.uniform(.85, 1.5)
        x, peaks = 2.0, []
        for _ in range(k):
            h = _rr.uniform(hmax * .5, hmax)
            peaks.append((round(x), h, _rr.random() < snow_p * h / hmax))
            x += _rr.uniform(2.5, 4.5)
        t = _rr.choice(TINTS)
        rock = tuple(max(0, min(255, c + d)) for c, d in zip(look["rock"], t))
        out.append((peaks, round(secs * _rr.uniform(.8, 1.25)), dict(rock=rock, snow=look["snow"], haze=look["haze"],
                                                                      slope=slope)))
    return out


def ridges(sc, layer, items, hs, pause):
    """the old rare_crossings of ridges: one Pass object, right to left on the bottom rows, each crossing one of the
    ridges (sprite variants) at a speed between theirs; the first comes after a pause"""
    sprites, speeds = [], []
    for peaks, secs, look in items:
        w, px = ridge(peaks, hs, **look)
        sprites.append((w, od.sprite_of(sc, [px], w, hs)))
        speeds.append((W + w) / secs)
    sprites.sort(key=lambda s: -s[0])                         # the widest first: it is the object's own (the cost)
    wmax = sprites[0][0]
    sc.obj(sprites[0][1], layer, Pass([(W, H - hs), (-wmax, H - hs)], od.old_speed(Range(min(speeds), max(speeds))), dir="fwd",
                                      pause=Range(*pause), flip=False), variants=[s for _, s in sprites])


def scene():
    sc = Scene(W, H, seed=37)
    sc.layer("sky", z=0).state(od.frame_px(render(lambda x, y: mix((40, 125, 255), (155, 210, 255), y / 10),
                                                   screen=True)))

    # --- clouds (far behind the mountains, middle and near in front), at most two at once, left to right
    clouds = sc.group("clouds", 2, min=1)                       # the old counter: 1-2 over all, and one per layer
    od.crossings(sc, sc.layer("clouds-far", z=1), od.relatives({
        "big-high": cloud_cross(0.6, 4.5, 1.6, 1, 70), "big-mid": cloud_cross(4.5, 5.0, 1.7, 1, 80),
        "big-low": cloud_cross(8.6, 4.8, 1.6, 1, 75)}, "clouds-far"), pause=(0, 6000), group=(sc.group("clouds-far", 1), clouds))
    far = [([(2, 4.0, True), (6, 3.0, True), (9, 3.6, True)], 100, FAR),
           ([(2, 3.4, True), (5, 4.2, True)], 90, FAR),
           ([(2, 2.4, False), (6, 4.2, True), (10, 2.8, False)], 100, FAR)] + random_ridges(12, 4.4, 95, FAR, .9)
    near = [([(2, 1.8, False), (6, 2.4, False), (10, 1.6, False)], 55, NEAR),
            ([(2, 2.0, False), (5, 3.0, True), (8, 1.8, False)], 60, NEAR)] + random_ridges(12, 3.0, 55, NEAR, .5)
    ridges(sc, sc.layer("peaks-far", z=2), far, 5, (120000, 360000))
    ridges(sc, sc.layer("peaks-near", z=3), near, 3, (180000, 480000))
    od.crossings(sc, sc.layer("clouds-mid", z=4), od.relatives({
        "mid-top": cloud_cross(1.8, 3.0, 1.1, 1, 35), "mid-centre": cloud_cross(6.2, 3.2, 1.1, 1, 38),
        "mid-bottom": cloud_cross(10.0, 3.4, 1.2, 1, 33)}, "clouds-mid"), pause=(1000, 8000), group=(sc.group("clouds-mid", 1), clouds))
    od.crossings(sc, sc.layer("clouds-near", z=5), od.relatives({
        "near-a": cloud_cross(3.0, 4.0, 1.4, 1, 28), "near-b": cloud_cross(9.0, 3.6, 1.3, 1, 30)}, "clouds-near"),
        pause=(6000, 20000), group=(sc.group("clouds-near", 1), clouds))

    # --- birds: high and low, one at a time over both
    birds = sc.group("birds", 1)
    od.birds(sc, sc.layer("birds-high", z=6), rows=(1, 2, 3), seed=9, pause=(5000, 20000), group=birds, when=None)
    od.birds(sc, sc.layer("birds-low", z=7), rows=(7, 8, 9), seed=10, pause=(10000, 30000), group=birds, when=None,
             kinds=("swallow", "single", "flock", "sparrows", "crow", "pair"))

    # --- the balloon's moves: down (with the burner), left, right; the airliner and its wake
    for v in ("dip", "drift_l", "drift_r", "fly", "flare"):
        sc.var(v)
    # down: `dip` counts 0 -> 36 over 3.6 s: sunk while below 26 (2.6 s), the burner from 10 (1 s) to the end
    # one wind for all three (owner 2026-11-28: no shift you wait for that does not come, no two at once): a shift
    # 6-10 s after the end of the last one, down four times as often as left or right
    sc.event(Range(6000, 10000), "dip", 36, rise_ms=3600, hold=0, fall_ms=0, when="!fly", after_end=True,
             group="wind", weight=4)
    sc.event(None, "drift_l", 1, rise_ms=0, hold=Range(1400, 2600), fall_ms=0, group="wind")
    sc.event(None, "drift_r", 1, rise_ms=0, hold=Range(1400, 2600), fall_ms=0, group="wind")
    # the airliner: `fly` rises 0 -> 1 over 2.5 s (it comes in, the air stirs), holds while the wake shakes the balloon
    sc.event(Range(240000, 600000), "fly", 1, rise_ms=2500, hold=7600, fall_ms=0)
    sc.event(Range(500, 1500), "flare", 1, rise_ms=0, hold=Range(300, 900), fall_ms=0, when="fly>0.99")

    plane = sc.layer("plane", z=8)
    lit = lambda ch, on: od.lc(PLANE_C[ch], floor=0) if ch != "." and (ch != "w" or on) else (0, 0, 0, 0)
    spr = sc.sprite([[[lit(ch, on) for ch in row] for row in PLANE] for on in (True, False)], phase_ms=400)
    sc.obj(spr, plane, Pass([(-PLANE_W, PLANE_TOP), (W, PLANE_TOP)], od.old_speed(PLANE_SPEED), dir="any",
                            pause=Range(60000, 60000), flip=True), when="fly", fade_ms=300, motion="trail")

    calm = sc.layer("balloon", z=9, when="!fly>0.99", fade_ms=400)
    calm.state(balloon(0, 1, 0), when="dip+dip<26", fade_ms=100)
    calm.state(balloon(-1, 0, 0), when="drift_l,fly>0.2+!fly>0.44", fade_ms=100)
    calm.state(balloon(1, 0, 0), when="drift_r,fly>0.68+!fly>0.99", fade_ms=100)
    calm.state(balloon(0, 0, 0), fade_ms=100)
    burner = sc.layer("burner", z=10)
    burner.state(flame(0, 1), when="dip>10+dip<26", fade_ms=100)
    burner.state(flame(0, 0), when="dip>=26", fade_ms=100)
    burner.flicker([(NECK[0], y) for y in range(NECK[1], NECK[1] + 3)], strength=.2, period_ms=Range(150, 400))

    wake = sc.layer("wake", z=11, when="fly>0.99", fade_ms=150)
    still = balloon(0, 0, 0)
    body = sc.sprite([[[still[y * W + x] for x in range(BX, BX + BW)] for y in range(BH)]])
    shaker = sc.obj(body, wake, Hover(WAKE, speed=8, dwell=Range(200, 600)), motion="snap")
    fl = flame(0, 0)
    # the burner on the shaken balloon: neck and flame, flickering .8-1 (a phase per 100 ms, as the old frames)
    fire = [[[(*(round(c * k) for c in fl[y * W + NECK[0]][:3]), fl[y * W + NECK[0]][3])] for y in (NECK[1], NECK[1] + 1)]
            for k in (1, .85, .95, .8, 1, .9)]
    sc.obj(sc.sprite(fire, phase_ms=100), wake, attach=(shaker, NECK[0] - BX, NECK[1]), when="flare", fade_ms=150,
           motion="snap")
    sc.warmup(60000)
    return sc


if __name__ == "__main__":
    out = _P(__file__).resolve().parents[2] / ".build" / "scenes" / "13x11" / "balloon.lps"
    out.parent.mkdir(parents=True, exist_ok=True)
    scene().write(out)
    print(out)
