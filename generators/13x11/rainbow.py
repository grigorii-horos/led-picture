#!/usr/bin/env python3
"""Rainbow after the rain (2026-11-17: segments instead of one 60 s loop - rain and
clear weather last a random time, the rainbow does not come every time, birds fly only
while it is dry): a grey cloud bank with rain covers the sky; it drifts off to the
right, blue sky and the sun come out, the rainbow fades in over a wet green meadow, last
drops; later the clouds come back from the left and it rains again.
600 frames x 100 ms (60 s loop), seamless."""
import sys
from pathlib import Path as _P
sys.path.insert(0, str(_P(__file__).resolve().parents[2] / "tools" / "lib"))
import math
from ledlib import W, H, mix, smooth, render, write, Anim, birds

F = 600
T = F / 10                       # seconds per loop
BAND = 22                        # cloud bank width, px
PERIOD = 45                      # bank repeats every 45 px: covered at s=-5, clear at s=18
# rainbow bands, outer to inner: (inner radius, colour); centre below the bottom edge
ARC = (6, 12.5)
BANDS = [(9.7, (255, 30, 20)), (8.9, (255, 150, 0)), (8.1, (255, 230, 0)),
         (7.3, (40, 200, 40)), (6.5, (40, 90, 255))]
ARC_OUT = 10.5
FLOWERS = {(2, 9): (255, 210, 0), (5, 10): (255, 80, 160), (9, 9): (255, 255, 230),
           (11, 10): (255, 210, 0)}
# speeds 1 and 1.5 (x 5 px/s): every drop is back in place after 5.6 s -> the rain loops
DROPS = [(x, (x * 7 % 13) / 13 * 14 + (x % 3) * .37, 1.5 if x * 5 % 3 == 2 else 1.0) for x in range(W)] + \
        [(x, (x * 11 % 13) / 13 * 14 + 6.5, 1.5) for x in (1, 4, 7, 10, 12)]
RAIN_LOOP = 5.6


def ramp(t, a, b):
    return smooth(min(1.0, max(0.0, (t - a) / (b - a))))


def bank(t):
    """Left edge of the cloud bank, px: rests over the picture, leaves to the right at
    10-20 s, rests off-screen, comes in from the left at 48-58 s (+45 px per loop)."""
    return -5 + 23 * ramp(t, 10, 20) + 22 * ramp(t, 48, 58)


def ground(x):
    return 8.4 + 0.5 * math.sin(x * .5 + 1.2)


def scene(t, s, rain, bow, sun_k):
    """One frame from the weather state: t drives the drops, s = left edge of the cloud
    bank (-5 covered, 18 clear, 40 = -5 again), rain / bow / sun 0..1."""

    def cover(x, y):
        wob = 1.3 * math.sin(y * 1.1 + 0.7) + 0.6 * math.sin(y * 2.3 + 2.0)
        u = (x + wob - s) % PERIOD
        return smooth(min(1.0, u / 2.5, (BAND - u) / 2.5)) if u < BAND else 0.0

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
        cv = cover(x, y)
        cloud = mix((175, 180, 195), (95, 100, 125), y / 7)
        c = mix(c, cloud, cv)
        dim = 1 - .35 * cover(x, 0)                                                # shade under the clouds
        if y > ground(x):
            g = mix((70, 190, 50), (35, 140, 40), (y - ground(x)) / 2.5)          # wet meadow
            c = tuple(v * dim for v in g)
            if (px, py) in FLOWERS and py > ground(px) + .3:
                c = mix(c, FLOWERS[(px, py)], .8)
        elif rain > 0:
            for dx, ph, sp in DROPS:
                if dx != px or cover(dx, 0) < .5:
                    continue
                dy = (ph + t * 5 * sp) % 14 - 2                                    # 0.5 px per frame
                for j, a in ((0, 1.0), (1, .45)):                                  # head + short tail
                    wgt = max(0.0, 1 - abs(py - (dy - j))) * a * rain
                    if wgt > 0:
                        c = mix(c, (200, 220, 255), wgt * .75)
        return c
    return s_


def frames(n, state):
    """n frames (100 ms); state(u, k) -> (t, s, rain, bow, sun) with u = 0..1 along them."""
    return [render(scene(*state(k / max(1, n - 1), k)), screen=True, ss=1) for k in range(n)]


A = Anim()
# the weather as a graph: rain (random length) -> clearing -> clear (random) -> rainbow
# (not every time, random length) -> clear -> clouds come back -> rain ...
A.seg("rain", A.add(frames(56, lambda u, k: (k / 10, -5, 1, 0, 0))), "rain:2 clearing:1")
A.seg("clearing", A.add(frames(100, lambda u, k: (k / 10, -5 + 23 * smooth(u), 1 - smooth(min(1, u / .9)),
                                                  0, smooth(max(0, (u - .4) / .6))))), "clear")
A.seg("clear", A.add(frames(1, lambda u, k: (0, 18, 0, 0, 1)), "--- hold 5000±3000 fade 100"),
      "clear:1 rainbow-in:3 clouding:1")
A.seg("rainbow-in", A.add(frames(80, lambda u, k: (0, 18, 0, smooth(u), 1))), "rainbow")
A.seg("rainbow", A.add(frames(1, lambda u, k: (0, 18, 0, 1, 1)), "--- hold 9000±5000 fade 100"),
      "rainbow:1 rainbow-out:1")
A.seg("rainbow-out", A.add(frames(60, lambda u, k: (0, 18, 0, 1 - smooth(u), 1))), "clear")
A.seg("clouding", A.add(frames(100, lambda u, k: ((k - 99) / 10 + 2 * RAIN_LOOP, 18 + 22 * smooth(u),
                                                  smooth(max(0, (u - .6) / .4)), 0, 1 - smooth(u)))), "rain")
# birds only while it is dry (overlay with "only")
bl = [A.add(birds("pair", 1, 2, seed=0), "--- fade 0"), A.add(birds("pair", -1, 1, seed=2), "--- fade 0"),
      A.add(birds("swallow", 1, 3, seed=1), "--- fade 0"), A.add(birds("flock", -1, 1, seed=3), "--- fade 0")]
A.overlay("birds", [(ab, 1) for ab in bl], (8, 20), only="clear,rainbow-in,rainbow,rainbow-out")
A.write("rainbow", "rainbow after rain: grey clouds with rain, it clears up, the sun comes out, a rainbow over a wet\n"
        "meadow with flowers; weather is a graph: rain and clear last a random time, the rainbow does not appear\n"
        "every time, birds - only when dry")
