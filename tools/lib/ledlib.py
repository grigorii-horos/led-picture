"""Helpers for drawing 13 x 11 pictures/animations for the LED picture.
Values are linear LED values 0-255. Rules (docs/drawing.md): every LED a
little lit (floor), smooth gradients, thin static details on whole pixels,
subpixel smoothing only for motion."""
import math

W, H = 13, 11     # the grid; another one: set_size() before importing anything that draws


def set_size(w, h):
    global W, H
    W, H = w, h


def size():
    return W, H




def srgb(r, g, b, gamma=2.2):
    """screen colour (what a colour picker shows) -> linear LED values. Writing screen
    values straight as LED values washes colours out: the weaker channels come out
    far too strong (owner 2026-11-17: "colours were always a bit pale")."""
    return tuple(255 * (v / 255) ** gamma for v in (r, g, b))


def mix(a, b, t):
    t = max(0.0, min(1.0, t))
    return tuple(a[i] + (b[i] - a[i]) * t for i in range(3))


def led(r, g, b, saturate=1.5):
    """screen colour that comes out on the LEDs as (r, g, b) after render(screen=True)
    (sRGB -> linear, then saturate). Use for colours whose soft tone matters (lavender):
    saturate would otherwise strip the weaker channels to pure violet."""
    m = max(r, g, b)
    pre = [m - (m - v) / saturate for v in (r, g, b)]
    return tuple(255 * (max(0.0, v) / 255) ** (1 / 2.2) for v in pre)


def sprite_px(sample, w, h, ss=4, ssx=None, floor=45, saturate=1.5, screen=True):
    """A sprite phase from sample(x, y) -> ((r, g, b), alpha) or None, x/y in sprite pixels
    (0 = the top-left pixel centre): same maths as render_overlay. -> {(x, y): "rrggbb[aa]"}"""
    out, sx_ = {}, ssx or ss
    for y in range(h):
        for x in range(w):
            acc, al = [0.0, 0.0, 0.0], 0.0
            for i in range(sx_):
                for j in range(ss):
                    v = sample(x + (i + .5) / sx_ - .5, y + (j + .5) / ss - .5)
                    if v is None or v[1] <= 0:
                        continue
                    col = srgb(*v[0]) if screen else v[0]
                    for q in range(3):
                        acc[q] += col[q] * v[1]
                    al += v[1]
            if al <= 0:
                continue
            c = [v / al for v in acc]
            m = max(c)
            if saturate != 1.0 and m > 0:
                c = [max(0.0, m - (m - v) * saturate) for v in c]
            if floor and m < floor:
                c = [v * floor / m for v in c] if m > 0 else [floor] * 3
            a8 = int(min(1.0, al / (sx_ * ss)) * 255 + .5)
            if a8 > 3:
                out[(x, y)] = "%02x%02x%02x" % tuple(int(min(255, max(0, v)) + .5) for v in c) + \
                    ("" if a8 == 255 else "%02x" % a8)
    return out








def smooth(t):
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)


def render(sample, ss=4, floor=45, saturate=1.5, screen=False, ssx=None):
    """sample(x, y) -> (r, g, b) at continuous coordinates; pixel centres are integers.
    saturate > 1 pushes the weaker channels down (the white canvas mixes neighbours
    and eats some saturation); 1.5 = owner's pick 2026-11-17.
    screen=True: sample() returns screen colours, converted to linear per sample.
    ssx: horizontal subsamples (default = ss). Raise it for objects moving sideways by
    small steps: with 4 the edge coverage jumps by 1/4 and the brightness steps."""
    rows = []
    for y in range(H):
        row = []
        for x in range(W):
            acc = [0.0, 0.0, 0.0]
            sx_ = ssx or ss
            for i in range(sx_):
                for j in range(ss):
                    v = sample(x + (i + .5) / sx_ - .5, y + (j + .5) / ss - .5)
                    if screen:
                        v = srgb(*v)
                    for q in range(3):
                        acc[q] += v[q]
            c = [v / sx_ / ss for v in acc]
            m = max(c)
            if saturate != 1.0 and m > 0:
                c = [max(0.0, m - (m - v) * saturate) for v in c]
            if floor and m < floor:
                c = [v * floor / m for v in c] if m > 0 else [floor] * 3
            row.append("%d:%02x%02x%02x" % (y * W + x, *(int(min(255, max(0, v)) + .5) for v in c)))
        rows.append(" ".join(row))
    return " ".join(rows)


def render_overlay(sample, ss=4, floor=45, saturate=1.5, screen=True, ssx=None):
    """Overlay frame: sample(x, y) -> ((r, g, b), alpha 0..1) or None (transparent).
    Colours are averaged weighted by alpha, alpha by coverage; returns the pixels part of a
    frame line, "N:RRGGBB[AA] ...", only the pixels that show (AA left out when opaque)."""
    rows = []
    for y in range(H):
        row = []
        for x in range(W):
            acc, al = [0.0, 0.0, 0.0], 0.0
            sx_ = ssx or ss
            for i in range(sx_):
                for j in range(ss):
                    v = sample(x + (i + .5) / sx_ - .5, y + (j + .5) / ss - .5)
                    if v is None:
                        continue
                    col, a = v
                    if a <= 0:
                        continue
                    if screen:
                        col = srgb(*col)
                    for q in range(3):
                        acc[q] += col[q] * a
                    al += a
            n = sx_ * ss
            if al <= 0:
                continue
            c = [v / al for v in acc]
            m = max(c)
            if saturate != 1.0 and m > 0:
                c = [max(0.0, m - (m - v) * saturate) for v in c]
            if floor and m < floor:
                c = [v * floor / m for v in c] if m > 0 else [floor] * 3
            a8 = int(min(1.0, al / n) * 255 + .5)
            if a8 <= 3:
                continue                                   # (nearly) invisible: leave it out
            row.append("%d:%02x%02x%02x" % (y * W + x, *(int(min(255, max(0, v)) + .5) for v in c))
                       + ("" if a8 == 255 else "%02x" % a8))
        if row:
            rows.append(" ".join(row))
    return " ".join(rows)

















def led_hex(col, alpha=1.0, saturate=1.5, floor=45, screen=True):
    """one screen colour -> the LED value render_overlay() would write for it ("rrggbb[aa]")"""
    c = list(srgb(*col)) if screen else list(col)
    m = max(c)
    if saturate != 1.0 and m > 0:
        c = [max(0.0, m - (m - v) * saturate) for v in c]
    if floor and m < floor:
        c = [v * floor / m for v in c] if m > 0 else [floor] * 3
    a8 = int(min(1.0, alpha) * 255 + .5)
    return "%02x%02x%02x" % tuple(int(min(255, max(0, v)) + .5) for v in c) + ("" if a8 == 255 else "%02x" % a8)




class ClipSpec:
    """A sprite moved along a path, rendered by the board (format: @sprite / @clip).
    phases: [{(x, y): "rrggbb[aa]"}] in sprite coords; path: [(ms, x, y)] of its top-left
    corner, straight between points; wobble: [(axis "x"|"y", amp px, period ms, phase 0..1)];
    phase_ms: time per sprite phase (looped); snap: whole pixels - coloured objects, animals,
    birds (owner 2026-11-21); without it spread over the neighbours by pixel centres - clouds,
    snow, mist, far mountains; flip: mirrored; fade: (in ms, out ms) - fades in after the
    start / out before the end (leaves lying down, bubbles, a flurry)."""

    def __init__(self, w, h, phases, path, wobble=(), phase_ms=0, snap=False, flip=False,
                 inout=False, fade=(0, 0), trail=False):
        self.w, self.h, self.phases, self.path = w, h, phases, path
        self.wobble, self.phase_ms, self.snap, self.flip = list(wobble), phase_ms, snap, flip
        self.inout, self.fade, self.trail = inout, fade, trail   # trail: a fading 1/3 trace (with snap)








# ------------------------------------------------------------ reusable sprites

def cloud_cross(y, w, h, direction=1, seconds=40, col=(255, 255, 255), frame_ms=100):
    """One soft white cloud crossing the whole screen at height y (half-width w,
    half-height h); solid core, soft edge (big / medium clouds read well, small ones as
    specks). Enters and leaves fully off-screen. Behind trees / houses: put its layer before
    Anim.front() (depth = layer order).
    Returns a ClipSpec: one sprite slid by the board, spread over neighbouring pixels
    (2026-11-18; was a frame per 100 ms). frame_ms is unused (kept for old calls)."""
    # sprite rows sit on screen rows (the cloud keeps its exact height y); the centre
    # column is a whole pixel, so the core is fully lit whenever it passes a pixel centre
    top = math.floor(y) - math.ceil(h) - 1
    cy, cx = y - top, math.ceil(w) + 1
    sw, sh = 2 * cx + 1, int(math.ceil(cy + h)) + 2
    ss, px = 4, {}
    for py_ in range(sh):
        for px_ in range(sw):
            al = 0.0
            for i in range(ss):
                for j in range(ss):
                    sx, sy = px_ + (i + .5) / ss - .5, py_ + (j + .5) / ss - .5
                    al += max(0.0, min(1.0, 1.8 * smooth(1 - math.hypot((sx - cx) / w, (sy - cy) / h))))
            al /= ss * ss
            if al * 255 > 3:
                px[(px_, py_)] = led_hex(col, al)
    x0, x1 = -sw, W
    if direction < 0:
        x0, x1 = x1, x0
    # trim empty rows (top / bottom)
    rows = sorted({q[1] for q in px})
    r0, r1 = rows[0], rows[-1]
    px = {(a, b - r0): v for (a, b), v in px.items()}
    top, sh = top + r0, r1 - r0 + 1
    spec = ClipSpec(sw, sh, [px], [(0, x0, top), (int(seconds * 1000), x1, top)])
    spec.cloud_args = (y, w, h, direction, seconds, col)   # random_crossings adds relatives of it
    return spec


BIRD_KINDS = {
    # kind: flight ms per pixel (range, picked per crossing), offsets of the birds (dx, dy),
    # wing span, half wing beat ms (each bird +-40 %), glide (flaps, glide ms) or None,
    # dark colours (screen), dip = swallow-like dives instead of a slow bob
    "single":   dict(step=(500, 700), offs=[(0, 0)], span=1, beat=350, glide=None),
    "pair":     dict(step=(500, 700), offs=[(0, 0), (-3, 1)], span=1, beat=350, glide=None),
    "flock":    dict(step=(450, 600), offs=[(0, 0), (-2, 1), (-4, 2), (-2, -1)], span=1, beat=300, glide=None),
    "swallow":  dict(step=(200, 300), offs=[(0, 0)], span=1, beat=180, glide=None, dip=True),
    "big":      dict(step=(800, 1000), offs=[(0, 0)], span=2, beat=450, glide=((2, 3), (1500, 3000))),
    "gull":     dict(step=(600, 800), offs=[(0, 0)], span=1, beat=380, glide=((2, 4), (1000, 2500)),
                     cols=[(215, 215, 225), (195, 200, 215), (230, 225, 220)]),
    "crow":     dict(step=(650, 800), offs=[(0, 0)], span=1, beat=420, glide=None,
                     cols=[(22, 18, 24), (32, 26, 30), (18, 20, 28)]),
    "sparrows": dict(step=(350, 450), offs=[(0, 0), (-2, 1), (-3, -1)], span=1, beat=150, glide=None,
                     cols=[(75, 52, 30), (62, 45, 35), (85, 60, 40)]),
    "geese":    dict(step=(650, 750), offs=[(0, 0), (-2, -1), (-2, 1), (-4, -2), (-4, 2)], span=1, beat=400,
                     glide=None, cols=[(72, 66, 60), (60, 56, 52), (80, 72, 64)]),
}


BIRD_COLOURS = [(40, 30, 60), (60, 42, 30), (30, 38, 62), (55, 50, 65), (45, 28, 40)]
_DIV120 = [d for d in range(1, 121) if 120 % d == 0]   # every cycle divides 120 phases


def _lcm(a, b):
    return a * b // math.gcd(a, b)


def birds(kind="pair", direction=1, row=2, col=None, frame_ms=100, seed=0, dark=False):
    """Crisp flapping birds of one kind across the screen, one pixel per step.
    Wing beats do not depend on the flight speed (owner 2026-11-18): every bird has its own
    beat (the kind's pace +-40 %), its own bob (or dives for swallows), its own shade; big
    birds and gulls glide between a few flaps. The flight speed is picked per crossing from
    the kind's range. seed picks all of that (same seed = same crossing).
    Returns a ClipSpec: wings and bobbing are the sprite's phases (100 ms each, every cycle
    divides 120, so at most 120 phases), the board moves it on whole pixels.
    frame_ms is unused (kept for old calls)."""
    import random as _random
    K = BIRD_KINDS[kind]
    rng = _random.Random(f"{kind}/{seed}/{direction}/{row}")
    offs, span, unit = K["offs"], K["span"], 100
    min_dx, max_dx = min(o[0] for o in offs), max(o[0] for o in offs)
    min_dy, max_dy = min(o[1] for o in offs), max(o[1] for o in offs)
    sw, sh = max_dx - min_dx + 2 * span + 1, max_dy - min_dy + 3      # + wing-up row, + bob row
    cols = K.get("cols", BIRD_COLOURS)
    plan, n = [], 1
    for i in range(len(offs)):
        q = max(1, min(6, round(K["beat"] * rng.uniform(.6, 1.4) / unit)))   # half beat, phases
        flap = 2 * q
        glide = 0
        if K["glide"]:
            fl, gl = K["glide"]
            nflaps = rng.randint(*fl)
            cyc = next(d for d in _DIV120 if d >= nflaps * flap + round(rng.uniform(*gl) / unit))
            glide = cyc - nflaps * flap                      # the rest of the cycle: wings level
        else:
            cyc = flap
        if K.get("dip"):
            bob_p = rng.choice([20, 30, 40])
            bob_on = round(bob_p * .3)
        else:
            bob_p = rng.choice([40, 60, 120])
            bob_on = bob_p // 2
        plan.append(dict(q=q, flap=flap, cyc=cyc, glide=glide, wing0=rng.randrange(cyc),
                         bob_p=bob_p, bob_on=bob_on, bob0=rng.randrange(bob_p),
                         # dark = silhouettes against a sunset: really dark (the usual floor of 45 lifted
                         # them into the sky's hue - red birds on a red sunset, owner 2026-11-19)
                         c=led_hex(col or rng.choice(cols), floor=12 if dark else 45)))
        n = _lcm(_lcm(n, cyc), bob_p)
    phases = []
    for k in range(n):
        px = {}
        for i, (ox, oy) in enumerate(offs):
            P = plan[i]
            w = (k + P["wing0"]) % P["cyc"]
            if w >= P["cyc"] - P["glide"]:
                up = False                                   # gliding: wings level
            else:
                up = (w % P["flap"]) < P["q"]
            bob = 1 if (k + P["bob0"]) % P["bob_p"] < P["bob_on"] else 0
            x, y_ = ox - min_dx + span, oy - min_dy + 1 + bob
            c = P["c"]
            px[(x, y_)] = c
            for s_ in range(1, span + 1):
                for xx in (x - s_, x + s_):
                    px[(xx, y_ - 1 if up and s_ == span else y_)] = c
        phases.append(px)
    ms = rng.randint(*K["step"])
    top = row + min_dy - 1
    dur = (W + sw) * ms
    x0, x1 = (-sw, W) if direction > 0 else (W, -sw)
    return ClipSpec(sw, sh, phases, [(0, x0, top), (dur, x1, top)], phase_ms=unit,
                    snap=True, flip=direction < 0)




def plane(direction=1, row=0, seed=0):
    """A plane high up (2026-11-19, more random events): a small dark silhouette crossing,
    a red / white light blinking on it. A ClipSpec, whole pixels."""
    import random as _random
    rng = _random.Random(f"plane/{seed}/{direction}/{row}")
    body = led_hex((55, 60, 75))   # a dark silhouette like the birds (2026-11-21, owner: silver read as a cloud)
    phases = [{(0, 1): body, (1, 1): body, (2, 1): body, (1, 0): body, (2, 0): led_hex((255, 40, 40))},
              {(0, 1): body, (1, 1): body, (2, 1): body, (1, 0): body, (2, 0): led_hex((255, 255, 255))},
              {(0, 1): body, (1, 1): body, (2, 1): body, (1, 0): body}]
    ms = rng.randint(300, 450)     # 4-6 s across (2026-11-21, owner: at 2-3 s it read as "a very fast cloud")
    x0, x1 = (-3, W) if direction > 0 else (W, -3)
    return ClipSpec(3, 2, phases, [(0, x0, row - 1), ((W + 3) * ms, x1, row - 1)], phase_ms=300, snap=True,
                    flip=direction < 0, trail=True)   # a fading trace behind it (owner 2026-11-22)


def bird_mix(rows, n=12, kinds=("single", "pair", "flock", "swallow", "big", "crow", "sparrows", "geese", "gull", "plane"),
             seed=0, col=None, dark=False):
    """n different bird crossings for random_crossings: kind, direction, height (from rows)
    and every bird's parameters picked at random (seeded). {name: ClipSpec}"""
    import random as _random
    rng = _random.Random(f"mix/{seed}")
    out = {}
    for i in range(n):
        kind = kinds[i % len(kinds)] if i < len(kinds) else rng.choice(kinds)
        d = rng.choice((1, -1))
        if kind == "plane":                                  # high up, the top rows only
            out[f"plane-{'lr' if d > 0 else 'rl'}-{i}"] = plane(d, min(rows), seed * 100 + i)
            continue
        row = max(rng.choice(rows), -min(o[1] for o in BIRD_KINDS[kind]["offs"]))   # whole flock on screen
        out[f"{kind}-{'lr' if d > 0 else 'rl'}-{i}"] = birds(kind, d, row, col,
                                                              seed=seed * 100 + i, dark=dark)
    return out


