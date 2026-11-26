"""Shared scenery driven by values (LD11, 2026-11-18): the sky by time of day and weather, the
moon by its phase, the ground by season with an evening / night shade, rain / storm / snow,
clouds and birds that know the weather. The values come from HA (automation.led_picture_flags)
or over HTTP (/flags?set=season=winter): time = morning|day|evening|night, season =
spring|summer|autumn|winter, moon = new|first|full|last,
weather = 0..5 (the weather's level, 2026-11-21: 0 calm, 1 a breeze, 2 a breeze and rain, 3 rain
and a stronger wind, 4 heavy rain / a downpour, 5 a thunderstorm - each level windier; scenes
show one look for a range: >= 1 the wind blows, >= 2 rain or snow falls, >= 4 dense, >= 5
lightning),
away / vacuum / heating = true|false. No sky / wind / temp values (owner: simpler): clouds
random (a full sky while it rains), snow in winter, rain otherwise.

Conditions are written so that with no values at all (HA away) a plain clear summer day shows;
layers draw in the order they are added (sky = base, clouds, ground, the rest)."""
import math
import random
from ledlib import (W, H, mix, smooth, render, render_overlay, Anim, EMPTY, ClipSpec, sprite_px, led_hex,
                    cloud_cross, bird_mix, random_crossings)

# --- conditions (',' or, '+' and, '!' not; at most 4 alternatives)
NIGHT, EVENING, MORNING = "time=night", "time=evening", "time=morning"
WET = "weather>=2"                                     # rain or snow falls
SNOWY = "season=winter"                                # what falls is snow (else rain)
CLEAR_DAY = "!time=night|evening|morning+!weather>=2"
OVERCAST_DAY = "time=day+weather>=2"
OUTDOORS = "!time=night+!weather>=2"                   # birds fly, kites fly (a breeze is fine)
STORM = "weather>=5+!season=winter"                    # thunder: lightning, dusk (no thunder in winter, owner)
BREEZE = "weather>=1"                                  # the wind blows (every level above 0 is windier)
WINDY = "weather>=4"
SEASONS = {"spring": "season=spring", "summer": "season=summer,!season=spring|autumn|winter",
           "autumn": "season=autumn", "winter": "season=winter"}

SKIES = {   # name: (top, bottom, condition) - screen colours
    "clear": ((40, 125, 255), (160, 215, 255), CLEAR_DAY),
    "overcast": ((105, 120, 150), (165, 175, 190), OVERCAST_DAY),
    "morning": ((80, 130, 230), (255, 190, 160), MORNING + "+!weather>=2"),
    "evening": ((70, 55, 160), (255, 145, 75), EVENING + "+!weather>=2"),     # = sea-sunset (owner)
    # rain in the morning / evening: grey skies, no sun or sunset band (2026-11-21, owner)
    "wet-morning": ((95, 105, 140), (165, 160, 175), MORNING + "+weather>=2"),
    "wet-evening": ((60, 55, 95), (120, 100, 125), EVENING + "+weather>=2"),
    "night": ((12, 18, 60), (35, 45, 105), NIGHT),
}
SUN_AT = {"clear": (2.0, 1.5), "morning": (1.5, 5.0), "evening": (11.0, 5.0)}
SUN_COL = {"clear": (255, 245, 190), "morning": (255, 210, 140), "evening": (255, 150, 60)}


def sky(A, horizon, stars=None):
    """The base: one still frame; the skies are variants of it (LD12) - a switch crossfades at
    once. horizon(x) -> y of the ground line (the ground layer covers what is below)."""
    stars = stars if stars is not None else [(1, 1), (4, 0), (7, 2), (10, 1), (12, 3), (3, 3), (8, 0)]

    def frame(nm):
        top, bot, _c = SKIES[nm]

        def s(x, y):
            t = max(0.0, min(1.0, y / max(1.0, horizon(x))))
            # morning / evening: the warm colour only near the horizon (as sea-sunset, owner
            # 2026-11-22: a linear blend made the red band too wide; ^1.8 was right there)
            if nm in ("morning", "evening"):         # ~2 rows of warm colour above the horizon, any sky height
                c = mix(top, bot, max(0.0, 1 - (horizon(x) - y) / 2.6) ** 1.5)
            else:
                c = mix(top, bot, t)
            if nm in SUN_AT:
                sx, sy = SUN_AT[nm]
                c = mix(c, SUN_COL[nm], math.exp(-((round(x) - sx) ** 2 + (round(y) - sy) ** 2) / (2 * .9 ** 2)))
            if nm == "night" and (round(x), round(y)) in stars:
                c = mix(c, (200, 205, 255), .55)
            return c
        return render(s, screen=True)
    others = [n for n in SKIES if n != "clear"]
    A.variants(*[(n, SKIES[n][2]) for n in others])
    A.seg("sky", A.add([frame("clear")], "--- hold 60000 fade 0", variants={n: [frame(n)] for n in others}))


def moon(A, x, y):
    """The moon at night by its phase (x, y = the top-left of a 2 x 2 disc): full - all four
    bright; first quarter - the right column bright, the left one dim; last - the other way;
    new moon - nothing (2026-11-21, owner: a 3 x 3 moon was too big; a half moon drawn
    with the dark side dim, not dark, reads better than a 1-px bar). Variants of one frame."""
    lit = (250, 245, 215)

    def disc(a_left, a_right):
        return {(0, 0): (lit, a_left), (0, 1): (lit, a_left), (1, 0): (lit, a_right), (1, 1): (lit, a_right)}
    shapes = {"full": disc(1.0, 1.0), "first": disc(.25, 1.0), "last": disc(1.0, .25), "new": {}}

    def fr(nm):
        px = shapes[nm]
        return render_overlay(lambda sx, sy: px.get((round(sx) - x, round(sy) - y)), floor=0) if px else EMPTY
    A.layer("moon", when=NIGHT + "+!weather>=4")       # heavy rain / a storm: behind the clouds
    A.variants(("first", "moon=first"), ("last", "moon=last"), ("new", "moon=new"))
    A.seg("moon", A.add([fr("full")], "--- hold 60000 fade 0", variants={n: [fr(n)] for n in ("first", "last", "new")}))


MOON_PX = lambda x, y: {(x + dx, y + dy) for dx in range(2) for dy in range(2)}   # for tint(lit=...)


def overcast(A, seed=7, heavy_rows=4):
    """Rain clouds by the weather level (2026-11-21, owner: in rain / a storm show the clouds and
    hide the moon; clouds by the weather in every scene): a band of cloud over the top rows,
    drifting slowly (a texture tiled every 13 px, slid one screen per 80 s - seamless); weather
    2-3 a lighter, see-through band over rows 0-2 (the moon shows dimly through it), 4-5 a dark,
    solid one down to row 4 (the moon gone). Colours by the time of day. Put it after the moon
    and the fair-weather clouds, before the ground / the front plane."""
    rnd = random.Random(seed)
    blobs = [(rnd.uniform(0, W), rnd.uniform(-.5, 2.5), rnd.uniform(1.2, 2.4)) for _ in range(9)]
    edge = [rnd.uniform(-.6, .6) for _ in range(W)]

    def band(col, dark, rows, alpha):
        w = 2 * W
        px = {}
        for y in range(rows + 1):
            for x in range(w):
                xx = x % W
                bottom = rows - .5 + edge[xx] + .4 * math.sin(xx * .9)
                if y > bottom + .5:
                    continue
                k = 0.0
                for bx, by, r in blobs:
                    d = min(abs(xx - bx), W - abs(xx - bx))
                    k = max(k, smooth(1 - math.hypot(d / r, (y - by) / (r * .7))))
                c = mix(dark, col, k)                     # lighter puffs on a darker body
                a = alpha * (1.0 if y < bottom - .5 else .6)
                px[(x, y)] = led_hex(c, a)
        return ClipSpec(w, rows + 1, [px], [(0, 0, 0), (80000, -W, 0)])
    looks = {"day": ((190, 195, 210), (140, 145, 160)), "evening": ((150, 125, 160), (95, 80, 110)),
             "night": ((55, 62, 92), (30, 34, 55))}
    heavy = {k: (mix(c, (0, 0, 0), .35), mix(d, (0, 0, 0), .45)) for k, (c, d) in looks.items()}
    A.layer("overcast", when=WET)
    names = [(f"{tod}-{lvl}", both(TOD[tod], "weather>=4" if lvl == "heavy" else "!weather>=4"))
             for tod in TOD for lvl in ("light", "heavy") if (tod, lvl) != ("day", "light")]
    A.variants(*names)

    def make(tod, lvl):
        c, d = (heavy if lvl == "heavy" else looks)[tod]
        return band(c, d, heavy_rows if lvl == "heavy" else min(2, heavy_rows), .95 if lvl == "heavy" else .75)
    A.seg("overcast", A.add(make("day", "light"), variants={n: make(*n.split("-")) for n, _ in names}))


def clouds(A, rows=((0.6, 2.6, .9), (1.8, 2.0, .6), (0.2, 3.4, 1.1)), col=(250, 252, 255), layers=2):
    """One or two cloud layers (hidden at night), more of them when it is cloudy (counters)."""
    grey = (205, 210, 222)
    items = {f"c{i}": cloud_cross(y, w, h, 1, 30 + 6 * i, col) for i, (y, w, h) in enumerate(rows)}
    items_grey = {f"g{i}": cloud_cross(y, w, h, 1, 34 + 6 * i, grey) for i, (y, w, h) in enumerate(rows)}
    random_crossings(A, "clouds-a", {**items, **items_grey}, pause=(3000, 15000), count="clouds",
                     weights={**{k: 3 for k in items}, **{k: 1 for k in items_grey}}, when="!time=night")
    if layers > 1:
        random_crossings(A, "clouds-b", items, pause=(8000, 25000), count="clouds", when="!time=night")
    A.counter("clouds", layers, layers, when="weather>=2")   # grey weather: the sky full of clouds
    A.counter("clouds", 1, layers, when="weather=1")          # a breeze: always a cloud or two
    A.counter("clouds", 0, 2)


TOD = {"day": "!time=evening|night", "evening": EVENING, "night": NIGHT}
ROUGH = {"calm": "!weather>=4", "rough": WINDY}


def both(a, b):
    """condition a AND condition b (each up to 2 alternatives)"""
    return ",".join(f"{x}+{y}" for x in a.split(",") for y in b.split(","))
# night .35 (owner 2026-11-23: was .7 - with the night -1 brightness step on top it went grey-brown
# mud, the colours gone; the clouds / tints already went .6 -> .3 for the same reason)
SHADE = {"day": None, "evening": ((40, 20, 50), .35), "night": ((5, 8, 30), .35)}


def ground(A, draw):
    """The ground layer (in front of the clouds): draw(season, x, y[, light]) -> colour or None
    (sky); (colour, "lit") is not darkened (a lit window, a lamp). One still frame, the season x
    light (day / evening / night - darkened) combinations are its variants (LD12)."""
    import inspect
    with_light = len(inspect.signature(draw).parameters) >= 4

    def fr(sn, td):
        sh = SHADE[td]

        def smp(x, y):
            c = draw(sn, x, y, td) if with_light else draw(sn, x, y)
            if c is None:
                return None
            if len(c) == 2 and c[1] == "lit":
                return (c[0], 1.0)
            return (mix(c, sh[0], sh[1]) if sh else c, 1.0)
        return render_overlay(smp)
    combos = [(sn, td) for sn in SEASONS for td in TOD if (sn, td) != ("summer", "day")]
    A.layer("ground")
    A.variants(*[(f"{sn}-{td}", both(SEASONS[sn], TOD[td])) for sn, td in combos])
    A.seg("ground", A.add([fr("summer", "day")], "--- hold 60000 fade 0",
                          variants={f"{sn}-{td}": [fr(sn, td)] for sn, td in combos}))


def _sheet(pts, w, h, col, alpha, ss=4, ssx=4):
    def smp(x, y):
        for xx, yy, ln in pts:
            if abs(x - xx) < .5 and yy - .5 <= y < yy + ln - .5:
                return (col, alpha)
        return None
    return sprite_px(smp, w, h, ss=ss, ssx=ssx)


def precip(A, seed=3):
    """Rain or snow on one layer while something falls (2026-11-21: weather >= 2; 2-3 sparse, 4-5 dense; the
    kind from the season - SNOWY), variants of one clip, all 24 s long: rain a
    screen of streaks moving down by sprite phases (12 phases, a row each; light: 11 streaks at
    125 ms, heavy: 20 at 85 ms); snow a strip of soft flakes slid 12 rows down per 24 s,
    swaying (light: 10 flakes, heavy: 20 and faster - 24 rows per 24 s)."""
    rnd = random.Random(seed)
    w = W + 2

    def streaks(n, col, al):
        pts = [(rnd.randrange(W) + 1, rnd.randrange(12)) for _ in range(n)]
        phases = []
        for k in range(12):
            px = {}
            for x, y in pts:
                for d in (0, 1):                                    # 2-px streak, wrapping every 12 rows
                    yy = (y + k + d) % 12
                    if yy < H:
                        px[(x, yy)] = led_hex(col, al)
            phases.append(px)
        return phases

    def snow(n, rows):
        flakes = []
        for _ in range(n):
            x, y = rnd.randrange(W), rnd.randrange(rows)
            for k in (0, rows):
                for wx in (x - W, x, x + W):
                    flakes.append((wx + 1, y + k))
        sh = rows + H

        def smp(sx, sy):
            best = 0.0
            for xx, yy in flakes:
                if abs(sx - xx) < 1 and abs(sy - yy) < 1:
                    best = max(best, smooth(1 - math.hypot(sx - xx, (sy - yy) * 1.1) / .55) * .9)
            return ((235, 240, 255), best) if best > 0 else None
        return ClipSpec(w, sh, [sprite_px(smp, w, sh, ssx=12)], [(0, -1, -rows), (24000, -1, 0)],
                        wobble=[("x", .35, 6000, 0)])
    light_rain = ClipSpec(w, H, streaks(11, (175, 195, 235), .55), [(0, -1, 0), (24000, -1, 0)], phase_ms=125)
    heavy_rain = ClipSpec(w, H, streaks(20, (165, 185, 225), .6), [(0, -1, 0), (24000, -1, 0)], phase_ms=85)
    A.layer("precip", when=WET)
    A.variants(("rain-heavy", "weather>=4+!season=winter"),         # weather 2-3: sparse, 4-5: dense
               ("snow", "!weather>=4+season=winter"),
               ("snow-heavy", "weather>=4+season=winter"))
    A.seg("precip", A.add(light_rain, variants={"rain-heavy": heavy_rain, "snow": snow(10, 12),
                                                "snow-heavy": snow(20, 24)}))
    thunder(A)                                     # every scene with weather gets the lightning too
    levels(A)


def levels(A):
    """The whole scene's brightness by the values, in scale steps (owner 2026-11-21): day +1,
    night -1, heavy rain / snow / a storm (weather >= 4) another -1; the lightning flashes +6
    from what that gives. Only for the scenes that follow the weather (precip() calls this)."""
    A.level(+1, "time=day")
    A.level(-1, NIGHT)
    A.level(-1, "weather>=4")


def thunder(A, strikes=None):
    """Lightning while weather >= 5 (2026-11-21, from tree-storm for every scene with weather):
    an overlay now and then - a jump of the 5-bit level with a bolt and a white glow around it,
    a second weaker flash, back down; three kinds: right, left, far behind (no bolt)."""
    strikes = strikes or [
        ([(11, 0), (11, 1), (10, 2), (10, 3), (11, 3), (11, 4), (12, 5)], 11, 2.5, 5.5, (6, 1, 4)),
        ([(1, 0), (2, 1), (2, 2), (1, 3), (1, 4), (0, 5), (1, 5)], 1.5, 2.5, 5.5, (6, 1, 4)),
        ([], 6, 0.5, 6.5, (4, 1, 2))]      # scale steps over the whole picture (owner 2026-11-21: +6 from the storm's level)
    A._flush_variants()                            # the last layer's variants first (their frames)
    variants = []
    for bolt, gx, gy, r, (b1, b2, b3) in strikes:
        def fr(st, bk, bolt=bolt, gx=gx, gy=gy, r=r):
            def smp(x, y):
                if bk and (round(x), round(y)) in bolt and abs(x - round(x)) < .5:
                    return ((255, 255, 255), bk)
                k = st * max(0.0, 1 - math.hypot(x - gx, (y - gy) * .9) / r) ** 1.5
                k = max(k, st * .43 * max(0.0, 1 - y / 7.0))      # the whole sky lights up, the ground hardly
                return ((230, 235, 255), k) if k > .01 else None
            return render_overlay(smp)
        frames = [fr(st, bk) for st, bk in ((.7, 1.0), (.25, 0), (.45, .6), (.05, 0))]
        ab = A.add(frames, f"--- fade 0 hold 70 bri +{b1}",
                   [f"--- fade 0 hold 70 bri +{b1}", f"--- fade 180 bri +{b2}", f"--- fade 0 hold 60 bri +{b3}",
                    "--- fade 400 bri 0"])
        variants.append((ab, 1))
    A.overlay("lightning", variants, (3, 12), when=STORM)


def birds(A, rows, n=12, seed=0, kinds=None, col=None):
    """Birds (random kinds) while it is light and dry."""
    kw = {"kinds": kinds} if kinds else {}
    random_crossings(A, "birds", bird_mix(rows, n, seed=seed, col=col, **kw), pause=(10000, 30000),
                     count="birds", when=OUTDOORS)
    A.counter("birds", 0, 1)


TINTS = {"night": ((5, 10, 40), .3, NIGHT),             # .6 before the brightness steps (night -1 now darkens) "evening": ((70, 30, 80), .35, EVENING),
         "morning": ((255, 220, 170), .07, MORNING),          # light: a stronger warm tint turned blue skies violet
         "overcast": ((130, 140, 160), .35, "!time=night|evening|morning+weather>=2")}


def tint(A, lit=()):
    """Time of day over a whole scene drawn in daylight (2026-11-18, for the older scenes): one
    translucent layer on top - nothing on a fair day, a grey veil on a wet / cloudy one, a
    hint of warmth in the morning, a violet dusk, a dark-blue night; `lit` pixels (windows, lamps) stay as they are. Variants of one frame: a switch
    crossfades at once."""
    lit = set(lit)

    def fr(nm):
        col, a, _c = TINTS[nm]
        return render_overlay(lambda x, y: None if (round(x), round(y)) in lit else (col, a), saturate=1.0, floor=0)
    A.layer("tint", z=90)
    A.variants(*[(nm, TINTS[nm][2]) for nm in TINTS])
    A.seg("tint", A.add([EMPTY], "--- hold 60000 fade 0", variants={nm: [fr(nm)] for nm in TINTS}))


def lit_windows(A, windows, col=(255, 200, 90)):
    """Windows that light up in the evening and at night (variants of an empty frame); put it
    after tint() or give it a higher z so the tint does not cover it."""
    fr = render_overlay(lambda x, y: (col, 1.0) if (round(x), round(y)) in windows else None)
    A.layer("windows", z=95)
    A.variants(("lit", "time=evening|night"))
    A.seg("windows", A.add([EMPTY], "--- hold 60000 fade 0", variants={"lit": [fr]}))
