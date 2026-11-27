"""Shared outdoor pieces for new-style scenes (scene.py): the same drawings as scenery.py / ledlib.py
(their colours and drawing code are reused), redone with the scene model: map states by value, tints,
brightness, objects for clouds and birds, particles for rain and snow, a clip for lightning.

Values (as before, from HA or /flags): time = morning|day|evening|night, season = spring|summer|autumn|winter,
moon = new|first|full|last, weather = 0..5 (>= 1 windy, >= 2 rain or snow, >= 4 dense, >= 5 thunder).
Everything is written so that with no values at all a plain day shows."""
import math
import random

import ledlib
from ledlib import srgb, mix, smooth, led_hex, render, render_overlay, cloud_cross, bird_mix
from scene import Range, ByValue, Rect, Pass, Plane

W, H = ledlib.W, ledlib.H

# --- conditions (same as scenery.py)
NIGHT, EVENING, MORNING = "time=night", "time=evening", "time=morning"
WET = "weather>=2"
OUTDOORS = "!time=night+!weather>=2"
STORM = "weather>=5+!season=winter"
TOD = {"day": "!time=evening|night", "evening": EVENING, "night": NIGHT}


# --- colour conversion: the old frame strings -> RGBA lists for scene.py -------------------------

def hexrgba(h):
    """'rrggbb[aa]' -> (r, g, b, a)"""
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), int(h[6:8], 16) if len(h) > 6 else 255)


def frame_px(f):
    """an old frame string 'N:rrggbb[aa] ...' (render / render_overlay) -> the visible W*H list of RGBA
    (pixels it leaves out are transparent)"""
    out = [(0, 0, 0, 0)] * (W * H)
    for tok in f.split():
        n, v = tok.split(":")
        out[int(n)] = hexrgba(v)
    return out


def lc(col, alpha=1.0, floor=45):
    """a screen colour -> the linear LED RGBA the old render wrote for it (srgb, saturate 1.5, floor)"""
    return hexrgba(led_hex(col, alpha, floor=floor))


def sprite_of(sc, phases, w, h, phase_ms=100):
    """old sprite phases [{(x, y): 'rrggbb[aa]'}] -> a scene sprite (a pure white pixel, the plane's strobe,
    becomes a warm white: docs/drawing.md)"""
    warm = lambda c: (255, 246, 228, c[3]) if min(c[:3]) >= 250 else c
    rows = [[[warm(hexrgba(ph[(x, y)])) if (x, y) in ph else (0, 0, 0, 0) for x in range(w)] for y in range(h)]
            for ph in phases]
    return sc.sprite(rows, phase_ms=max(1, phase_ms))


def path_speed(spec):
    """a ClipSpec's straight crossing -> (path [(x, y)], speed px/s)"""
    (t0, x0, y0), (t1, x1, y1) = spec.path[0], spec.path[-1]
    return [(x0, y0), (x1, y1)], abs(x1 - x0) / ((t1 - t0) / 1000)


# --- the sky's companions --------------------------------------------------------------------------

def clouds(sc, layer, pause=(20000, 90000), col=(235, 242, 255), seed="clouds"):
    """Fair-weather clouds crossing (old sakura: big / small / high, each with a random relative): one Pass
    object each, all in the group 'clouds' (1 at once, 2 while it rains), not at night."""
    rr = random.Random(seed)
    specs = [cloud_cross(1.3, 2.6, .8, 1, 40, col=col), cloud_cross(2.6, 1.8, .55, 1, 26, col=col),
             cloud_cross(0.4, 2.2, .7, 1, 45, col=col)]
    for (y, w, h, secs) in ((1.3, 2.6, .8, 40), (2.6, 1.8, .55, 26), (0.4, 2.2, .7, 45)):
        specs.append(cloud_cross(max(-0.5, y + rr.uniform(-.6, .6)), w * rr.uniform(.75, 1.25),
                                 h * rr.uniform(.8, 1.2), 1, secs * rr.uniform(.8, 1.2), col))
    grp = sc.group("clouds", ByValue("weather", {1: 1, 2: 2}))
    out = []
    for spec in specs:
        sp = sprite_of(sc, spec.phases, spec.w, spec.h)
        path, speed = path_speed(spec)
        out.append(sc.obj(sp, layer, Pass(path, Range(speed * .85, speed * 1.15), dir="any",
                                          pause=Range(*pause), flip=False),
                          when="!time=night", group=grp, max_alive=1))
    return out


def birds(sc, layer, rows=(0, 1, 2), n=12, seed=3, pause=(10000, 30000)):
    """Birds of mixed kinds (ledlib.bird_mix: own wing beats, whole pixels), one at a time, while it is
    light and dry. Each kind is a Pass object; their pauses are n times the old pause, so together
    they cross about as often as the old layer did."""
    grp = sc.group("birds", 1)
    out = []
    for name, spec in bird_mix(rows, n, seed=seed).items():
        sp = sprite_of(sc, spec.phases, spec.w, spec.h, spec.phase_ms)
        path, speed = path_speed(spec)
        if path[0][0] > path[1][0]:
            path = path[::-1]                                   # drawn facing right; Pass mirrors it going left
        out.append(sc.obj(sp, layer, Pass(path, speed, dir="any", pause=Range(pause[0] * n, pause[1] * n), flip=True),
                          when=OUTDOORS, group=grp, motion="trail" if spec.trail else "snap", max_alive=1))
    return out


def moon(sc, x, y, z):
    """The moon by its phase at night (2 x 2 at x, y; full by default; first: left column dim, last: right
    column dim, new: none), hidden in heavy weather, dimmed behind the light overcast. Its own layer at z,
    above the tints, so the night tint leaves it bright (the old `lit` exception)."""
    lit = (250, 245, 215)
    shapes = {"full": (1.0, 1.0), "first": (.25, 1.0), "last": (1.0, .25)}
    L = sc.layer("moon", z=z, when=NIGHT + "+!weather>=4", fade_ms=2000)

    def px(al, ar, k):
        out = [(0, 0, 0, 0)] * (W * H)
        for dx, a in ((0, al), (1, ar)):
            for dy in (0, 1):
                out[(y + dy) * W + x + dx] = lc(lit, a * k)
        return out
    conds = {"first": "moon=first", "last": "moon=last", "full": "!moon=first|last|new"}
    for nm in ("first", "last", "full"):
        L.state(px(*shapes[nm], .35), when=conds[nm] + "+" + WET, fade_ms=2000)
    for nm in ("first", "last", "full"):
        L.state(px(*shapes[nm], 1.0), when=conds[nm], fade_ms=2000)
    return L


def overcast(sc, layer_z, seed=7, heavy_rows=4):
    """Rain clouds by the weather (scenery.overcast's drawing): weather 2-3 a see-through band over rows 0-2,
    >= 4 a dark solid one down to row 4; colours for day / evening / night. The old band slid sideways; here a
    slow lighter crest runs over it instead."""
    rnd = random.Random(seed)
    blobs = [(rnd.uniform(0, W), rnd.uniform(-.5, 2.5), rnd.uniform(1.2, 2.4)) for _ in range(9)]
    edge = [rnd.uniform(-.6, .6) for _ in range(W)]

    def band(col, dark, rows, alpha):
        out = [(0, 0, 0, 0)] * (W * H)
        for y in range(rows + 1):
            for x in range(W):
                bottom = rows - .5 + edge[x] + .4 * math.sin(x * .9)
                if y > bottom + .5:
                    continue
                k = 0.0
                for bx, by, r in blobs:
                    d = min(abs(x - bx), W - abs(x - bx))
                    k = max(k, smooth(1 - math.hypot(d / r, (y - by) / (r * .7))))
                a = alpha * (1.0 if y < bottom - .5 else .6)
                out[y * W + x] = lc(mix(dark, col, k), a)
        return out
    looks = {"day": ((190, 195, 210), (140, 145, 160)), "evening": ((150, 125, 160), (95, 80, 110)),
             "night": ((55, 62, 92), (30, 34, 55))}
    heavy = {k: (mix(c, (0, 0, 0), .35), mix(d, (0, 0, 0), .45)) for k, (c, d) in looks.items()}
    L = sc.layer("overcast", z=layer_z, when=WET, fade_ms=3000)
    for lvl in ("heavy", "light"):
        for tod in ("evening", "night", "day"):
            c, d = (heavy if lvl == "heavy" else looks)[tod]
            pix = band(c, d, heavy_rows if lvl == "heavy" else 2, .95 if lvl == "heavy" else .75)
            L.state(pix, when=TOD[tod] + ("+weather>=4" if lvl == "heavy" else "+!weather>=4"), fade_ms=3000)
    L.wave(Rect(0, 0, W, heavy_rows + 1), "right", speed=.6, width=6, strength=.25)
    return L


TINTS = {"night": ((5, 10, 40), .3, NIGHT),
         "evening": ((70, 30, 80), .35, EVENING),
         "morning": ((255, 220, 170), .07, MORNING),
         "overcast": ((130, 140, 160), .35, "!time=night|evening|morning+weather>=2")}


def tints(sc, z):
    """Time of day over a scene drawn in daylight (scenery.TINTS; the evening veil is back: in the old
    table it had slipped into a comment)."""
    for col, a, cond in TINTS.values():
        sc.tint((*srgb(*col), a * 255), when=cond, z=z, fade_ms=3000)


def levels(sc):
    """Scene brightness in steps: day +1, night -1, heavy weather (>= 4) another -1."""
    sc.brightness(ByValue("time", {"day": 1, "night": -1}))
    sc.brightness(ByValue("weather", {3: 0, 4: -1}))


def precip(sc, far, near, winter="season=winter"):
    """Rain or snow while weather >= 2 (snow in winter), particles over the whole width at three depths:
    a far plane behind the trees (dim, slow), a middle and a near one in front (brighter, faster). The
    weather sets the density and the slant."""
    rain = lc((175, 195, 235), .85, floor=0)
    sc.particles([rain, lc((165, 185, 225), .75, floor=0)],
                 [Plane(far, share=2, speed=.7, bright=.55), Plane(near, share=2, speed=1, bright=.85),
                  Plane(near, share=1, speed=1.3, bright=1)],
                 rate=ByValue("weather", {1: 0, 2: 9, 3: 12, 4: 22, 5: 25}), velocity=Range(8, 11),
                 drift=ByValue("weather", {2: .5, 5: 2.5}), max_alive=56, when=WET + "+!" + winter)
    flake = lc((235, 240, 255), 1, floor=0)
    sc.particles([flake, lc((225, 232, 250), .85, floor=0)],
                 [Plane(far, share=2, speed=.7, bright=.6), Plane(near, share=2, speed=1, bright=.9),
                  Plane(near, share=1, speed=1.3, bright=1)],
                 rate=ByValue("weather", {1: 0, 2: 1.3, 3: 1.6, 4: 2.8}), velocity=Range(.5, .9), wobble=.35,
                 drift=ByValue("weather", {2: .15, 5: .7}), max_alive=56, when=WET + "+" + winter)


def lightning(sc, layer, hidden=lambda x, y: False):
    """Thunder (weather >= 5, not in winter): the old three strikes (bolt right, bolt left, far glow only), each a
    clip played every so often; frames as before (flash 70 ms, fade 180 ms, second flash 60 ms, fade 400 ms).
    hidden(x, y): pixels where the bolt is behind something (the tree) and is not drawn."""
    strikes = [
        ([(11, 0), (11, 1), (10, 2), (10, 3), (11, 3), (11, 4), (12, 5)], 11, 2.5, 5.5),
        ([(1, 0), (2, 1), (2, 2), (1, 3), (1, 4), (0, 5), (1, 5)], 1.5, 2.5, 5.5),
        ([], 6, 0.5, 6.5)]
    # (ms from the start, glow strength, bolt alpha): the old four steps, linear between them
    keys = [(0, .7, 1.0), (70, .7, 1.0), (250, .25, 0), (250, .45, .6), (310, .45, .6), (710, .05, 0), (900, 0, 0)]

    def at(t):
        for (t0, s0, b0), (t1, s1, b1) in zip(keys, keys[1:]):
            if t0 <= t < t1:
                u = (t - t0) / (t1 - t0) if t1 > t0 else 1
                return s0 + (s1 - s0) * u, b0 + (b1 - b0) * u
        return 0, 0
    for bolt, gx, gy, r in strikes:
        frames = []
        for t in range(0, 900, 40):
            st, bk = at(t)

            def smp(x, y, st=st, bk=bk, bolt=bolt, gx=gx, gy=gy, r=r):
                p = (round(x), round(y))
                if bk and p in bolt and abs(x - round(x)) < .5 and not hidden(*p):
                    return ((255, 250, 240), bk)
                k = st * max(0.0, 1 - math.hypot(x - gx, (y - gy) * .9) / r) ** 1.5
                k = max(k, st * .43 * max(0.0, 1 - y / 7.0))
                return ((230, 235, 255), k) if k > .01 else None
            frames.append(frame_px(render_overlay(smp)))
        sc.clip(frames, 40, layer, when=STORM, every=Range(9000, 36000))
