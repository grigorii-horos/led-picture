#!/usr/bin/env python3
"""Aquarium: teal-to-blue water, sand with pink coral and pebbles, swaying green weed,
three colourful fish, rising bubbles. 240 frames x 100 ms (24 s loop), seamless.
Layers (2026-11-17): base = water, rays, weed, coral (24 s loop); three fish layers (two
big, one small; clownfish, yellow, blue tang, small red-blue and pink; both ways, other
depths and speeds) and two bubble layers - random and independent."""
import sys
from pathlib import Path as _P
sys.path.insert(0, str(_P(__file__).resolve().parents[2] / "tools" / "lib"))
import math
from ledlib import W, H, mix, smooth, render, render_overlay, write, Anim, random_crossings, ClipSpec, led_hex, sprite_px

F = 240
CORAL = {(9, 9): (255, 80, 110), (10, 9): (255, 110, 140), (9, 8): (255, 90, 120), (10, 8): (255, 140, 160),
         (8, 9): (255, 120, 60)}
PEBBLES = {(3, 10): (230, 230, 240), (5, 10): (255, 150, 60), (7, 10): (180, 120, 255), (12, 10): (255, 210, 90)}
# fish shapes facing right: (dx, dy) offsets from the head -> colour key
# (a 3-pixel line looked like a stick, owner)
BIG = [(0, 0, "h"), (-1, 0, "s"), (-1, -1, "b"), (-1, 1, "b"), (-2, 0, "b"), (-3, -1, "t"), (-3, 1, "t")]
SMALL = [(0, 0, "h"), (-1, 0, "b"), (-2, -1, "t"), (-2, 1, "t")]
# (row, speed in widths per loop, direction, shape, colours)
FISH = [(2.5, 1, 1, BIG, {"h": (255, 120, 0), "s": (255, 255, 255), "b": (255, 120, 0), "t": (255, 90, 0)}),   # clownfish ->
        (5.8, 1, -1, BIG, {"h": (255, 225, 0), "s": (255, 225, 0), "b": (255, 225, 0), "t": (255, 150, 0)}),  # yellow <-
        (8.0, 2, 1, SMALL, {"h": (255, 40, 60), "b": (60, 90, 255), "t": (60, 90, 255)})]                    # small ->


def bilinear(px, py, fx, fy):
    return max(0.0, 1 - abs(px - fx)) * max(0.0, 1 - abs(py - fy))


def scene(p):
    a = 2 * math.pi * p

    def s(x, y):
        px, py = round(x), round(y)
        c = mix((40, 210, 220), (10, 60, 190), y / 10)                # water
        ray = max(0, math.sin((x + y * .5) * .8 - a)) ** 8
        c = mix(c, (150, 240, 255), ray * .25 * (1 - y / 10))
        if py == 10:
            c = (230, 200, 130)                                        # sand
        # weed: columns x = 1, 2 and 11, bending more at the top
        for wx, top in ((1, 4), (2, 6), (11, 5)):
            bend = .6 * math.sin(a * 2 + wx) * max(0, (9.5 - y) / 5)
            if top <= y <= 9.6 and abs(x - wx - bend) < .5:
                c = (40, 190, 60) if wx != 2 else (90, 220, 70)
        cor = CORAL.get((px, py)) or PEBBLES.get((px, py))
        if cor:
            c = cor
        # fish
        for row, sp, dirn, shape, cols in ():               # fish and bubbles are layers now
            hx = ((p * sp * 18) % 18 - 2.5) if dirn > 0 else (15.5 - (p * sp * 18) % 18)
            fy = row + .35 * math.sin(a * 3 + row)
            for dx, dy, key in shape:                                  # mirrored when swimming left
                wgt = bilinear(px, py, hx + dx * dirn, fy + dy)         # bilinear (owner's pick)
                if wgt > 0:
                    c = mix(c, cols[key], wgt)
        # bubbles from the coral
        for k in range(0):
            t = (p * 3 + k / 3) % 1
            bx, by = 9.5 + .4 * math.sin(t * 9 + k), 7.5 - t * 7.5
            wgt = bilinear(px, py, bx, by) * smooth((1 - t) / .2)
            c = mix(c, (220, 250, 255), wgt * .8)
        return c
    return s


def fish_frames(shape, cols, row, dirn, secs, ph=0.0):
    """One fish across the tank (enters and leaves fully off-screen), bobbing gently.
    A clip (2026-11-18; was a frame per 100 ms): the fish is a sprite, the board slides it
    bilinearly (owner's pick) and bobs it; mirrored when swimming left."""
    mnx, mny = min(d[0] for d in shape), min(d[1] for d in shape)
    w, h = 1 - mnx, max(d[1] for d in shape) - mny + 1
    px = {(dx - mnx, dy - mny): led_hex(cols[key]) for dx, dy, key in shape}
    x0, x1 = (-3.0, W + 3.5) if dirn > 0 else (W + 2.0, -4.5)
    left = (lambda hx: hx + mnx) if dirn > 0 else (lambda hx: hx)      # head -> sprite's left edge
    top = row + mny
    return ClipSpec(w, h, [px], [(0, left(x0), top), (int(secs * 1000), left(x1), top)],
                    wobble=[("y", .35, 8000, (ph / (2 * math.pi)) % 1)], snap=True, flip=dirn < 0)
    # whole pixels (owner 2026-11-21: animals crisp, only clouds and other soft things smooth; was bilinear)


def bubbles(bx0, n_b=3, secs=6.0, rise=7.5):
    """A few bubbles rising from bx0, wobbling, fading near the top. A clip: a column of
    bubbles (every other pixel) slid up bilinearly, swaying."""
    span = secs - (n_b - 1) * .9                       # each bubble's own rise
    v = rise / span                                    # px / s
    h = 2 * n_b - 1
    px = {(0, 2 * j): led_hex((220, 250, 255), .8) for j in range(n_b)}
    dist = 9.0 - (1.5 - h + 1)                         # top bubble 9 -> 1.5, the last one too
    dur = int(dist / v * 1000)
    return ClipSpec(1, h, [px], [(0, bx0, 9.0), (dur, bx0, 9.0 - dist)],
                    wobble=[("x", .4, int(span * 2 * math.pi / 9 * 1000), 0)], fade=(400, 1200))   # in: born at the coral, not popping up (2026-11-19)


CLOWN = {"h": (255, 120, 0), "s": (255, 255, 255), "b": (255, 120, 0), "t": (255, 90, 0)}
YELLOW = {"h": (255, 225, 0), "s": (255, 225, 0), "b": (255, 225, 0), "t": (255, 150, 0)}
SMALLC = {"h": (255, 40, 60), "b": (60, 90, 255), "t": (60, 90, 255)}
TANG = {"h": (40, 90, 255), "s": (255, 220, 0), "b": (40, 90, 255), "t": (255, 220, 0)}     # blue with yellow
PINK = {"h": (255, 90, 200), "b": (180, 60, 255), "t": (255, 90, 200)}                  # small, pink-violet

A = Anim()
A.seg("tank", A.add([render(scene(k / F), screen=True, ss=1) for k in range(F)]))
random_crossings(A, "fish-big-1", {
    "clown-lr": fish_frames(BIG, CLOWN, 2.5, 1, 24), "clown-rl": fish_frames(BIG, CLOWN, 3.5, -1, 20, 1),
    "tang-lr": fish_frames(BIG, TANG, 4.0, 1, 22, 2)}, pause=(1000, 8000), count="fish,all")
random_crossings(A, "fish-big-2", {
    "yellow-rl": fish_frames(BIG, YELLOW, 5.8, -1, 24, 3), "yellow-lr": fish_frames(BIG, YELLOW, 6.5, 1, 26, 4),
    "tang-rl": fish_frames(BIG, TANG, 5.0, -1, 21, 5)}, pause=(2000, 10000), count="fish,all")
random_crossings(A, "fish-small", {
    "small-lr": fish_frames(SMALL, SMALLC, 8.0, 1, 12), "small-rl": fish_frames(SMALL, SMALLC, 7.2, -1, 11, 1),
    "pink-lr": fish_frames(SMALL, PINK, 7.6, 1, 10, 2), "pink-rl": fish_frames(SMALL, PINK, 1.5, -1, 13, 3)},
    pause=(1000, 6000), count="fish,all")
random_crossings(A, "bubbles-coral", {"a": bubbles(9.5), "b": bubbles(9.7, 2, 5.0)}, pause=(500, 4000), count="bubbles,all")
random_crossings(A, "bubbles-left", {"a": bubbles(3.5, 2, 6.5)}, pause=(6000, 20000), count="bubbles,all")
# counters (owner 2026-11-18): how many of these may be on screen at once
A.counter("fish", 1, 2)
A.counter("bubbles", 0, 1)
A.counter("all", 1, 3)
A.write("aquarium", "aquarium: water turquoise -> blue, sand, pink corals, coloured pebbles, seaweed\n"
        "sways; layers: 3 fish layers (clownfish, yellow, blue-yellow, small ones; both directions, different\n"
        "depth and speed), bubbles at the coral and on the left - all random")
