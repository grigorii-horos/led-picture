#!/usr/bin/env python3
"""One big hot-air balloon close up (remake of the static 'balloon'): pixel-exact
envelope wide at the top and narrowing down (the old one was a cylinder, owner), in
horizontal red / yellow stripes, shaded on the right; ropes, a basket, a burner.
High up in a blue sky (no ground), nine big and medium clouds drift at two speeds.

Layers (player with layers / segments, 2026-11-17), so nothing repeats every minute:
- base: just the sky gradient (one still frame);
- three cloud layers (far big and slow, medium, near), each a random pause or one
  crossing at its own height and speed - independent of each other;
- two bird layers (high: pair / flock / big bird / single, both directions; low:
  swallows / single), random pauses;
- layer "balloon": holds its place in the centre; the wind pushes it a pixel down
  (twice as often as sideways, owner), left or right and it comes back. Down: the
  burner comes on only after a pause, burns until the balloon is back up and about a
  second longer (owner: natural, like a pilot would do it)."""
import sys
from pathlib import Path as _P
sys.path.insert(0, str(_P(__file__).resolve().parents[2] / "tools" / "lib"))
import math
from ledlib import W, H, mix, smooth, render, render_overlay, write

F = 600
T = F / 10
# envelope rows: (y, first x, last x)
ENVELOPE = [(0, 4, 8), (1, 3, 9), (2, 3, 9), (3, 4, 8), (4, 5, 7)]
NECK = (6, 5)
ROPES = {(5, 6), (7, 6)}
# basket 3 x 2 with a darker rim on top (1 row read weakly, owner)
BASKET = {(5, 7): 1, (6, 7): 1, (7, 7): 1, (5, 8): 0, (6, 8): 0, (7, 8): 0}
# horizontal stripes by row (vertical ones with a blue middle merged with the sky, owner)
STRIPES = {0: (255, 30, 20), 1: (255, 200, 0), 2: (255, 30, 20), 3: (255, 200, 0), 4: (255, 30, 20)}
ROPE_C, BASKET_C, RIM_C = (90, 50, 20), (190, 105, 35), (105, 50, 15)
# clouds (x0, y, half-width, half-height, speed): many, big and medium, all over the sky
# (small ones read as specks, owner); wrap over 25 px so big ones leave the screen fully
CLOUDS = [(0, 0.2, 4.5, 1.6, 1), (13, 1.5, 3.0, 1.1, 2), (7, 3.6, 5.0, 1.7, 1), (20, 4.8, 3.0, 1.0, 2),
          (2, 6.4, 4.0, 1.4, 1), (16, 8.2, 4.8, 1.6, 1), (9, 10.2, 3.2, 1.1, 2), (22, 0.8, 3.4, 1.2, 1),
          (4, 9.0, 2.8, 1.0, 2)]
BIRD_C = (40, 30, 60)


def envelope(px, py):
    for y, x0, x1 in ENVELOPE:
        if py == y and x0 <= px <= x1:
            return True
    return False


def sky(k):
    p = k / F

    def s(x, y):
        c = mix((40, 125, 255), (155, 210, 255), y / 10)                         # sky, no ground (owner)
        for cx0, cy, w, h, sp in CLOUDS:
            cx = (cx0 + p * 25 * sp) % 25 - 6
            kk = min(1.0, 1.8 * smooth(1 - math.hypot((x - cx) / w, (y - cy) / h)))
            c = mix(c, (255, 255, 255), kk)
        return c
    return s


def balloon(dx, dy, fl, behind=None):
    """Layer frame: the balloon shifted by (dx, dy), burner flame 0..1; behind = {(x, y): colour}
    drawn where the balloon is not (the airliner passing behind it)."""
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
        if c is None and behind and (px, py) in behind:
            v = behind[(px, py)]
            return v if isinstance(v[0], tuple) else (v, 1.0)     # (colour, alpha) for the plane's trace
        return (c, 1.0) if c else None
    return render_overlay(s, floor=0)   # no floor: the plane's black stays off (the balloon's colours are all above it)


# --- an airliner flying past behind the balloon, banking into a turn; its wake shakes the
# balloon (owner 2026-11-22): big (10 x 3, nearly the screen's width), nose right; a dark
# silhouette like the birds, a red light on the wing, a white one blinking on the tail
PLANE = {   # 22 x 7, nose right, a 2-px fuselage; K fin, S fuselage, N nose, W wing, r red, w white light
    # (owner 2026-11-22: bigger, a thicker fuselage, straight across; cut by the edges is fine)
    "level": ["wK....................",
              "KKK...................",
              "KKKK..................",
              "SSSSSSSSSSSSSSSSSSSSN.",
              "SSSSSSSSSSSSSSSSSSSSSN",
              ".........WWWWW........",
              "..........WWWWWr......"]}
PLANE_W = 22
PLANE_C = {"K": (0, 0, 0), "S": (0, 0, 0), "N": (0, 0, 0), "W": (0, 0, 0),   # black: those LEDs go out
           "r": (255, 30, 30), "w": (255, 255, 255)}


def plane_px(pose, left, top, flip, blink):
    out = {}
    for yy, row in enumerate(PLANE[pose]):
        for xx, ch in enumerate(row):
            if ch == "." or (ch == "w" and not blink):
                continue
            x = left + (PLANE_W - 1 - xx if flip else xx)
            out[(x, top + yy)] = PLANE_C[ch]
    return out


def flyby(direction, seed):
    """~12 s: the airliner enters high, banks and curves down behind the balloon and out; as it
    passes behind, the wake shakes the balloon 1-2 px every 0.2-0.3 s (the burner flares when it
    drops), then it calms down back to the centre."""
    import random as _r
    rng = _r.Random(seed)
    n = 130
    frames = []
    shake, hold_left, fl = (0, 0), 0, 0.0
    prev_plane, prev_lft = {}, None
    axis, run_left = "y", 0
    for k in range(n):
        u = k / 100                                                     # the plane: frames 0..100
        lft = round(-PLANE_W + (W + PLANE_W) * u)
        # high in the corner (the fuselage on row 0), then the turn takes it down: the fuselage
        # through the gap under the envelope (row 6, only the ropes there), fin / wings behind
        top = 2                    # straight across: the fuselage on rows 5-6 under the envelope (owner: no climbing / diving)
        pose = "level"             # no bank: without the dive it did not read
        plane = plane_px(pose, lft if direction > 0 else W - PLANE_W - lft, top, direction < 0, (k // 4) % 2 == 0) if k < 100 else {}
        # the trace (owner 2026-11-22): right after a step the pixels it left stay dark at 1/3 for
        # one frame; the 100 ms crossfade between frames fades it out
        moved = prev_lft is not None and lft != prev_lft and prev_plane and plane      # a step, not a blink
        prev_lft = lft
        trace = {p: (c, 1 / 3) for p, c in prev_plane.items() if p not in plane} if moved else {}
        prev_plane = plane
        plane = {**trace, **plane}
        # the wake: from the nose under the balloon to the tail gone, 1 px, then 2, then 1
        # a step of at most 1 px per axis (owner 2026-11-22: up to 2 px away, but pixel by pixel)
        # before the wake: the air already stirs - a lazy pixel to one side and back (owner: it
        # stood still and then started jerking)
        if k < 25:
            pre = {5: (-direction, 0), 11: (0, 0), 17: (direction, 0)}
            if k in pre:
                shake = pre[k]
        # from when the nose comes under the balloon (owner: it began only halfway through)
        if 25 <= k < 100:
            if hold_left <= 0:
                amp = 1 if k < 40 or k >= 85 else 2
                # runs of 2-4 steps on one axis, a pause on switching (owner 2026-11-22: an x step
                # then a y step 0.2 s later read as two jerks, not a diagonal); a real diagonal rarely
                fresh = run_left <= 0                                         # after the pause
                if fresh:
                    axis = "y" if axis == "x" else "x"
                    run_left = rng.randint(2, 4)
                lo_y = -1                                                     # rises at most a pixel
                fx = lambda v: max(-amp, min(amp, v))
                fy = lambda v: max(lo_y, min(amp, v))
                dx = rng.choice((-1, 1))
                dy = rng.choice((-1, 1, 1))                                    # drops more than it rises
                if fx(shake[0] + dx) == shake[0]:
                    dx = -dx                                                   # at the edge: the other way
                if fy(shake[1] + dy) == shake[1]:
                    dy = -dy
                diag = False      # no diagonals at all: a diagonal then a straight step read as jerks too
                nx = fx(shake[0] + dx) if axis == "x" or diag else shake[0]
                ny = fy(shake[1] + dy) if axis == "y" or diag else shake[1]
                shake = (nx, ny)
                run_left -= 1
                hold_left = rng.randint(2, 3) + (3 if run_left == 0 else 0)   # a pause before the axis changes
            hold_left -= 1
        elif k >= 105 and k % 5 == 0:                                       # back to the centre, a pixel a step,
            if shake[0]:                                                    # one axis at a time
                shake = (shake[0] - (shake[0] > 0) + (shake[0] < 0), shake[1])
            elif shake[1]:
                shake = (shake[0], shake[1] - (shake[1] > 0) + (shake[1] < 0))
        fl = min(1.0, fl + .4) if shake[1] > 0 else max(0.0, fl - .25)      # burner while it drops
        frames.append(balloon(shake[0], shake[1], fl, plane))
    frames.append(balloon(0, 0, 0))
    return frames


def flame(k):
    """Flickering burner, frame k of a burn (100 ms frames)."""
    return .8 + .2 * math.sin(k * 3.7) * math.sin(k * 2.3)


def birds(direction, row):
    """A pair of birds across the sky, 10 s (100 ms frames), crisp flapping "v"."""
    out = []
    for k in range(100):
        step = int(k / 3)
        px_ = set()
        for off, ddy in ((0, 0), (-3, 1)):
            x = -2 + step // 2 + off
            if direction < 0:
                x = W - 1 - x
            y = row + ddy + (step // 6) % 2
            wy = y - 1 if step % 2 == 0 else y
            px_ |= {(x, y), (x - 1, wy), (x + 1, wy)}
        out.append(render_overlay(lambda x, y, s_=px_: (BIRD_C, 1.0) if (round(x), round(y)) in s_ else None))
    return out


from ledlib import Anim, EMPTY, birds as bird_kind, cloud_cross, random_crossings

A = Anim()
# base: just the sky (one still frame); clouds and birds live on their own layers
A.seg("sky", A.add([render(lambda x, y: mix((40, 125, 255), (155, 210, 255), y / 10), screen=True)],
                   "--- hold 60000 fade 0"))
# three independent cloud layers: slow big ones, medium ones, a near one; all with the
# wind (left -> right), random pauses, different heights, so the sky never repeats
random_crossings(A, "clouds-far", {
    "big-high": (cloud_cross(0.6, 4.5, 1.6, 1, 70, frame_ms=200), 200),
    "big-mid": (cloud_cross(4.5, 5.0, 1.7, 1, 80, frame_ms=200), 200),
    "big-low": (cloud_cross(8.6, 4.8, 1.6, 1, 75, frame_ms=200), 200)}, pause=(0, 6000), count="clouds")

# --- far mountain peaks under the balloon (owner 2026-11-21): ridges slide right -> left
# across the bottom, so the balloon seems to fly; snowy and bare peaks, two depths
# (far: pale, taller, slower; near: darker, faster) - parallax
from ledlib import ClipSpec, sprite_px  # noqa: E402
SKY_LOW = (155, 210, 255)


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


def ridge_cross(peaks, hs, secs, **kw):
    w, px = ridge(peaks, hs, **kw)
    return ClipSpec(w, hs, [px], [(0, W, H - hs), (secs * 1000, -w, H - hs)])


FAR = dict(rock=(75, 85, 150), snow=(245, 248, 255), haze=.22)
NEAR = dict(rock=(45, 60, 95), snow=(230, 236, 252), haze=.06)
def rare_crossings(layer, items, pause):
    """Like random_crossings, but a rare event (owner 2026-11-21: the peaks are not always
    there): the pause never chains to itself, so the board does not skip it at the start -
    the layer starts empty and a ridge comes only after pause[0]..pause[1] ms."""
    A.layer(layer)
    mid, jit = (pause[0] + pause[1]) // 2, (pause[1] - pause[0]) // 2
    A.seg(f"{layer}-none", A.add([EMPTY], f"--- hold {mid}±{jit} fade 0"), " ".join(f"{layer}-{n}" for n in items))
    for n, it in items.items():
        A.seg(f"{layer}-{n}", it, f"{layer}-none")


import random as _random  # noqa: E402
_rr = _random.Random("peaks")
TINTS = [(0, 0, 0), (12, -4, 10), (-8, -4, -18), (10, 6, -10)]        # bluish, violet, slate, warm grey


def random_ridges(n, hmax, hs, secs, look, snow_p):
    """n random ridges (owner 2026-11-21: more variety): 1-4 peaks, heights, steepness, snow,
    the rock's tint and the speed all differ; snow is likelier on the higher peaks."""
    out = {}
    for i in range(n):
        k = _rr.choice((1, 2, 2, 3, 3, 4))
        slope = _rr.uniform(.85, 1.5)
        x, peaks = 2.0, []
        for _ in range(k):
            h = _rr.uniform(hmax * .5, hmax)
            peaks.append((round(x), h, _rr.random() < snow_p * h / hmax))
            x += _rr.uniform(2.5, 4.5)
        t = _rr.choice(TINTS)
        rock = tuple(max(0, min(255, c + d)) for c, d in zip(look["rock"], t))
        out[f"r{i}"] = ridge_cross(peaks, hs, round(secs * _rr.uniform(.8, 1.25)),
                                   rock=rock, snow=look["snow"], haze=look["haze"], slope=slope)
    return out


rare_crossings("peaks-far", {
    "alps": ridge_cross([(2, 4.0, True), (6, 3.0, True), (9, 3.6, True)], 5, 100, **FAR),
    "twin": ridge_cross([(2, 3.4, True), (5, 4.2, True)], 5, 90, **FAR),
    "mixed": ridge_cross([(2, 2.4, False), (6, 4.2, True), (10, 2.8, False)], 5, 100, **FAR),
    **random_ridges(12, 4.4, 5, 95, FAR, .9)}, pause=(15000, 60000))       # twice as often (owner)
rare_crossings("peaks-near", {
    "hills": ridge_cross([(2, 1.8, False), (6, 2.4, False), (10, 1.6, False)], 3, 55, **NEAR),
    "snowcap": ridge_cross([(2, 2.0, False), (5, 3.0, True), (8, 1.8, False)], 3, 60, **NEAR),
    **random_ridges(12, 3.0, 3, 55, NEAR, .5)}, pause=(22000, 75000))
random_crossings(A, "clouds-mid", {
    "mid-top": cloud_cross(1.8, 3.0, 1.1, 1, 35),
    "mid-centre": cloud_cross(6.2, 3.2, 1.1, 1, 38),
    "mid-bottom": cloud_cross(10.0, 3.4, 1.2, 1, 33)}, pause=(1000, 8000), count="clouds")
random_crossings(A, "clouds-near", {
    "near-a": cloud_cross(3.0, 4.0, 1.4, 1, 28),
    "near-b": cloud_cross(9.0, 3.6, 1.3, 1, 30)}, pause=(6000, 20000), count="clouds")
# birds: two independent layers, different kinds, heights and directions
from ledlib import bird_mix  # noqa: E402  (2026-11-18: random kinds, own wing beats)
random_crossings(A, "birds-high", bird_mix((1, 2, 3), 12, seed=9), pause=(5000, 20000), count="birds")
random_crossings(A, "birds-low", bird_mix((7, 8, 9), 12, kinds=("swallow", "single", "flock", "sparrows", "crow", "pair"), seed=10),
    pause=(10000, 30000), count="birds")
# the balloon on top: centre / down with the burner / left / right
A.layer("balloon")
down = [balloon(0, 1, 0)]
down_p = ["--- hold 1000±250 fade 100"]                     # sunk; the pilot reacts after a pause
for k in range(16):                                          # burns 1.6 s down there ...
    down.append(balloon(0, 1, flame(k)))
    down_p.append("--- hold 0 fade 100")
for k in range(10):                                          # ... rises back and burns ~1 s more
    down.append(balloon(0, 0, flame(k + 16)))
    down_p.append("--- hold 0 fade 100")
# the airliner ~ every 7 min on average (owner 2026-11-22: 4-10 min): a centre visit takes ~5 s
# with what follows, so 2 in 162 -> one in ~81 visits ~ 7 min
A.seg("centre", A.add([balloon(0, 0, 0)], "--- hold 3000±1500 fade 100"),
      "centre:40 down:80 left:20 right:20 flyby-lr:1 flyby-rl:1")
for nm, d, sd in (("flyby-lr", 1, 5), ("flyby-rl", -1, 6)):
    fb = flyby(d, sd)
    A.seg(nm, A.add(fb, props=["--- hold 0 fade 100"] * len(fb)), "centre")
A.seg("down", A.add(down, props=down_p), "centre")
A.seg("left", A.add([balloon(-1, 0, 0)], "--- hold 2000±600 fade 100"), "centre")
A.seg("right", A.add([balloon(1, 0, 0)], "--- hold 2000±600 fade 100"), "centre")
# counters (owner 2026-11-18): how many of these may be on screen at once
A.counter("clouds", 1, 2)
A.counter("birds", 0, 1)
A.write("balloon", "hot-air balloon close up over the mountains: envelope in horizontal stripes (red, yellow), wide at the top and\n"
        "narrowing downwards, ropes, basket; high in the sky; layers: 3 cloud layers, 2 layers of different birds,\n"
        "sometimes distant mountains drift by below (snowy and bare peaks, 2 layers),\n"
        "the balloon stays in the centre, wind shifts it down (burner) / sideways - all independent and random")
