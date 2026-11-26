"""Helpers for drawing 13 x 11 pictures/animations for the LED picture.
Values are linear LED values 0-255. Rules (docs/drawing.md): every LED a
little lit (floor), smooth gradients, thin static details on whole pixels,
subpixel smoothing only for motion."""
import math
import os
from pathlib import Path

W, H = 13, 11     # the grid; another one: set_size() before importing anything that draws


def set_size(w, h):
    global W, H
    W, H = w, h


def size():
    return W, H


def out_dir():
    """where generators write: $LED_OUT_DIR, else <repo>/animations/<W>x<H>"""
    if os.environ.get("LED_OUT_DIR"):
        return Path(os.environ["LED_OUT_DIR"])
    return Path(__file__).resolve().parents[2] / "animations" / f"{W}x{H}"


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


def mix_lin(a, b, t):
    """mix two screen colours in linear light (what the LEDs add up), return a screen
    colour. A plain screen-space mix of 50 % gives each pixel only ~22 % of the light,
    so an object between two pixels dims and looks blurry."""
    la, lb = srgb(*a), srgb(*b)
    m = mix(la, lb, t)
    return tuple(255 * (max(0.0, v) / 255) ** (1 / 2.2) for v in m)


def sharp_tent(d, sharpness=1.8):
    """weight of a pixel for an object at distance d (in pixels) from its centre.
    Like the linear tent (weights of the two neighbours still sum to 1), but steeper:
    most of the way the object sits fully in one pixel and only near the midpoint it
    flows over to the next. sharpness 1 = plain linear tent."""
    w = max(0.0, 1 - abs(d))
    w = max(0.0, min(1.0, (w - .5) * sharpness + .5))
    return w * w * (3 - 2 * w)


def stamp(c, col, px, py, fx, fy, sharpness=1.8, k=1.0):
    """draw a 1-pixel object of colour col at fractional (fx, fy) onto pixel (px, py)
    of background c: sharp kernel, linear-light mixing"""
    w = sharp_tent(px - fx, sharpness) * sharp_tent(py - fy, sharpness) * k
    return mix_lin(c, col, w) if w > 0 else c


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


def _pixmap(f):
    """'N:hex N:hex ...' -> {N: hex}"""
    out = {}
    for tok in f.split():
        n, v = tok.split(":")
        out[int(n)] = v
    return out


def _runs(items):
    """[(N, value)] -> tokens, one per value: its places as runs and numbers,
    e.g. '0-12,20,24:1f70f1' (owner 2026-11-18)."""
    by = {}
    for n, v in sorted(items):
        by.setdefault(v, []).append(n)
    toks = []
    for v, ns in by.items():
        parts, i = [], 0
        while i < len(ns):
            j = i
            while j + 1 < len(ns) and ns[j + 1] == ns[j] + 1:
                j += 1
            parts.append(str(ns[i]) if j == i else f"{ns[i]}-{ns[j]}")
            i = j + 1
        toks.append(",".join(parts) + ":" + v)
    return " ".join(toks)


def write(name, header, frames, directives="", props=None, keyframes=None):
    """frames: pixel strings ("N:RRGGBB ..."); props: optional per-frame "hold .. fade .."
    (a leading "---" is accepted and dropped). One line per frame, always whole:
    "props : pixels", pixels grouped by colour ("0-12,20:colour"). keyframes: unused now."""
    keys = set(keyframes or ()) | {0}
    lines, prev = [], None
    for i, f in enumerate(frames):
        pr = (props[i] if props and props[i] else "").strip()
        if pr.startswith("---"):
            pr = pr[3:].strip()
        cur = _pixmap(f)
        full = _runs(sorted(cur.items()))
        body, mark = full, ":"
        # every frame is written whole (owner 2026-11-18: readable files matter more than
        # size here - the board's blob is delta + zlib anyway); "+:" stays readable by led.py
        # for hand-written files
        lines.append(f"{pr} {mark} {body}".strip() if pr else f"{mark} {body}".rstrip())
        prev = cur
    text = "".join(f"# {l}\n" for l in header.splitlines()) + f"@size {W}x{H}\n" + directives + \
        "\n".join(lines) + "\n"
    (out_dir() / f"{name}.led").write_text(text)
    print(f"{name}: {len(frames)} frames")


# ------------------------------------------------------------ layers / segments helpers

EMPTY = ""                                                     # fully transparent frame (no pixels)


def sprite(pixels, ss=4):
    """Overlay frame from {(x, y): colour} on whole pixels (crisp)."""
    return render_overlay(lambda x, y: (pixels[(round(x), round(y))], 1.0)
                          if (round(x), round(y)) in pixels else None, ss=ss)


def dot(x, y, col):
    """Overlay frame: one small object at a fractional position, bilinear by pixel centres."""
    def s(sx, sy):
        px, py = round(sx), round(sy)
        w = max(0.0, 1 - abs(px - x)) * max(0.0, 1 - abs(py - y))
        return (col, w) if w > 0 else None
    return render_overlay(s)


def bird_pair(direction, row, col=(40, 30, 60), frames=100):
    """A pair of crisp flapping "v" birds across the screen, 1 px per 0.6 s at 100 ms frames;
    direction 1 = left -> right, -1 = right -> left."""
    out = []
    for k in range(frames):
        step = k // 3
        px_ = {}
        for off, ddy in ((0, 0), (-3, 1)):
            x = -2 + step // 2 + off
            if direction < 0:
                x = W - 1 - x
            y = row + ddy + (step // 6) % 2
            wy = y - 1 if step % 2 == 0 else y
            for p in ((x, y), (x - 1, wy), (x + 1, wy)):
                px_[p] = col
        out.append(sprite(px_))
    return out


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


class Clip(str):
    """name of a registered clip (Anim.clip)"""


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




def _zw(z, when):
    return (f" z {z}" if z is not None else "") + (f" when {when}" if when else "")


class Anim:
    """Collects frames and the @segment / @layer / @overlay lines of a layered animation:
        a = Anim(); s = a.add(frames); a.seg("sky", s); a.layer("birds"); ...; a.write(...)"""

    def __init__(self, head="@ease linear\n@hold 0\n@fade 100\n"):
        self.frames, self.props, self.lines, self.head = [], [], [], head
        self.defs, self._sprites, self._clips = [], {}, {}
        # @begin per layer (2026-11-19, owner: every animation says where it starts): key = the
        # index of the @layer line (-1 = the base); default anywhere, crossings 10-60 %
        self._begin, self._cur_layer = {-1: "@begin 0-100%"}, -1
        self._nclips, self._clip_order = 0, []
        # variants (LD12): the current layer's variant names, their parallel frames / clips
        self._vnames, self._vwhen, self._vframes, self._vclips, self._vf0, self._vc0 = [], {}, {}, {}, None, None
        # front plane of the base (owner 2026-11-18: depth by layer order, no masks):
        # front_of(px, py) -> True for what stands in front (trees, houses, hills); base frames
        # added while it is set are split: the base keeps the rest, the front plane - a layer
        # placed with front() - shows these pixels, always in step with the base
        self.front_of, self.front_frames, self.front_props, self._in_layers = None, [], [], False

    def _sprite(self, w, h, phases):
        """register a sprite (deduplicated by content), return its name"""
        body = " | ".join(_runs([(y * w + x, v) for (x, y), v in ph.items()]) for ph in phases)
        key = (w, h, body)
        if key not in self._sprites:
            self._sprites[key] = f"s{len(self._sprites) + 1}"
            self.defs.append(f"@sprite {self._sprites[key]} {w}x{h} : {body}")
        return self._sprites[key]

    def clip(self, spec, fresh=False):
        """register a ClipSpec (sprite moved along a path, rendered by the board); returns
        a Clip that seg() / overlay() take in place of a frame range. fresh: always a new
        index (variant layers need their clips in one unbroken block)"""
        sp = self._sprite(spec.w, spec.h, spec.phases)
        def num(v):
            return ("%.2f" % v).rstrip("0").rstrip(".")
        line = " ".join([sp, "path"] + [f"{int(t)}:{num(x)},{num(y)}" for t, x, y in spec.path]
                        + (["ease", "inout"] if spec.inout else [])
                        + sum((["wobble", ax, num(a), str(int(per))] + ([num(ph)] if ph else [])
                               for ax, a, per, ph in spec.wobble), [])
                        + ([f"phases {int(spec.phase_ms)}"] if spec.phase_ms and len(spec.phases) > 1 else [])
                        + (["snap"] if spec.snap else []) + (["flip"] if spec.flip else [])
                        + (["trail"] if getattr(spec, "trail", False) else [])
                        + ([f"fade {int(spec.fade[0])} {int(spec.fade[1])}"] if any(spec.fade) else []))
        if fresh or line not in self._clips:
            c = Clip(f"c{self._nclips + 1}")
            self._nclips += 1
            self._clip_order.append(c)
            self.defs.append(f"@clip {c} {line}")
            if not fresh:
                self._clips[line] = c
            return c
        return self._clips[line]

    def _defaults(self):
        import re as _re
        h = _re.search(r"@hold (\d+)", self.head)
        f = _re.search(r"@fade (\d+)", self.head)
        return int(h.group(1)) if h else 0, int(f.group(1)) if f else 400

    @staticmethod
    def _parse(pr, dh, df):
        """props string -> (hold, fade, rest tokens, has jitter)"""
        toks = (pr or "").replace("---", " ").split()
        hold, fade, rest, jit = dh, df, [], False
        i = 0
        while i < len(toks):
            t = toks[i]
            if t in ("hold", "fade") and i + 1 < len(toks):
                v = toks[i + 1]
                jit |= "±" in v or "+-" in v
                if t == "hold":
                    hold = int(v.split("±")[0].split("+-")[0])
                else:
                    fade = int(v)
                i += 2
                continue
            rest.append(t)
            if t == "bri" and i + 1 < len(toks):
                rest.append(toks[i + 1])
                i += 1
            i += 1
        return hold, fade, rest, jit

    def variants(self, *pairs):
        """this layer (or the base, before any layer) has variants: pairs (name, when); every
        add() in it then passes variants={name: frames or ClipSpec} for each of them - the
        same count and timing. The layer's own frames show when no variant's condition holds."""
        self._vnames = [n for n, _w in pairs]
        self._vwhen = dict(pairs)
        self._vframes = {n: [] for n in self._vnames}
        self._vclips = {n: [] for n in self._vnames}
        self._vf0 = self._vc0 = None

    def _flush_variants(self):
        """append the variant blocks after the layer's frames / clips, write the @variant lines"""
        if not self._vnames:
            return
        for n in self._vnames:
            foff = coff = 0
            if self._vframes[n]:
                start = len(self.frames)
                self.frames.extend(f for f, _p in self._vframes[n])
                self.props.extend(p_ for _f, p_ in self._vframes[n])
                foff = start - self._vf0
            if self._vclips[n]:
                first = self.clip(self._vclips[n][0], fresh=True)
                for c in self._vclips[n][1:]:
                    self.clip(c, fresh=True)
                coff = self._clip_order.index(first) - self._vc0
            w = self._vwhen[n]
            self.lines.append(f"@variant {n}" + (f" frames +{foff}" if foff else "") + (f" clips +{coff}" if coff else "")
                              + (f" when {w}" if w else ""))
        self._vnames = []

    def add(self, frames, first_props=None, props=None, front=None, variants=None):
        """Append frames; first_props = '--- ...' for the first one. Returns (a, b), 1-based.
        Runs of identical frames (e.g. empty ones while a bird is still off-screen) become
        one frame with the summed hold, the timing stays exact (owner 2026-11-18).
        A ClipSpec in place of frames is registered as a clip and its Clip returned
        (props are ignored: a clip runs its own path).
        front: per frame front_of(px, py) for the base (a moving front, e.g. windmill sails)."""
        if self._vnames:
            assert variants and set(variants) == set(self._vnames), "variant layer: give every variant"
        if isinstance(frames, ClipSpec):
            if not self._vnames:
                return self.clip(frames)
            c = self.clip(frames, fresh=True)
            if self._vc0 is None:
                self._vc0 = self._clip_order.index(c)
            for n in self._vnames:
                self._vclips[n].append(variants[n])
            return c
        pr = list(props) if props else [None] * len(frames)
        if first_props:
            pr[0] = first_props
        dh, df = self._defaults()
        split = self.front_of is not None and not self._in_layers
        if self._vnames:                    # variant frames travel with the layer's own (merge together)
            assert not split, "variants of the base and a front plane together: not supported"
            for n in self._vnames:
                assert len(variants[n]) == len(frames), f"variant {n}: {len(variants[n])} frames, the layer {len(frames)}"
            frames = [tuple([f] + [variants[n][i] for n in self._vnames]) for i, f in enumerate(frames)]
        if split:
            assert len(self.frames) == len(self.front_frames), "front plane: base frames must come first"
            fronts = front if front is not None else [self.front_of] * len(frames)
            pairs = []
            for f, fo in zip(frames, fronts):
                pm = _pixmap(f)
                pairs.append((" ".join(f"{n}:{v}" for n, v in pm.items() if not fo(n % W, n // W)),
                              " ".join(f"{n}:{v}" for n, v in pm.items() if fo(n % W, n // W))))
            frames = pairs
        out_f, out_p = [], []
        for f, p_ in zip(frames, pr):
            if out_f and f == out_f[-1]:
                h0, f0, r0, j0 = self._parse(out_p[-1], dh, df)
                h1, f1, r1, j1 = self._parse(p_, dh, df)
                if not (j0 or j1) and r0 == r1:
                    out_p[-1] = " ".join([f"hold {h0 + f1 + h1}", f"fade {f0}"] + r0)
                    continue
            out_f.append(f)
            out_p.append(p_)
        a = len(self.frames) + 1
        if self._vnames:
            if self._vf0 is None:
                self._vf0 = len(self.frames)
            for k, n in enumerate(self._vnames):
                self._vframes[n].extend((f[k + 1], p_) for f, p_ in zip(out_f, out_p))
            out_f = [f[0] for f in out_f]
        if split:
            self.frames.extend(b for b, _f in out_f)
            self.front_frames.extend(f_ for _b, f_ in out_f)
            self.front_props.extend(out_p)
        else:
            self.frames.extend(out_f)
        self.props.extend(out_p)
        return a, len(self.frames)

    def front(self, name="front", z=None, when=None):
        """the front plane of the base as a layer here (layer order = depth): clouds before it,
        birds and animals after it"""
        self._flush_variants()
        self._in_layers = True
        self.lines.append(f"@layer {name} sync @FRONT@" + _zw(z, when))
        self._cur_layer = -2                          # follows the base: no @begin of its own

    def counter(self, name, lo=0, hi=255, when=None):
        """@counter: how many objects marked `name` (seg/overlay count=) may be on screen at once;
        several lines per name with `when` - the first that holds wins (put the plain one last)"""
        self.defs.append(f"@counter {name}" + (f" min {lo}" if lo else "") + (f" max {hi}" if hi < 255 else "")
                         + (f" when {when}" if when else ""))

    def seg(self, name, ab, nxt=None, count=None, when=None):
        """nxt: None = repeat itself; "" = stop; or "a:3 b:1". count: "birds,all" - counters
        this segment adds to while it plays."""
        n = "" if nxt is None else (" next -" if nxt == "" else f" next {nxt}")
        if isinstance(ab, ClipSpec):
            ab = self.clip(ab)
        rng = f"clip {ab}" if isinstance(ab, Clip) else f"{ab[0]}-{ab[1]}"
        self.lines.append(f"@segment {name} {rng}" + (f" count {count}" if count else "")
                          + (f" when {when}" if when else "") + n)

    def begin(self, lo, hi=None, frames=False):
        """@begin of the current layer (or the base before any layer): start somewhere in lo..hi %
        of its start segment, or with frames=True in its frames lo..hi (1 = the first)"""
        hi = lo if hi is None else hi
        line = f"@begin {lo}" + (f"-{hi}" if hi != lo else "") + ("" if frames else "%")
        self._begin[self._cur_layer] = line

    def layer(self, name, z=None, when=None):
        """z: drawing order (low first, default = file order); when: flags condition
        ("rain,snow+!night": "," or, "+" and, "!" not) - the layer shows only while it holds"""
        self._flush_variants()
        self._in_layers = True
        self.lines.append(f"@layer {name}" + _zw(z, when))
        self._cur_layer = len(self.lines) - 1        # @begin goes right after this line

    def level(self, n, when=None):
        """@level: shift the whole scene's brightness by n scale steps while `when` holds
        (LD15, owner 2026-11-21: day +1, night -1, heavy rain -1; the shifts add up)"""
        self._flush_variants()
        self.lines.append(f"@level {n:+d}" + (f" when {when}" if when else ""))

    def speed(self, pct, when=None):
        """clip speed of the current layer under a flags condition (up to 2 per layer)"""
        self.lines.append(f"@speed {pct}" + (f" when {when}" if when else ""))

    def overlay(self, name, variants, every, group=None, only=None, count=None, when=None):
        def one(ab):
            if isinstance(ab, ClipSpec):
                ab = self.clip(ab)
            return str(ab) if isinstance(ab, Clip) else f"{ab[0]}-{ab[1]}"
        v = ",".join(one(ab) + (f":{w}" if w != 1 else "") for ab, w in variants)
        self.lines.append(f"@overlay {name} {v} every {every[0]}-{every[1]}"
                          + (f" group {group}" if group else "") + (f" only {only}" if only else "")
                          + (f" count {count}" if count else "") + (f" when {when}" if when else ""))

    def write(self, name, header):
        import re as _re
        keys = set()                                    # segment / variant starts: written whole
        for l in self.lines:
            for a_ in _re.findall(r"(?:^@segment \S+ |[ ,])(\d+)-\d+", l):
                keys.add(int(a_) - 1)
        self._flush_variants()
        defs = "".join(l + "\n" for l in self.defs)
        frames, props, lines = list(self.frames), list(self.props), list(self.lines)
        # @begin lines: the base's first, every layer's right after its @layer line
        out = [self._begin[-1]]
        for i, l in enumerate(lines):
            out.append(l)
            if l.startswith("@layer ") and " sync " not in l:
                out.append(self._begin.get(i, "@begin 0-100%"))
        lines = out
        if self.front_frames:                            # the front plane after everything else
            assert any("@FRONT@" in l for l in lines), "front_of set but front() never called"
            first = len(frames) + 1
            frames += self.front_frames
            props += self.front_props
            lines = [l.replace("@FRONT@", str(first)) for l in lines]
        write(name, header, frames, self.head + defs + "\n".join(lines) + "\n", props, keys)


# ------------------------------------------------------------ reusable sprites (layers)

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


def butterfly(cx, cy, wobbles, secs, cols=((255, 255, 230), (255, 245, 150)), fade=800):
    """A butterfly: one pixel flickering between two colours every 200 ms, fluttering around
    (cx, cy) on a sum of sines - wobbles [(axis, amp px, period s)], up to 4 - bilinear,
    fading in and out. A clip (2026-11-18)."""
    return ClipSpec(1, 1, [{(0, 0): led_hex(c)} for c in cols], [(0, cx, cy), (int(secs * 1000), cx, cy)],
                    wobble=[(ax, a, int(per * 1000), 0) for ax, a, per in wobbles], phase_ms=200,
                    snap=True, fade=(fade, fade))       # whole pixels: animals and birds (owner 2026-11-21)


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


def random_crossings(anim, layer, items, pause=(4000, 9000), weights=None, count=None, z=None, when=None):
    """A layer whose segments are: a pause (transparent, random hold) and crossings
    (lists of frames); after each crossing back to the pause. items: {name: frames} or
    {name: (frames, frame_ms)} for slower frames (hold frame_ms - 100, fade 100).
    Depth = layer order: clouds before Anim.front(), birds after it (or z=). when: flags."""
    anim.layer(layer, z, when)
    # more random events (owner 2026-11-19): every cloud gets a relative - another height, size
    # and speed - so a cloud layer has twice the variety (at most 15 crossings)
    import random as _random
    rr = _random.Random(f"clouds/{layer}")
    for k in list(items):
        v = items[k][0] if isinstance(items[k], tuple) else items[k]
        args = getattr(v, "cloud_args", None)
        if args and len(items) < 15:
            y, w, h, d, secs, col = args
            items[f"{k}-r"] = cloud_cross(max(-0.5, y + rr.uniform(-.6, .6)), w * rr.uniform(.75, 1.25),
                                          h * rr.uniform(.8, 1.2), d, secs * rr.uniform(.8, 1.2), col)
    names = list(items)
    w = weights or {}
    mid, jit = (pause[0] + pause[1]) // 2, (pause[1] - pause[0]) // 2
    assert len(names) <= 15, f"random_crossings {layer}: at most 15 crossings (16 next steps)"
    nxt = " ".join([f"{layer}-none:1"] + [f"{layer}-{n}:{w.get(n, 1)}" for n in names])
    anim.begin(10, 60)                                       # starts mid-crossing (the pause is skipped)
    anim.seg(f"{layer}-none", anim.add([EMPTY], f"--- hold {mid}±{jit} fade 0"), nxt)
    for n in names:
        it = items[n][0] if isinstance(items[n], tuple) else items[n]
        if isinstance(it, (ClipSpec, Clip)):
            anim.seg(f"{layer}-{n}", it, f"{layer}-none", count)
            continue
        fr, ms = items[n] if isinstance(items[n], tuple) else (items[n], 100)
        pr = [f"--- hold {ms - 100} fade 100"] * len(fr)        # explicit: the base may use other timings
        anim.seg(f"{layer}-{n}", anim.add(fr, "--- fade 0" if ms == 100 else f"--- hold {ms - 100} fade 0", pr),
                 f"{layer}-none", count)
