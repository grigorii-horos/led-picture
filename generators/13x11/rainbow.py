#!/usr/bin/env python3
"""Rainbow after the rain (scene v2): a grey cloud bank with rain covers the sky; it drifts off to the right, blue sky
and the sun come out, now and then a rainbow fades in over a wet green meadow; later the clouds come back and it rains
again. The scene runs its own weather (it ignores the values, as before). The old drawing is kept pixel for pixel; the
weather is redone with the scene model:

- variable `clear` (an event: rain for a random time, 10 s of clearing, a dry spell, 10 s of clouding) drives
  everything: the bank's position is picked from 22 map states by `clear` (a pixel a state, eased like the old slide,
  crossfading between neighbours), the sun fades in and out with it, the rain stops column by column as the bank
  leaves;
- variable `bow` (an event with a chance, only while it is fully clear): the rainbow fades in, stays, fades out - not
  every dry spell has one;
- rain: particles per column, only under the bank, behind the meadow; birds only while it is dry;
- warmup: the scene starts somewhere in its weather.
Inventory and the check against the old scene: rainbow.inventory.md."""
import math
import sys
from pathlib import Path as _P
sys.path.insert(0, str(_P(__file__).resolve().parents[2] / "tools" / "lib"))
from ledlib import mix, smooth, render, birds                            # noqa: E402
from scene import Scene, Range, Rect, Plane                              # noqa: E402
import outdoors as od                                                    # noqa: E402

W, H = 13, 11
BAND = 22                        # cloud bank width, px
PERIOD = 45                      # the bank's texture repeats every 45 px
# rainbow bands, outer to inner: (inner radius, colour); centre below the bottom edge
ARC = (6, 12.5)
BANDS = [(9.7, (255, 30, 20)), (8.9, (255, 150, 0)), (8.1, (255, 230, 0)),
         (7.3, (40, 200, 40)), (6.5, (40, 90, 255))]
ARC_OUT = 10.5
FLOWERS = {(2, 9): (255, 210, 0), (5, 10): (255, 80, 160), (9, 9): (255, 255, 230),
           (11, 10): (255, 210, 0)}
# the bank's left edge, px: -5 covers the picture, 16 has left it (the old slide went on to 18, nothing more shows);
# one map state a pixel, picked by `clear` along the old eased slide
BANK = list(range(-5, 17))
CLEARING, CLOUDING = 10000, 10000          # ms (the old segments)
DRY = "clear>0.99"                          # fully clear: rainbow, birds


def ground(x):
    return 8.4 + 0.5 * math.sin(x * .5 + 1.2)


def meadow(x, y):
    return y > ground(x)


def cover(x, y, s):
    wob = 1.3 * math.sin(y * 1.1 + 0.7) + 0.6 * math.sin(y * 2.3 + 2.0)
    u = (x + wob - s) % PERIOD
    return smooth(min(1.0, u / 2.5, (BAND - u) / 2.5)) if u < BAND else 0.0


def picture(s, sun_k, bow):
    """the old frame without rain: s = the bank's left edge, sun / bow 0..1"""
    def s_(x, y):
        px, py = round(x), round(y)
        c = mix((35, 120, 255), (160, 215, 255), y / 8)                            # clear sky
        sun = math.exp(-((px - 1) ** 2 + (py - 1) ** 2) / (2 * 0.8 ** 2)) * sun_k
        c = mix(c, (255, 240, 170), sun)
        r = math.hypot(x - ARC[0], y - ARC[1])
        if bow and r < ARC_OUT + .3:
            if r > BANDS[-1][0] - .3:
                col = next(cl for r0, cl in BANDS if r >= r0 - .001) if r >= BANDS[-1][0] else BANDS[-1][1]
                edge = min(1.0, (r - BANDS[-1][0] + .3) / .6, (ARC_OUT + .3 - r) / .6)
                c = mix(c, col, bow * .8 * edge)
            else:
                c = mix(c, (200, 230, 255), bow * .25)                            # lighter inside
        cv = cover(x, y, s)
        cloud = mix((175, 180, 195), (95, 100, 125), y / 7)
        c = mix(c, cloud, cv)
        dim = 1 - .35 * cover(x, 0, s)                                             # shade under the clouds
        if y > ground(x):
            g = mix((70, 190, 50), (35, 140, 40), (y - ground(x)) / 2.5)          # wet meadow
            c = tuple(v * dim for v in g)
            if (px, py) in FLOWERS and py > ground(px) + .3:
                c = mix(c, FLOWERS[(px, py)], .8)
        return c
    return od.frame_px(render(s_, screen=True, ss=1))


def bow_weight(x, y):
    """how much of the band colour the old drawing mixed in at a pixel centre (the lighter inside .25)"""
    r = math.hypot(x - ARC[0], y - ARC[1])
    if r >= ARC_OUT + .3 or meadow(x, y):
        return 0.0
    if r > BANDS[-1][0] - .3:
        return .8 * min(1.0, (r - BANDS[-1][0] + .3) / .6, (ARC_OUT + .3 - r) / .6)
    return .25


def veil(d, t, weight):
    """an RGBA that, laid over the opaque d, gives t, with the old mix weight as its alpha (so it fades and crossfades
    like the thing it draws: a cloud, the sun, the rainbow) or more where the old saturated colour needs it (then its
    colour stays in range and the sum is exact)"""
    least = od.over(d, t)[3]
    a8 = max(round(255 * weight), least)
    if a8 < 3 and not least:
        return (0, 0, 0, 0)
    return (*(max(0, min(255, round(dv + (tv - dv) * 255 / a8))) for dv, tv in zip(d[:3], t[:3])), a8)


def unsmooth(v):
    """u with smooth(u) = v"""
    lo, hi = 0.0, 1.0
    for _ in range(40):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if smooth(mid) < v else (lo, mid)
    return lo


def scene():
    sc = Scene(W, H, seed=29)
    sc.var("clear", 0)
    sc.var("bow", 0)
    # rain 6-28 s (counted only while it rains), clearing 10 s, dry 30-80 s, clouding 10 s
    sc.event(Range(6000, 28000), "clear", 1, rise_ms=CLEARING, hold=Range(30000, 80000), fall_ms=CLOUDING, when="!clear")
    # a rainbow now and then while it is fully clear: tried every 5-12 s with chance .25, up 8-24 s
    sc.event(Range(5000, 12000), "bow", 1, rise_ms=0, hold=Range(8000, 24000), fall_ms=0, when=DRY + "+!bow", chance=.25)

    clear = picture(BANK[-1], 0, 0)                     # the sky and the meadow with nothing over them
    sunny = picture(BANK[-1], 1, 0)
    bowed = picture(BANK[-1], 1, 1)
    is_meadow = [meadow(i % W, i // W) for i in range(W * H)]
    sky_of = lambda f: [(0, 0, 0, 0) if m else p for p, m in zip(f, is_meadow)]
    meadow_of = lambda f: [p if m else (0, 0, 0, 0) for p, m in zip(f, is_meadow)]
    over = lambda d, t: [od.over(a, b) for a, b in zip(d, t)]

    # --- the sky, the sun (fades in over the second half of the clearing), the rainbow (exact over the sunny sky)
    sc.layer("sky", z=0).state(sky_of(clear))
    sun_w = [0.0 if is_meadow[i] else math.exp(-((i % W - 1) ** 2 + (i // W - 1) ** 2) / (2 * 0.8 ** 2))
             for i in range(W * H)]
    sc.layer("sun", z=1, when="clear>0.4", fade_ms=6000).state(
        [veil(a, b, w) for a, b, w in zip(clear, sunny, sun_w)])
    sc.layer("rainbow", z=2, when="bow+" + DRY, fade_ms=7000).state(
        [veil(a, b, bow_weight(i % W, i // W)) for i, (a, b) in enumerate(zip(sunny, bowed))])

    # --- the bank by `clear`: 22 positions, a map state each, three layers of 8 (each overlaps the next by one
    # position, so the handover from layer to layer shows the same picture); the meadow's shade the same way
    thr = [unsmooth((k - .5) / (len(BANK) - 1)) for k in range(1, len(BANK))]
    lit = ["clear>%.3f" % t for t in thr]
    assert len({round(t * 256) for t in thr}) == len(thr)
    frames = [picture(s, 0, 0) for s in BANK]
    # the cloud: its old mix weight as alpha (it crossfades cleanly); the shade: the least dark veil (exact)
    cloud = [sky_of([veil(a, b, cover(i % W, i // W, s)) for i, (a, b) in enumerate(zip(clear, f))])
             for s, f in zip(BANK, frames)]
    shade = [meadow_of(over(clear, f)) for f in frames]
    for part, z, states in (("bank", 3, cloud), ("shade", 6, shade)):
        for j in range(3):
            ks = list(range(7 * j, min(len(BANK), 7 * j + 8)))
            conds = ([lit[ks[0] - 1]] if j else []) + (["!" + lit[ks[-1]]] if ks[-1] + 1 < len(BANK) else [])
            L = sc.layer(f"{part}-{j}", z=z, when="+".join(conds) or None, fade_ms=300)
            for k in reversed(ks):
                L.state(states[k], when=lit[k - 1] if k != ks[0] else None, fade_ms=300)

    # --- rain under the bank: a source per column, raining while the bank covers it; behind the meadow
    rain = sc.layer("rain", z=4)
    drop = od.lc((200, 220, 255), .75, floor=0)
    for x in range(W):
        k = next(k for k in range(len(BANK)) if cover(x, 0, BANK[k]) < .5)
        sc.particles([drop, od.lc((200, 220, 255), .45, floor=0)], [Plane(rain, share=2), Plane(rain, speed=1.5)],
                     rate=.5, velocity=5, area=Rect(x, -2, 1, 1), max_alive=4, when="!" + lit[k - 1])
    sc.layer("meadow", z=5).state(meadow_of(clear))

    # --- birds, only while it is dry
    od.birds(sc, sc.layer("birds", z=7), n=4, pause=(8000, 20000), when=DRY,
             specs={"pair-lr": birds("pair", 1, 2, seed=0), "pair-rl": birds("pair", -1, 1, seed=2),
                    "swallow": birds("swallow", 1, 3, seed=1), "flock": birds("flock", -1, 1, seed=3)})
    sc.warmup(20000)
    return sc


if __name__ == "__main__":
    out = _P(__file__).resolve().parents[2] / ".build" / "scenes" / "13x11" / "rainbow.lps"
    out.parent.mkdir(parents=True, exist_ok=True)
    scene().write(out)
    print(out)
