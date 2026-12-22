"""Shared outdoor pieces for new-style scenes (scene.py): the shared drawings (ledlib.py)
(their colours and drawing code are reused), redone with the scene model: map states by value, tints,
brightness, objects for clouds and birds, particles for rain and snow, events and objects for lightning.

Values (as before, from HA or /flags): time = morning|day|evening|night, season = spring|summer|autumn|winter,
moon = new|first|full|last, weather = 0..5 (>= 1 windy, >= 2 rain or snow, >= 4 dense, >= 5 thunder),
thaw = true: a winter day above zero, its rain is rain and not snow (the snow on the ground stays).
Everything is written so that with no values at all a plain day shows."""
import math
import random

import ledlib
from ledlib import srgb, mix, smooth, led_hex, render, render_overlay, cloud_cross, bird_mix
from scene import Range, ByValue, ByVar, Rect, Pass, Plane, Still

W, H = ledlib.W, ledlib.H

# --- conditions
NIGHT, EVENING, MORNING = "time=night", "time=evening", "time=morning"
WET = "weather>=2"
OUTDOORS = "!time=night+!weather>=2"
STORM = "weather>=5+!season=winter"
SNOWS = "season=winter+!thaw"               # what falls: snow in winter unless it thaws, rain otherwise
TOD = {"day": "!time=evening|night", "evening": EVENING, "night": NIGHT}


def rains(when):
    """`when` (one conjunction) + it falls as rain (the complement of SNOWS)"""
    return f"{when}+!season=winter,{when}+thaw"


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


def px_of(cells):
    """{(x, y): rgba} -> a visible W*H RGBA list (cells off the canvas are dropped)"""
    out = [(0, 0, 0, 0)] * (W * H)
    for (x, y), c in cells.items():
        if 0 <= x < W and 0 <= y < H:
            out[y * W + x] = c
    return out


def tops(frame):
    """the first drawn cell of every column of a frame (roofs, crowns, the ground): where falling snow lands"""
    return [(x, min(y for y in range(H) if frame[y * W + x][3] == 255)) for x in range(W)]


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


def old_speed(v):
    """A Pass speed as the approved scenes showed it: the core used to run every crossing at least 1 px/s (a hidden
    floor, removed 2026-11-28 with the layer sheets), so the slower speeds written here kept that look; keep it."""
    if isinstance(v, Range):
        return Range(max(1.0, v.lo), max(1.0, v.hi))
    return max(1.0, v)


def path_speed(spec):
    """a ClipSpec's straight crossing -> (path [(x, y)], speed px/s)"""
    (t0, x0, y0), (t1, x1, y1) = spec.path[0], spec.path[-1]
    return [(x0, y0), (x1, y1)], abs(x1 - x0) / ((t1 - t0) / 1000)


# --- the sky's companions --------------------------------------------------------------------------

def clouds(sc, layer, pause=(20000, 90000), col=(235, 242, 255), seed="clouds", rows=None, most=2, specs=None, dry=1,
           least=0, also=None):
    """Fair-weather clouds crossing (old sakura: big / small / high, each with a random relative): one Pass
    object each, all in the group 'clouds' (1 at once, `most` while it rains), not at night.
    rows=[(y, half-width, half-height), ...]: the shared set instead: a white cloud per row
    (30 + 6 i s across) and a grey one (34 + 6 i s, a third as often), and a random relative of each white one.
    specs=[(y, half-width, half-height, seconds across), ...]: a scene's own white clouds (the old
    random_crossings of cloud_cross), each with a random relative as before. dry: how many at once while it does not
    rain (the old two-layer scenes allowed 2). least: the group's minimum (a number or ByValue, default 0): below
    it a cloud starts without waiting for its pause. also: a second group every cloud joins (a cap over several
    kinds of crossing)."""
    rr = random.Random(seed)
    weight = []
    if specs is not None:
        col = (255, 255, 255)
        base = list(specs)
        specs = [cloud_cross(y, w, h, 1, secs) for (y, w, h, secs) in base]
    elif rows is None:
        specs = [cloud_cross(1.3, 2.6, .8, 1, 40, col=col), cloud_cross(2.6, 1.8, .55, 1, 26, col=col),
                 cloud_cross(0.4, 2.2, .7, 1, 45, col=col)]
        base = ((1.3, 2.6, .8, 40), (2.6, 1.8, .55, 26), (0.4, 2.2, .7, 45))
    else:
        white, grey = (250, 252, 255), (205, 210, 222)
        col = white
        specs = [cloud_cross(y, w, h, 1, 30 + 6 * i, white) for i, (y, w, h) in enumerate(rows)]
        specs += [cloud_cross(y, w, h, 1, 34 + 6 * i, grey) for i, (y, w, h) in enumerate(rows)]
        weight = [1] * len(rows) + [3] * len(rows)
        base = [(y, w, h, 30 + 6 * i) for i, (y, w, h) in enumerate(rows)]
    for (y, w, h, secs) in base:
        specs.append(cloud_cross(max(-0.5, y + rr.uniform(-.6, .6)), w * rr.uniform(.75, 1.25),
                                 h * rr.uniform(.8, 1.2), 1, secs * rr.uniform(.8, 1.2), col))
    grp = sc.group("clouds", most if dry == most else ByValue("weather", {1: dry, 2: most}), min=least)
    out = []
    for i, spec in enumerate(specs):
        sp = sprite_of(sc, spec.phases, spec.w, spec.h)
        path, speed = path_speed(spec)
        k = weight[i] if i < len(weight) else 1                # a rarer cloud waits longer
        out.append(sc.obj(sp, layer, Pass(path, old_speed(Range(speed * .85, speed * 1.15)), dir="any",
                                          pause=Range(pause[0] * k, pause[1] * k), flip=False),
                          when="!time=night", group=grp if also is None else (grp, also), max_alive=1))
    return out


def relatives(items, layer):
    """the old random_crossings' relatives: every cloud (a cloud_cross ClipSpec, or (spec, frame_ms)) gets one at another
    height, size and speed, seeded by the old layer's name as before -> {name: ClipSpec}, the old ones first"""
    rr = random.Random(f"clouds/{layer}")
    out = {k: (v[0] if isinstance(v, tuple) else v) for k, v in items.items()}
    for k in list(out):
        args = getattr(out[k], "cloud_args", None)
        if args and len(out) < 15:
            y, w, h, d, secs, col = args
            out[f"{k}-r"] = cloud_cross(max(-0.5, y + rr.uniform(-.6, .6)), w * rr.uniform(.75, 1.25),
                                        h * rr.uniform(.8, 1.2), d, secs * rr.uniform(.8, 1.2), col)
    return out


def crossings(sc, layer, specs, pause, group=None, when=None):
    """an old random_crossings layer -> one Pass object per crossing (a ClipSpec: its sprite, path and speed, always
    the old way round; mirrored going left if the spec was), all in `group`; each waits the old pause x n (n crossings
    shared the old layer's pauses). snap specs on whole pixels (with their trail), the others smooth."""
    n = len(specs)
    out = []
    for spec in specs.values():
        sp = sprite_of(sc, spec.phases, spec.w, spec.h, spec.phase_ms)
        path, speed = path_speed(spec)
        motion = ("trail" if spec.trail else "snap") if spec.snap else "smooth"
        out.append(sc.obj(sp, layer, Pass(path, old_speed(speed), dir="fwd", pause=Range(pause[0] * n, pause[1] * n),
                                          flip=spec.flip), when=when, group=group, motion=motion))
    return out


def birds(sc, layer, rows=(0, 1, 2), n=12, seed=3, pause=(10000, 30000), kinds=None, group=None, specs=None,
          when=OUTDOORS, col=None, dark=False):
    """Birds of mixed kinds (ledlib.bird_mix: own wing beats, whole pixels), one at a time, while it is
    light and dry. Each kind is a Pass object; their pauses are n times the old pause, so together
    they cross about as often as the old layer did. group: share another set's group (one bird at once over
    both); specs={name: ClipSpec} the scene's own crossings (ledlib.birds) instead of bird_mix. col / dark: one colour
    for all birds, dark silhouettes against a sunset (as bird_mix)."""
    grp = sc.group("birds", 1) if group is None else group
    out = []
    if specs is None:
        specs = bird_mix(rows, n, seed=seed, col=col, dark=dark, **({"kinds": kinds} if kinds else {}))
    for name, spec in specs.items():
        sp = sprite_of(sc, spec.phases, spec.w, spec.h, spec.phase_ms)
        path, speed = path_speed(spec)
        if path[0][0] > path[1][0]:
            path = path[::-1]                                   # drawn facing right; Pass mirrors it going left
        out.append(sc.obj(sp, layer, Pass(path, old_speed(speed), dir="any", pause=Range(pause[0] * n, pause[1] * n), flip=True),
                          when=when, group=grp, motion="trail" if spec.trail else "snap", max_alive=1))
    return out


def moon(sc, x, y, z, lift=None):
    """The moon by its phase at night (2 x 2 at x, y; full by default; first: left column dim, last: right
    column dim, new: none), hidden in heavy weather, dimmed behind the light overcast. Its own layer at z, below the
    rain (the drops pass in front of it) and so under the night tint; `lift` (a layer above the tints) gets a light
    sprite per phase that adds back what the night tint takes (the old `lit` exception), a drop in front included.
    lift=None: a scene without a night tint (the time of day is in its sky and ground), nothing to add back."""
    lit = (250, 245, 215)
    shapes = {"full": (1.0, 1.0), "first": (.25, 1.0), "last": (1.0, .25)}
    when = NIGHT + "+!weather>=4"
    L = sc.layer("moon", z=z, when=when, fade_ms=2000)
    keep = 1 - TINTS["night"][1]                           # what the night tint leaves of the moon

    def px(al, ar, k):
        out = [(0, 0, 0, 0)] * (W * H)
        for dx, a in ((0, al), (1, ar)):
            for dy in (0, 1):
                out[(y + dy) * W + x + dx] = lc(lit, a * k)
        return out
    conds = {"first": "moon=first", "last": "moon=last", "full": "!moon=first|last|new"}
    for wet in (True, False):
        for nm in ("first", "last", "full"):
            k = .35 if wet else 1.0
            L.state(px(*shapes[nm], k), when=conds[nm] + ("+" + WET if wet else ""), fade_ms=2000)
            if lift is None:
                continue
            al, ar = shapes[nm]
            c = lc(lit)[:3]
            spr = sc.sprite([[[(*c, round(255 * a * k * (1 - keep))) for a in (al, ar)]] * 2])
            sc.obj(spr, lift, Still((x, y)), when=when + "+" + conds[nm] + ("+" if wet else "+!") + WET,
                   fade_ms=2000, blend="light")
    return L


def overcast(sc, layer_z, seed=7, heavy_rows=4):
    """Rain clouds by the weather (drawn in the old way): weather 2-3 a see-through band over rows 0-2,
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
    """Time of day over a scene drawn in daylight (the evening veil is back: in an older
    table it had slipped into a comment)."""
    for col, a, cond in TINTS.values():
        sc.tint((*srgb(*col), a * 255), when=cond, z=z, fade_ms=3000)


def levels(sc):
    """Scene brightness in steps: day +1, night -1, heavy weather (>= 4) another -1."""
    sc.brightness(ByValue("time", {"day": 1, "night": -1}))
    sc.brightness(ByValue("weather", {3: 0, 4: -1}))


def precip(sc, far, near, snow_on=None, land="first", max_lying=12):
    """Rain or snow while weather >= 2 (snow in winter unless it thaws: SNOWS), particles over the whole width at three depths:
    a far plane behind the trees (dim, slow), a middle and a near one in front (brighter, faster). The
    weather sets the density and the slant. snow_on (a surface mask: cells, Rect, Mask): the middle plane's
    snowflakes lie there (`land` 'first': the first cell reached, roofs and tops; 'scatter': over a field of
    several rows), 20-40 s each, at most `max_lying`; the far ones fall behind, the near ones fall through."""
    rain = lc((175, 195, 235), .85, floor=0)
    # light rain (weather 2-3) falls about half as fast and sparser than a downpour (>= 4)
    for when, rate, vel in ((WET + "+!weather>=4", ByValue("weather", {2: 5, 3: 8}), Range(4, 6)),
                            ("weather>=4", ByValue("weather", {4: 22, 5: 25}), Range(8, 11))):
        sc.particles([rain, lc((165, 185, 225), .75, floor=0)],
                     [Plane(far, share=2, speed=.7, bright=.55), Plane(near, share=2, speed=1, bright=.85),
                      Plane(near, share=1, speed=1.3, bright=1)],
                     rate=rate, velocity=vel, drift=ByValue("weather", {2: .5, 5: 2.5}), max_alive=56,
                     when=rains(when))
    flake = lc((235, 240, 255), 1, floor=0)
    surf = None if snow_on is None else sc.surface(snow_on, max_lying)
    extra = {} if surf is None else dict(lie_ms=Range(20000, 40000), melt_ms=2000)
    sc.particles([flake, lc((225, 232, 250), .85, floor=0)],
                 [Plane(far, share=2, speed=.7, bright=.6), Plane(near, share=2, speed=1, bright=.9, surface=surf, land=land),
                  Plane(near, share=1, speed=1.3, bright=1)],
                 rate=ByValue("weather", {1: 0, 2: 1.3, 3: 1.6, 4: 2.8}), velocity=Range(.5, .9), wobble=.35,
                 drift=ByValue("weather", {2: .15, 5: .7}), max_alive=56, when=WET + "+" + SNOWS, **extra)


def lightning(sc, bolts, light):
    """Thunder (weather >= 5, not in winter): the old three strikes (bolt right, bolt left, far glow only). Each strike
    is an event on its own variable (one group: a strike 5-12 s after the end of the last while it storms, the three in
    turn from a bag; up to 6, held 70 ms, back over 650 ms);
    while it is up the bolt (a Still object on `bolts`, a layer behind the tree) shows, a linked full-picture glow
    sprite on `light` (a layer above the tints) adds light over everything, the tree included, in two levels as it
    dies down, and the scene brightness rises with the variable (+6 steps at the peak, +3 for the far glow)."""
    strikes = [("flash_r", [(11, 0), (11, 1), (10, 2), (10, 3), (11, 3), (11, 4), (12, 5)], 11, 2.5, 5.5),
               ("flash_l", [(1, 0), (2, 1), (2, 2), (1, 3), (1, 4), (0, 5), (1, 5)], 1.5, 2.5, 5.5),
               ("flash_far", [], 6, 0.5, 6.5)]

    def glow(st, gx, gy, r):
        def smp(x, y):
            k = st * max(0.0, 1 - math.hypot(x - gx, (y - gy) * .9) / r) ** 1.5
            k = max(k, st * .43 * max(0.0, 1 - y / 7.0))
            return ((230, 235, 255), k) if k > .01 else None
        f = frame_px(render_overlay(smp))
        return sc.sprite([[[f[yy * W + xx] for xx in range(W)] for yy in range(H)]])
    for k, (var, bolt, gx, gy, r) in enumerate(strikes):
        sc.var(var, 0)
        # one storm schedule for the three (owner 2026-11-28: never two at once): a strike 5-12 s after the end of
        # the last, each kind equally often (about the old combined rate)
        sc.event(*((Range(5000, 12000),) if not k else (None,)), var, 6, rise_ms=0, hold=70, fall_ms=650,
                 **(dict(when=STORM, after_end=True) if not k else {}), group="lightning")
        sc.brightness(ByVar(var, scale=1 if bolt else .5))
        parent = None
        if bolt:
            x0, y0 = min(p[0] for p in bolt), min(p[1] for p in bolt)
            bw, bh = max(p[0] for p in bolt) - x0 + 1, max(p[1] for p in bolt) - y0 + 1
            px = lc((255, 250, 240))
            spr = sc.sprite([[[px if (x0 + xx, y0 + yy) in bolt else (0, 0, 0, 0) for xx in range(bw)]
                              for yy in range(bh)]])
            parent = sc.obj(spr, bolts, Still((x0, y0)), when=f"{var}>3", fade_ms=0, motion="snap")
        for st, cond in ((.3, f"{var}>4"), (.15, f"{var}>0.5")):
            sc.obj(glow(st, gx, gy, r), light, Still((0, 0)), when=cond, fade_ms=0, blend="light", link=parent,
                   motion="snap")


# --- the shared sky and ground of the scenes that draw the time of day themselves -----

SEASONS = {"spring": "season=spring", "summer": "!season=spring|autumn|winter", "autumn": "season=autumn",
           "winter": "season=winter"}                    # summer is the default (no value)
SKIES = {   # name: (top, bottom, condition), screen colours; the first that holds wins
    "night": ((12, 18, 60), (35, 45, 105), NIGHT),
    "wet-morning": ((95, 105, 140), (165, 160, 175), MORNING + "+" + WET),
    "wet-evening": ((60, 55, 95), (120, 100, 125), EVENING + "+" + WET),
    "morning": ((80, 130, 230), (255, 190, 160), MORNING),
    "evening": ((70, 55, 160), (255, 145, 75), EVENING),
    "overcast": ((105, 120, 150), (165, 175, 190), WET),
    "clear": ((40, 125, 255), (160, 215, 255), None),
}
SUN_AT = {"clear": (2.0, 1.5), "morning": (1.5, 5.0), "evening": (11.0, 5.0)}
SUN_COL = {"clear": (255, 245, 190), "morning": (255, 210, 140), "evening": (255, 150, 60)}
STARS = [(1, 1), (4, 0), (7, 2), (10, 1), (12, 3), (3, 3), (8, 0)]
SHADE = {"evening": ((40, 20, 50), .35), "night": ((5, 8, 30), .35)}   


# the meadow of the scenes with a plain one: (top, bottom) by season
GRASS = {"spring": ((95, 195, 60), (45, 140, 40)), "summer": ((60, 170, 45), (30, 115, 35)),
         "autumn": ((175, 145, 45), (120, 85, 30)), "winter": ((228, 235, 252), (185, 200, 235))}


def meadow(season, depth, p, flowers):
    """the plain meadow: the season's grass at `depth` (0 top .. 1 bottom), flowers {(x, y): colour} in spring and,
    paler, in summer"""
    c = mix(*GRASS[season], depth)
    if season in ("spring", "summer") and p in flowers:
        c = mix(c, flowers[p], .8 if season == "spring" else .5)
    return c


def season_cond(names):
    """a set of seasons -> one literal (summer, the default, by exclusion)"""
    names = set(names)
    if names >= set(SEASONS):
        return None
    if "summer" in names:
        return "!season=" + "|".join(s for s in SEASONS if s not in names)
    return "season=" + "|".join(s for s in SEASONS if s in names)


def sky(sc, horizon, z=0, stars=None):
    """The sky by the time of day and the weather (seven skies, a sun and stars), map states that
    crossfade over 3 s; the stars twinkle at night (a flicker that is off by day). horizon(x) -> the ground line."""
    stars = STARS if stars is None else stars

    def frame(nm):
        top, bot, _ = SKIES[nm]

        def s(x, y):
            t = max(0.0, min(1.0, y / max(1.0, horizon(x))))
            if nm in ("morning", "evening"):
                c = mix(top, bot, max(0.0, 1 - (horizon(x) - y) / 2.6) ** 1.5)
            else:
                c = mix(top, bot, t)
            if nm in SUN_AT:
                sx, sy = SUN_AT[nm]
                c = mix(c, SUN_COL[nm], math.exp(-((round(x) - sx) ** 2 + (round(y) - sy) ** 2) / (2 * .9 ** 2)))
            if nm == "night" and (round(x), round(y)) in stars:
                c = mix(c, (200, 205, 255), .55)
            return c
        return frame_px(render(s, screen=True))
    L = sc.layer("sky", z=z)
    for nm, (_, _, cond) in SKIES.items():
        L.state(frame(nm), when=cond, fade_ms=3000)
    L.flicker(stars, strength=ByValue("time", {"night": .35}), period_ms=Range(2500, 6000))
    return L


def over(d, t):
    """the RGBA that, laid over d, gives t (both opaque); (0, 0, 0, 0) where nothing is needed (a veil solved per
    pixel, so a static picture under it gives exactly the target)"""
    if d[3] < 255 or t[3] < 255:
        return (0, 0, 0, 0) if d == t else t
    need = 0.0
    for dv, tv in zip(d[:3], t[:3]):
        if tv < dv:
            need = max(need, (dv - tv) / dv)
        elif tv > dv:
            need = max(need, (tv - dv) / (255 - dv))
    a8 = min(255, math.ceil(need * 255 - 1e-9))
    if a8 <= 0:
        return (0, 0, 0, 0)
    return (*(max(0, min(255, round(dv + (tv - dv) * 255 / a8))) for dv, tv in zip(d[:3], t[:3])), a8)


def ground(sc, draw, z, name="ground"):
    """The ground: draw(season, x, y[, light]) -> a screen colour, None (sky) or (colour, 'lit')
    (not shaded: a lamp, snow catching the moonlight). Layer `name` at z holds a map state per season (the day
    picture); a layer `dusk` at z + 1 lays the evening and night shade over it, solved per pixel so that the day
    picture under it gives exactly the old shaded one (lit pixels included). Both are static (cached)."""
    import inspect
    with_light = len(inspect.signature(draw).parameters) >= 4

    def fr(sn, td):
        sh = SHADE.get(td)

        def smp(x, y):
            c = draw(sn, x, y, td) if with_light else draw(sn, x, y)
            if c is None:
                return None
            if len(c) == 2 and c[1] == "lit":
                return (c[0], 1.0)
            return (mix(c, sh[0], sh[1]) if sh else c, 1.0)
        return frame_px(render_overlay(smp))

    def group(frames):
        """{season: frame} -> [(frame, seasons)] with equal frames merged"""
        out = []
        for sn, f in frames.items():
            for g in out:
                if g[0] == f:
                    g[1].append(sn)
                    break
            else:
                out.append((f, [sn]))
        return out
    day = {sn: fr(sn, "day") for sn in SEASONS}
    G = sc.layer(name, z=z)
    for f, sns in group(day):
        G.state(f, when=season_cond(sns), fade_ms=3000)
    D = sc.layer("dusk", z=z + 1)
    D.veil = True
    for td in ("evening", "night"):
        ov = {sn: [over(d, t) for d, t in zip(day[sn], fr(sn, td))] for sn in SEASONS}
        for f, sns in group(ov):
            sc_ = season_cond(sns)
            D.state(f, when=TOD[td] + ("" if sc_ is None else "+" + sc_), fade_ms=3000)
    return G, D, day


def wind_waves(sc, z, area, col, wavelength, when=None, levels=((.12, 6000), (.3, 4000), (.42, 2500))):
    """Waves of wind light running right over `area` (a Mask / Rect) by the weather (the old sin^3 pattern of
    village / field): calm, a breeze (1-3), strong (>= 4); each a crest of `col` at the old strength, as fast as the
    old pattern moved (a wavelength per period). Three layers, one shown at a time."""
    out = []
    for (amp, period), cond in zip(levels, ("!weather>=1", "weather>=1+!weather>=4", "weather>=4")):
        L = sc.layer(f"wind-{len(out)}", z=z, when=cond + ("" if when is None else "+" + when), fade_ms=2000)
        L.state([(0, 0, 0, 0)] * (W * H))
        L.wave(area, "right", speed=wavelength * 1000 / period, width=4, colour=lc(col, amp, floor=0))
        out.append(L)
    return out


# --- the frame every outdoor scene shares: what passes behind its ground, what falls in front --------

def weather_behind(sc, moon_at, heavy_rows=4, **clouds_kw):
    """Between the sky (z 0) and the scene's own ground (z 6): clouds 1 (`clouds_kw`: as clouds()), rain clouds 2, the
    moon 3, lightning bolts 4, the far rain 5. -> what weather_front needs"""
    clouds(sc, sc.layer("clouds", z=1), **clouds_kw)
    overcast(sc, layer_z=2, heavy_rows=heavy_rows)
    moon(sc, *moon_at, z=3)
    return sc.layer("bolts", z=4), sc.layer("rain-far", z=5)


def weather_front(sc, behind, **snow_kw):
    """In front of everything: rain or snow 20 (`snow_kw`: where the snow lies, as precip()), the brightness by time and
    weather, the light of a lightning 22; the scene starts lived-in (warmup)."""
    bolts, rain_far = behind
    precip(sc, rain_far, sc.layer("rain", z=20), **snow_kw)
    levels(sc)
    lightning(sc, bolts, sc.layer("light", z=22))
    sc.warmup(40000)
