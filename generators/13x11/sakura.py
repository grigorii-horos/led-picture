#!/usr/bin/env python3
"""Sakura in spring: pink blossom tree, hills, clouds, flowers; petals fall and pile up on
the grass, a gust at 33 s blows them away, then again (with wind; in calm they fade one by one). 400 frames x 100 ms (40 s loop).
Layers (2026-11-17): the base is two versions of the 40 s story (petals land in other
cells, in another order), picked at random; clouds (two layers, open sky only, they no
longer jump with the gust) and birds are layers."""
import sys
from pathlib import Path as _P
sys.path.insert(0, str(_P(__file__).resolve().parents[2] / "tools" / "lib"))
import math, random
from ledlib import W, H, mix, smooth, render, render_overlay, write, Anim, EMPTY, birds, cloud_cross, random_crossings
import scenery as sc  # noqa: E402  (2026-11-18: values - time of day, weather)

CX = 6                      # tree axis on an LED column


def _flat_right(f, x, x0=7.5, w=1.0):
    """terrain level from x0 on (owner: the right side looked like sloping down)"""
    k = smooth((x - x0) / w)
    return f(x) * (1 - k) + f(x0) * k


def _hill(x):
    return 8.5 + 0.8 * math.sin(x * .42 + 2.0) + 0.35 * math.sin(x * 1.05 + .4)


# the ground (2026-11-21, owner): level grass from row 8; a small hill on the left (columns 0-2
# from row 7) gives the land a slight slope; the trunk and a pixel either side on one level
TOP = [7, 7, 7, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8]     # the first grass row of each column


def hill(x):
    return TOP[max(0, min(W - 1, round(x)))] - .5


def far_hill(x):      # no far hill any more: the same line (its colour never shows)
    return hill(x)


def crown(x, y, sway):
    shift = sway * max(0.0, (4.5 - y) / 4.5)
    return ((x - CX - shift) / 4.4) ** 2 + ((y - 3.3) / 2.9) ** 2 <= 1, shift


def is_trunk(x, y):
    px, py = round(x), round(y)
    return (px == CX and 5 <= py <= round(hill(CX))) or (px, py) in {(5, 5), (7, 5), (8, 4)}


# petal = the crown's tone, darker (255,80,160 lost its blue under saturate=1.5 and
# looked orange on the grass)
PETAL = (205, 95, 150)
PETAL_GROUND = (235, 120, 175)   # a bit brighter on the grass; the colour shifts during the last part of the fall

# foreground flowers on whole pixels (static), on the grass
FLOWERS = {(2, 9): (255, 210, 40), (4, 9): (255, 60, 50), (9, 9): (90, 120, 255),
           (11, 9): (255, 140, 30), (0, 10): (255, 230, 190), (7, 10): (255, 210, 40), (12, 10): (255, 60, 120)}

# the seasons (2026-11-21, owner: pink only in spring; summer green, autumn orange-yellow leaves):
# crown (light, lighter, shade), what falls (in the air, on the grass), the grass, the far hill
SEASON = {
    "spring": dict(crown=((255, 185, 220), (255, 210, 232), (250, 150, 200)), rip=((255, 232, 244), (225, 120, 180)),
                   fall=(PETAL, PETAL_GROUND), grass=((110, 210, 70), (70, 160, 50)), far=((150, 210, 140), (120, 190, 110)),
                   flowers=True),
    "summer": dict(crown=((120, 205, 75), (150, 225, 100), (60, 150, 50)), rip=((190, 245, 150), (40, 120, 40)),
                   fall=None, grass=((90, 190, 55), (55, 145, 40)), far=((130, 195, 120), (105, 175, 95)), flowers=True),
    "autumn": dict(crown=((255, 195, 70), (255, 220, 105), (250, 165, 55)), rip=((255, 238, 160), (240, 150, 45)),
                   fall=((235, 130, 30), (250, 165, 45)), grass=((175, 185, 70), (135, 140, 50)),
                   far=((185, 185, 120), (160, 165, 100)), flowers=False),
    "winter": dict(crown=None, rip=None, fall=None, grass=((232, 238, 252), (200, 212, 240)),
                   far=((215, 222, 242), (195, 205, 232)), flowers=False)}
# winter: bare branches inside the crown's outline, snow lying on them
BARE = {(4, 4), (3, 3), (6, 4), (6, 3), (5, 2), (7, 3), (9, 3), (8, 2), (10, 3), (6, 2)}
SNOW_ON = {(3, 2), (5, 1), (8, 1), (10, 2), (6, 1), (4, 3)}


# --- petals that pile up on the grass, then a gust blows them all away (one 40 s loop)
T = 40.0                    # loop, seconds
FALL = 6.0                  # seconds a petal takes to fall
T_GUST, GUST = 33.0, 5.0    # gust starts at 33 s and lasts 5 s; calm until 40 s
def make_landing(seed):
    """Where and when the petals land: an even spread over the field, random order."""
    _r = random.Random(seed)
    # every grass pixel (not only the top edge: 9 cells there made petals stack 3 per cell
    # and the carpet stopped growing), minus flowers and trunk; each petal gets its own cell
    # the whole field: front and far hill, also under the tree; not the trunk or flowers
    ground_cells = [(gx, gy) for gx in range(13) for gy in range(5, 11)
                    if gy >= far_hill(gx) + .1 and (gx, gy) not in FLOWERS and not is_trunk(gx, gy)
                    # not next to the crown (incl. diagonals): a pink petal there merged with it
                    and not any(crown(gx + dx, gy + dy, 0)[0] for dx in (-1, 0, 1) for dy in (-1, 0, 1))
                    and 2 <= gx <= 10]          # under the crown, ~10 % off each side (owner): petals fall close to the tree
    NP = min(10, len(ground_cells))   # 10 petals sprinkled over the field (owner)
    # even spread: farthest-point picking, so no two petals touch (random order made a 2x2 clump)
    # seed 8 = the approved version (starts in the middle); others start elsewhere
    _pick = [ground_cells[len(ground_cells) // 2] if seed == 8 else _r.choice(ground_cells)]
    while len(_pick) < NP:
        free = [c for c in ground_cells if c not in _pick
                and min(math.hypot(c[0] - q[0], c[1] - q[1]) for q in _pick) >= 1.9]   # never touching, not even diagonally
        if not free:
            break
        _pick.append(max(free, key=lambda c: min(math.hypot(c[0] - q[0], c[1] - q[1]) for q in _pick)))
    NP = len(_pick)
    _r.shuffle(_pick)               # landing order stays random
    ground_cells = _pick
    # petals come off the middle of the crown too, not only from under it
    SOURCES = [(cx, cy) for cx in range(13) for cy in range(1, 6) if crown(cx, cy, 0)[0]]
    LANDING = []
    for k in range(NP):         # one petal per cell, spawned over ~1..27 s
        gx, gy = ground_cells[k]
        # some sideways drift, but not far: the source is 1-3 px to the side (owner)
        near = [q for q in SOURCES if 1 <= abs(q[0] - gx) <= 3] or \
            [min(SOURCES, key=lambda q: abs(q[0] - gx))]
        LANDING.append((1.0 + k * (26.0 / NP) + _r.uniform(-.3, .3), gx, gy,
                        _r.choice(near), _r.uniform(.5, 1.3), _r.random() * 6))


    return LANDING


LANDING = make_landing(8)


DARKEN = 0.8                # s: the crown pixel darkens before the petal comes off


def petal_pos(tsec, spawn, gx, gy, src, sw, ph):
    """the source crown pixel darkens, then the petal falls smoothly from it to the
    centre of its ground cell, rests there on the pixel, then the gust takes it"""
    sx0, sy0 = src
    if tsec < spawn - DARKEN:
        return None
    if tsec < spawn:
        return float(sx0), float(sy0), smooth((tsec - spawn + DARKEN) / DARKEN), 0.0
    if tsec < spawn + FALL:
        u = (tsec - spawn) / FALL
        e = smooth(u)
        x = sx0 + (gx - sx0) * e + .25 * sw * math.sin(u * 2 * math.pi * 1.5 + ph) * math.sin(math.pi * u)
        y = sy0 + (gy - sy0) * u
        return x, y, 1.0, smooth((u - .8) / .2)
    if tsec < T_GUST:
        return float(gx), float(gy), 1.0, 1.0
    g = (tsec - T_GUST) / GUST
    if g >= 1:
        return None
    x = gx + (g ** 1.6) * 16
    y = gy - math.sin(min(1, g * 1.5) * math.pi / 2) * 3 * (.5 + .5 * math.sin(ph))
    return x, y, smooth((1 - g) / .2), 1.0


# autumn leaves by the wind (owner 2026-11-23): calm - they fall straight down, lie and fade
# into the grass one by one (no gust); a light wind - torn off and carried away sideways at once (the
# leaves are the wind, no gust either); a strong wind - none fall
BLOW = 3.2                  # s: a leaf blown across the picture
LIE, FADE = 22.0, 3.0         # calm: s a leaf lies on the grass, s it fades (DARKEN+FALL+LIE+FADE < T)


def leaf_pos(tsec, wind, spawn, gx, gy, src, sw, ph, straight=True):
    sx0, sy0 = src
    if wind == "breeze":
        spawn = spawn * T / 28.0            # spread over the whole loop
        if tsec < spawn - DARKEN:
            return None
        if tsec < spawn:
            return float(sx0), float(sy0), smooth((tsec - spawn + DARKEN) / DARKEN), 0.0
        u = (tsec - spawn) / BLOW
        if u >= 1:
            return None
        x = sx0 + u ** 1.3 * 15
        y = sy0 + u * 2.5 * (.6 + .4 * math.sin(ph)) - .6 * math.sin(u * math.pi * 2 + ph)
        return x, y, 1.0, 0.0
    # calm: from the crown pixel above its cell straight down (autumn leaves) or from the source
    # 1-3 px aside with a sway (spring petals), lies LIE s, then fades into the grass on its own (owner 2026-11-26: one by one, not all together at 33 s); the schedule
    # wraps round the loop, so the picture starts with leaves already lying on the grass
    top = max((cy for cy in range(1, 7) if crown(gx, cy, 0)[0]), default=None)   # the crown's lowest pixel over the cell
    spawn = spawn * T / 28.0                            # spread over the whole loop
    dt = (tsec - spawn) % T
    if dt >= T - DARKEN:                                # darkening before the next fall
        dt -= T
    if dt < FALL:
        if straight:
            src, sw = ((gx, top) if top is not None else src), 0.0
        return petal_pos(spawn + dt, spawn, gx, gy, src, sw, ph)
    g = (dt - FALL - LIE) / FADE
    if g < 0:
        return float(gx), float(gy), 1.0, 1.0
    return (float(gx), float(gy), smooth(1 - g), 1.0) if g < 1 else None


def scene(p, landing=None, season="spring", wind=None):
    """wind: None - the story with the gust at 33 s (spring with wind, summer, winter); "calm" /
    "breeze" / "strong" - autumn's leaves by the weather, no gust; "calm" also spring in calm"""
    landing = (landing or LANDING) if SEASON[season]["fall"] and wind != "strong" else []
    S = SEASON[season]
    tsec = p * T
    a = 2 * math.pi * p
    gust = 0.0 if wind else math.sin(math.pi * min(1, max(0, (tsec - T_GUST) / GUST)))
    sway = 0.45 * math.sin(a * 5) + 1.9 * gust
    petals = [q for q in ((leaf_pos(tsec, wind, *l, straight=season != "spring") if wind else petal_pos(tsec, *l)) for l in landing) if q]
    g01 = 0.0 if wind else min(1, max(0, (tsec - T_GUST) / GUST))
    gust_shift = 6 * (g01 - math.sin(2 * math.pi * g01) / (2 * math.pi))   # clouds jump ahead during the gust
    # wind streaks: thin light lines racing left -> right during the gust
    streaks = []
    for k, (row, ph) in enumerate(((1.5, .0), (3.4, .35), (6.2, .7), (2.4, .55), (8.6, .2))):
        u = (g01 * 2.2 + ph) % 1
        if 0 < g01 < 1:
            streaks.append((row, -3 + u * 19, gust))
    for k in range(6 if S["fall"] and not wind else 0):   # a few extra petals torn off the crown by the gust
        g = (tsec - T_GUST - k * .35) / GUST
        if 0 <= g < 1:
            petals.append((3 + k * 1.3 + g ** 1.4 * 14, 3 + k % 3 - g * 1.5, smooth((1 - g) / .25), 0.0))

    def s(x, y):
        c = mix((70, 140, 255), (190, 225, 255), y / 8)            # spring sky
        for cx0, cy, w, h, sp, k in ():                     # clouds are layers now
            cx = (cx0 + p * 16 * sp + gust_shift * sp) % 16 - 1.5
            d = math.hypot((x - cx) / w, (y - cy) / h)
            c = mix(c, (235, 242, 255), smooth(1 - d) * k)
        if y > far_hill(x):
            c = mix(*S["far"], (y - far_hill(x)) / 2)
        if y > hill(x):
            c = mix(*S["grass"], (y - hill(x)) / 2.5)
            c = mix(c, (190, 255, 150), gust * max(0, math.sin(x * .9 - tsec * 9)) ** 2 * .45)   # grass bends in waves
        # the outline stays put (owner 2026-11-21: edge pixels came and went as it swayed, the
        # crown changed its shape); the wind only moves the colour pattern inside it
        inside, shift = crown(x, y, 0)[0], crown(x, y, sway)[1]
        if season == "winter":
            inside = False
            if (round(x), round(y)) in SNOW_ON:
                c = (240, 244, 255)
            elif (round(x), round(y)) in BARE:
                c = (70, 38, 28)
        if inside:
            # the blossom's pattern stays where it is; the wind only plays over it - a slight
            # ripple of brightness running across the crown (owner 2026-11-21: "just change the
            # colours / brightness a little to show the leaves moving")
            u = x * 1.1 + y * .9
            w = 0.5 + 0.5 * math.sin(u) * math.cos(y * .9 - x * .4)
            # lighter, whiter pinks (2026-11-21, owner: the crown read red - through saturate 1.5 the
            # green LED channel fell to 0, (240, 0, 89)); these keep some green: pink, not red
            c0, c1, c2 = S["crown"]
            c = mix(mix(c0, c1, w), c2, .35 + .3 * math.sin(u * .7 + 1))
            rip = math.sin(x * 1.3 + y * .7 - shift * 4.0)
            c = mix(c, S["rip"][0], .14 * rip) if rip > 0 else mix(c, S["rip"][1], -.12 * rip)
        for row, head, k in streaks:
            if abs(y - row) < .35 and head - 3.5 < x < head:
                tail = (x - (head - 3.5)) / 3.5                  # fades towards the tail
                c = mix(c, (255, 255, 255), tail * .45 * k)
        if is_trunk(x, y):
            c = (70, 38, 28)
        fl = FLOWERS.get((round(x), round(y))) if S["flowers"] else None
        if fl:
            c = fl
        if not is_trunk(x, y) and not fl:
            # petals by pixel centres: the colour is split between the nearest pixels
            # (bilinear), so at a pixel centre that pixel is fully pink; falling and lying
            # use the same colour -> no flash on landing (a soft spot averaged to ~50 %
            # looked pale in the air and withered on the grass)
            rx, ry = round(x), round(y)
            for px, py, k, b in petals:          # whole pixels (2026-11-21: shared between two pixels a
                # swaying petal made them blink in turn on the blue sky - "a strange flicker")
                wgt = k if (rx, ry) == (round(px), round(py)) else 0.0
                if wgt > 0:
                    c = mix(c, mix(*S["fall"], b), wgt)
        return c
    return s


F = 400                     # 40 s x 10 fps


def sky_px(px, py):
    return py < far_hill(px) - .3 and not crown(px, py, 0)[0] and not crown(px, py, 1.5)[0]


A = Anim("@ease linear\n@hold 0\n@fade 100\n")   # linear: smooth overshot on the crisp petals - flashes (2026-11-21)
def front_at(p, landing=None, season="spring", wind=None):
    """front plane of frame p (2026-11-18): the hills, the crown where it sways to now and
    the pixels the petals touch - clouds pass behind them all"""
    landing = (landing or LANDING) if SEASON[season]["fall"] and wind != "strong" else []
    tsec = p * T
    pts = [(q[0], q[1]) for q in ((leaf_pos(tsec, wind, *l, straight=season != "spring") if wind else petal_pos(tsec, *l)) for l in landing) if q]
    for k in range(6 if SEASON[season]["fall"] and not wind else 0):
        g = (tsec - T_GUST - k * .35) / GUST
        if 0 <= g < 1:
            pts.append((3 + k * 1.3 + g ** 1.4 * 14, 3 + k % 3 - g * 1.5))
    tree = (lambda px, py: (px, py) in BARE or (px, py) in SNOW_ON) if season == "winter" else (lambda px, py: crown(px, py, 0)[0])
    # not the pixels the petals touch (2026-11-21, owner: "a strange flicker on the blue pixels" -
    # next to a falling petal a sky pixel jumped into the front plane and back, between the cloud
    # behind it and the bare sky, every frame); a petal passing a cloud now goes behind it
    return lambda px, py: (py >= far_hill(px) - .3 or tree(px, py))


# two versions of the 40 s story (petals land elsewhere, in another order), picked at random
A.front_of = lambda px, py: not sky_px(px, py)   # 2026-11-18: front plane instead of masks
# the seasons are segments of the base picked by the values (a change switches at once);
# spring (or no value) has two versions of the petals' story
# spring in calm (owner 2026-11-26): no gust - the petals lie and fade one by one, like autumn's
# leaves in calm; any wind (weather >= 1) - the story with the gust
NEXT = ("bloom-a:1 bloom-b:1 bloom-calm-a:1 bloom-calm-b:1 summer:2 autumn-calm:2 autumn-breeze:2 "
        "autumn-strong:2 winter:2")
SPRING = "!season=summer|autumn|winter"
LB = make_landing(21)


def story(name, landing, season, wind, cond):
    """one segment of the base"""
    A.seg(name, A.add([render(scene(k / F, landing, season, wind), screen=True, ss=1) for k in range(F)],
                      front=[front_at(k / F, landing, season, wind) for k in range(F)]), NEXT, when=cond)


for name, land, wind, cond in (("bloom-a", None, None, "+weather>=1"), ("bloom-b", LB, None, "+weather>=1"),
                               ("bloom-calm-a", None, "calm", "+!weather>=1"), ("bloom-calm-b", LB, "calm", "+!weather>=1")):
    story(name, land, "spring", wind, SPRING + cond)
for sn in ("summer", "winter"):
    story(sn, None, sn, None, f"season={sn}")
# autumn: the leaves by the wind (calm / a light wind / a strong wind), no gust
for wind, cond in (("calm", "!weather>=1"), ("breeze", "weather>=1+!weather>=4"), ("strong", "weather>=4")):
    story(f"autumn-{wind}", None, "autumn", wind, f"season=autumn+{cond}")
random_crossings(A, "clouds-a", {
    "big": cloud_cross(1.3, 2.6, .8, 1, 40, col=(235, 242, 255)),
    "small": cloud_cross(2.6, 1.8, .55, 1, 26, col=(235, 242, 255))}, pause=(3000, 14000), count="clouds", when="!time=night")
random_crossings(A, "clouds-b", {
    "high": cloud_cross(0.4, 2.2, .7, 1, 45, col=(235, 242, 255))}, pause=(8000, 25000), count="clouds", when="!time=night")
sc.moon(A, 11, 0)   # at night by its phase, behind the crown (2026-11-21, from tree)
sc.overcast(A)   # rain clouds by the weather, in front of the moon, behind the trees
A.front()   # trees / houses / hills: in front of the clouds, behind birds and animals (layer order)


def leaves_ripple(n, amp):
    """The wind in the leaves by the weather level (2026-11-21, from tree; owner: the crown's
    shape stays): a wave of brightness running over the crown - lighter / darker veils on its
    pixels only; n frames per loop, amp = how strong."""
    out = []
    for k in range(n):
        ph = 2 * math.pi * k / n

        def smp(x, y, ph=ph):
            if not crown(round(x), round(y), 0)[0] or is_trunk(x, y):
                return None
            r = math.sin(round(x) * 1.3 + round(y) * .7 - ph)
            return ((255, 255, 255), amp * r) if r > 0 else ((0, 0, 0), -amp * .8 * r)
        out.append(render_overlay(smp, floor=0))
    return out


A.layer("leaves", when="!season=winter")
LEAVES_NEXT = "calm breeze gusty"
A.seg("calm", A.add([EMPTY], "--- hold 60000 fade 300"), LEAVES_NEXT, when="!weather>=1")
A.seg("breeze", A.add(leaves_ripple(40, .16), "--- hold 0 fade 100"), LEAVES_NEXT, when="weather>=1+!weather>=4")
A.seg("gusty", A.add(leaves_ripple(20, .28), "--- hold 0 fade 100"), LEAVES_NEXT, when="weather>=4")
from ledlib import bird_mix  # noqa: E402  (2026-11-18: random kinds, own wing beats)
random_crossings(A, "birds", bird_mix((0, 1, 2), 12, seed=3), pause=(10000, 30000), when=sc.OUTDOORS)
# counters (owner 2026-11-18): how many of these may be on screen at once
A.counter("clouds", 2, 2, when="weather>=2")
A.counter("clouds", 1, 2)
# the storm's dusk is a brightness step now (scenery.levels: weather >= 4 -> -1), not a veil
# values (2026-11-18): time of day over the scene, rain / storm / snow
sc.tint(A, lit=sc.MOON_PX(11, 0))   # the moon stays bright at night
sc.precip(A)
A.write("sakura", "sakura through the seasons: in spring a pink crown, petals fall and pile up; in calm they melt one by one,\n"
        "in wind a gust blows them away;\n"
        "in summer green; in autumn orange-yellow: in calm leaves fall down and pile up, in light wind\n"
        "they break off and fly sideways, in strong wind they do not fall; in winter bare branches in snow;\n"
        "hills, flowers in spring and summer; wind by weather level - ripples over the foliage; moon at night; thunderstorm - dusk\n"
        "and lightning; cloud and bird layers - random")
