#!/usr/bin/env python3
"""Sea at sunset (scene v2): a violet-to-orange sky with the low sun, a blue sea with the sun's path, a strip of sand, a
lighthouse on a rock on the left; small clouds with dark bellies and lit rims drift across. A fixed sunset: the scene
reads no values (as before). The old drawing is kept pixel for pixel; the motion is redone with the scene model:

- the sunset warmth breathes (the sky is a sprite of 40 phases, 12 s round, as the old loop);
- the three old clouds drift right, each on its own, at slightly different speeds with pauses between;
- waves: every sea pixel moves between trough and crest on its own rhythm (a colour flicker over the old crest /
  trough colours, the sun's path shimmering with them), a slow brighter swell runs towards the shore, a glint runs
  down the middle of the sun's path;
- surf: now and then a wave runs up the sand (variable `surf`, two events: a full one and a smaller one), its foam
  line moves from the water's edge onto the sand and back, the sand stays wet behind it and dries;
- the lighthouse: its beam sweeps over the sky and the sea and the lamp flashes when it faces the viewer (a light
  sprite of 75 phases, 6 s a turn, as the old one);
- a sailboat now and then crosses the horizon either way (right to left twice as often), behind the lighthouse, the
  sea moving under it; seagulls (dark silhouettes) cross one at a time;
- warmup: the scene starts lived-in.
Inventory and the check against the old scene: sea-sunset.inventory.md."""
import math
import sys
from pathlib import Path as _P
sys.path.insert(0, str(_P(__file__).resolve().parents[2] / "tools" / "lib"))
from ledlib import mix, smooth, render, sprite_px                         # noqa: E402
from scene import Scene, Range, Rect, ByVar, Pass, Still                  # noqa: E402
import outdoors as od                                                    # noqa: E402

W, H = 13, 11
HZ = 6.0                          # horizon: sky rows 0-5, sea rows 6-9, sand row 10
SKY_PHASES, BEAM_PHASES = 40, 75  # 40 x 300 ms = the old 12 s breath, 75 x 80 ms = one 6 s turn of the beam
# the old clouds: (x at the loop start, row, half-width, half-height, darkness of the belly)
CLOUDS = [(3, 1.3, 2.6, .85, .6), (9.5, 2.5, 2.1, .7, .5), (6, .4, 1.6, .5, .4)]
CLOUD_SPEED = 13 / 12             # px/s: 13 px per 12 s loop
# the sea's moods per pixel, trough .. crest: (wave value, sun-path shimmer); the old sines spread over these
WAVES = [(-1, .45), (-.5, .6), (0, .75), (.5, .9), (1, 1.05)]
SHIP_SPEED = 13 / (180 * .133)    # px/s: the old 24 s across 13 px
FOAM = (250, 248, 240)


def sweep(x, y, power, rot):
    """the old beam: from the lamp (1, 5) towards angle rot, hidden while it faces away"""
    if rot is None or math.sin(rot) >= 0.3:
        return 0.0
    k = max(0.0, math.cos(math.atan2(y - 5, x - 1) - rot)) ** power
    return k * max(0, 1 - math.hypot(x - 1, y - 5) / 11)


def tower(x, y):
    return 4.5 <= y < 8.5 and abs(x - 1) < .5


def rock(x, y):
    return y >= 8.5 and x <= 2 and y - 8.5 <= (2 - x) * 1.2 + .6


def picture(breathe=.5, wave=0.0, shimmer=.75, glint=0.0, rot=None, flash=0.0):
    """the old frame without the clouds, the surf and the ship: the warmth `breathe` 0..1, every sea pixel at one
    `wave` value (-1 trough .. 1 crest) and sun-path `shimmer`, a `glint` on the path, the beam at angle `rot`
    (None: none) and the lamp's `flash` 0..1. Sampled at pixel centres as the old render (ss=1)."""
    def s(x, y):
        if y < HZ - 0.5:
            t = max(0.0, y / HZ)
            c = mix((70, 55, 160), (255, 145, 75), t ** 1.8)
            c = mix(c, (255, 160, 90), breathe * .15 * t)
            sx, sy = round(x), round(y)
            sun = math.exp(-((sx - 7) ** 2 + (sy - 5) ** 2) / (2 * 0.8 ** 2))
            c = mix(c, (255, 240, 170), sun)
            glow = max(0, 1 - math.hypot(x - 7, (y - 5) * 1.3) / 4) ** 2
            c = mix(c, (255, 200, 110), glow * (.2 + .06 * breathe))
            c = mix(c, (255, 240, 180), sweep(x, y, 18, rot) * .5)
        elif y < 9.5:
            dpt = (y - HZ + .5) / 4
            c = mix((45, 95, 205), (12, 45, 150), dpt)
            c = mix(c, (130, 185, 255), smooth(wave * 1.4) * (.35 + dpt * .2))      # crests
            c = mix(c, (5, 25, 100), smooth(-wave * 1.4) * .35)                    # troughs
            rx, ry = round(x), round(y)
            band = math.exp(-((rx - 7) ** 2) / (2 * (0.55 + (ry - 6) * .15) ** 2))
            c = mix(c, (255, 200, 80), band * (0.6 - (ry - 6) * .08) * (shimmer + glint))
            c = mix(c, (255, 230, 170), sweep(x, y, 24, rot) * .25 * (1 - dpt))
        else:
            c = (230, 190, 110)
        if rock(x, y):
            c = (70, 60, 60)
        if 5.5 <= y < 8.5 and abs(x - 1) < .5:
            c = (210, 35, 30) if int(y + .5) % 2 == 0 else (190, 165, 130)
        if 4.5 <= y < 5.5 and abs(x - 1) < .5:
            c = mix((210, 150, 60), (255, 250, 210), flash)
        if not tower(x, y):
            lx, ly = round(x), round(y)
            halo = math.exp(-((lx - 1) ** 2 + (ly - 5) ** 2) / (2 * (0.8 + 0.7 * flash) ** 2))
            c = mix(c, (255, 235, 160), halo * (0.25 + 0.4 * flash))
        return c
    return od.frame_px(render(s, screen=True, ss=1))


def cloud_sprite(sc, cy, w, h, dark):
    """an old cloud alone: the dark belly and the lit rim as one veil (the two old mixes in one), rows on the old rows"""
    cx = math.ceil(w) + 1
    top = math.floor(cy - h)
    sw, sh = 2 * cx + 1, math.ceil(cy + h) - top + 1

    def smp(x, y):
        d = math.hypot((x - cx) / w, (y + top - cy) / h)
        a1 = smooth(max(0, 1 - d)) * dark
        a2 = min(1.0, smooth(max(0, 1 - abs(d - .75) / .25)) * max(0, y + top - cy + .3) * .45)
        a = 1 - (1 - a1) * (1 - a2)
        if a <= 0:
            return None
        c = tuple(((100, 55, 105)[i] * a1 * (1 - a2) + (255, 170, 120)[i] * a2) / a for i in range(3))
        return (c, a)
    px = sprite_px(smp, sw, sh, ss=4, ssx=8, floor=0)
    return od.sprite_of(sc, [px], sw, sh), sw, top


def ship_sprite(sc, direction):
    """the old sailboat (3 x 3: sail on rows 4-5, hull on row 6), its sail drawn for the way it sails"""
    top = HZ - 2

    def smp(x, y):
        y += top
        if HZ - 0.5 <= y <= HZ + 0.4 and -0.5 <= x <= 2.0:
            return ((25, 15, 20), 1.0)
        if direction < 0:
            in_sail = HZ - 2.5 <= y < HZ - 0.5 and 0 <= x + 0.5 <= (y - (HZ - 2.5)) * 0.75 + 0.5
        else:
            in_sail = HZ - 2.5 <= y < HZ - 0.5 and 0 <= 1.5 - x + 0.5 <= (y - (HZ - 2.5)) * 0.75 + 0.5
        return ((245, 240, 230), 1.0) if in_sail else None
    return od.sprite_of(sc, [sprite_px(smp, 3, 3, floor=0, ssx=32)], 3, 3)


def scene():
    sc = Scene(W, H, seed=23)
    rest = picture()

    # --- the sky with the sun, breathing (rows 0-5)
    sky = sc.layer("sky", z=0)
    rows = []
    for k in range(SKY_PHASES):
        f = picture(breathe=.5 + .5 * math.sin(2 * math.pi * k / SKY_PHASES))
        rows.append([[f[y * W + x] for x in range(W)] for y in range(6)])
    sc.obj(sc.sprite(rows, phase_ms=12000 // SKY_PHASES), sky, Still((0, 0)), motion="snap")

    # --- the clouds drift right, each on its own
    clouds = sc.layer("clouds", z=1)
    for _, cy, w, h, dark in CLOUDS:
        spr, sw, top = cloud_sprite(sc, cy, w, h, dark)
        sc.obj(spr, clouds, Pass([(-sw, top), (W, top)], od.old_speed(Range(CLOUD_SPEED * .85, CLOUD_SPEED * 1.15)), dir="fwd",
                                 pause=Range(0, 6000), flip=False))

    # --- the sea and the sand: every sea pixel between trough and crest on its own rhythm, a swell, a glint
    sea = sc.layer("sea", z=2)
    sea.state([p if i // W >= 6 else (0, 0, 0, 0) for i, p in enumerate(rest)])
    moods = [picture(wave=v, shimmer=s) for v, s in WAVES]
    groups = {}
    for y in range(6, 10):
        for x in range(W):
            if tower(x, y) or rock(x, y):
                continue
            groups.setdefault(tuple(m[y * W + x] for m in moods), []).append((x, y))
    for cols, pixels in groups.items():
        sea.flicker(pixels, colours=list(cols), period_ms=Range(2500, 5000))
    sea.wave(Rect(0, 6, W, 4), "down", speed=.7, width=3, strength=.18)
    sea.wave([(7, y) for y in range(6, 10)], "down", speed=4 / 3, width=1.5,
             colour=picture(glint=.35)[7 * W + 7])

    # --- surf: a wave runs up the sand now and then, the foam line with it; the sand stays wet behind it and dries
    sc.var("surf")
    sc.event(Range(5000, 8000), "surf", 1, rise_ms=1800, hold=Range(200, 700), fall_ms=2800)
    sc.event(Range(9000, 16000), "surf", .6, rise_ms=1300, hold=300, fall_ms=2000)
    wet = sc.layer("wet", z=3, when="surf>0.6", fade_ms=2500)
    sand = od.lc((230, 190, 110))
    wet_c = od.lc(mix((230, 190, 110), (170, 130, 80), .4))
    wet.state([od.over(sand, wet_c) if i // W == 10 and not rock(i % W, 10) else (0, 0, 0, 0)
               for i in range(W * H)])
    foam = sc.layer("foam", z=4, when="surf", fade_ms=400, dy=ByVar("surf"))
    foam.state([od.lc(FOAM, .75 * (.8 + .2 * math.sin(x * 1.3)), floor=0) if y == 9 and not rock(x, y)
                else (0, 0, 0, 0) for y in range(H) for x in range(W)])
    foam.flicker(Rect(0, 9, W, 2), strength=.3, period_ms=Range(300, 900))

    # --- the sailboat on the horizon, either way (right to left twice as often), behind the lighthouse
    ships = sc.layer("ship", z=5)
    everything = sc.group("all", 2, min=1)                      # the old counter `all` (ship and gulls): 1-2
    grp = (sc.group("ships", 1), everything)
    for d, pause in ((-1, Range(20000, 80000)), (1, Range(50000, 160000))):
        path = [(W, HZ - 2), (-3, HZ - 2)] if d < 0 else [(-3, HZ - 2), (W, HZ - 2)]
        sc.obj(ship_sprite(sc, d), ships, Pass(path, od.old_speed(SHIP_SPEED), dir="fwd", pause=pause, flip=False),
               group=grp, motion="snap")

    # --- the lighthouse: rock, tower, lamp
    lh = sc.layer("lighthouse", z=6)
    lh.state([p if rock(i % W, i // W) or tower(i % W, i // W) else (0, 0, 0, 0) for i, p in enumerate(rest)])

    # --- the beam and the lamp's flash: a light veil per phase, solved so that over the scene at rest it gives the
    # old frame exactly
    veils = []
    for k in range(BEAM_PHASES):
        rot = 2 * math.pi * k / BEAM_PHASES
        f = picture(rot=rot, flash=max(0.0, math.sin(rot)) ** 6)
        veils.append([od.over(d, t) for d, t in zip(rest, f)])
    used = [i for i in range(W * H) if any(v[i][3] for v in veils)]
    x0, x1 = min(i % W for i in used), max(i % W for i in used)
    y0, y1 = min(i // W for i in used), max(i // W for i in used)
    beam = sc.sprite([[[v[y * W + x] for x in range(x0, x1 + 1)] for y in range(y0, y1 + 1)] for v in veils],
                     phase_ms=6000 // BEAM_PHASES)
    sc.obj(beam, sc.layer("light", z=7), Still((x0, y0)), motion="snap")

    # --- seagulls, dark against the sunset
    od.birds(sc, sc.layer("gulls", z=8), rows=(0, 1, 2), seed=8, pause=(12000, 35000), when=None,
             kinds=("gull", "single", "pair", "big", "flock"), col=(20, 18, 24), dark=True,
             group=(sc.group("birds", 1), everything))
    sc.warmup(40000)
    return sc


if __name__ == "__main__":
    out = _P(__file__).resolve().parents[2] / ".build" / "scenes" / "13x11" / "sea-sunset.lps"
    out.parent.mkdir(parents=True, exist_ok=True)
    scene().write(out)
    print(out)
