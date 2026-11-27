"""Writer for LPS2 scene files (layout: docs/format.md).

    sc = Scene(13, 11, seed=1)
    sc.layer("sky").state([(10, 20, 80, 255)] * (13 * 11))
    sc.write("out.lps")
"""
import re
import struct
import zlib
from pathlib import Path

from ledlib import srgb, led, mix  # re-exported colour helpers

__all__ = ["Scene", "Layer", "ByValue", "parse_when", "chars", "srgb", "led", "mix"]

NO_COND = 0xFFFF
TAG_VALS, TAG_COND, TAG_LAYR, TAG_MAPS, TAG_FX = 1, 2, 3, 4, 5
MAX_RAW = 1 << 20
MAX_RECORD = 0xFFFF
COND_OR, MAX_LITS, MAX_VALS, MAX_STATES, LIT_LEN = 4, 32, 64, 8, 32
LIT_RE = re.compile(r"[A-Za-z_][\w-]*(?:=[\w.-]+(?:\|[\w.-]+)*|(?:<=|>=|<|>)-?\d+(?:\.\d+)?)?")
_LIT_PARTS = re.compile(r"([A-Za-z_][\w-]*)(?:(=)(.+)|(<=|>=|<|>)(.+))?")
_OPS = {"=": 1, "<": 2, ">": 3, "<=": 4, ">=": 5}


def parse_when(expr):
    """'season=winter|autumn+!time=night,wind>8' -> [([true literals], [false literals]), ...]
    (',' = or, '+' = and, '!' = not; a literal: key (= key is "true"), key=a|b, key<n, key>n,
    key<=n, key>=n; numbers may be fractional), up to 4 alternatives. Same grammar as the old led.py."""
    alts = []
    for term in expr.split(","):
        st, cl = [], []
        for lit in term.split("+"):
            lit = lit.strip()
            neg = lit.startswith("!")
            nm = lit[1:] if neg else lit
            if not LIT_RE.fullmatch(nm) or len(nm) >= LIT_LEN:
                raise ValueError(f"when - '{lit}': key, key=a|b or key<number (up to {LIT_LEN - 1} characters)")
            (cl if neg else st).append(nm)
        alts.append((st, cl))
    if len(alts) > COND_OR:
        raise ValueError(f"when - no more than {COND_OR} comma-separated alternatives")
    return alts


class ByValue:
    """A parameter that follows a value: ByValue('sun', {0: 10, 1000: 40}) is linear between numeric
    keys (held at the ends); ByValue('time', {'day': 1, 'night': -1}) matches strings exactly (no
    match = 0). A missing numeric value takes the first point."""

    def __init__(self, key, points):
        if not points:
            raise ValueError("ByValue needs at least one point")
        if not re.fullmatch(r"[A-Za-z_][\w-]*", key) or len(key) >= LIT_LEN:
            raise ValueError(f"ByValue key {key!r} is not a value name")
        strs = [isinstance(k, str) for k in points]
        if any(strs) and not all(strs):
            raise ValueError("ByValue keys must be all numbers or all strings")
        if len(points) > 255:
            raise ValueError("ByValue has more than 255 points")
        self.key, self.str = key, all(strs)
        self.points = sorted(points.items()) if not self.str else list(points.items())


def _u16(v, what):
    v = int(v)
    if not 0 <= v <= 0xFFFF:
        raise ValueError(f"{what} {v} out of range 0..65535")
    return v


def _q8(v):
    return int(round(v * 256))


def _is_str(k):
    return isinstance(k, str)


def _rgba(p):
    if len(p) == 3:
        p = (*p, 255)
    return bytes(max(0, min(255, int(round(v)))) for v in p)


def chars(rows, legend):
    """Pixels from text rows: legend maps one character to (r, g, b, a) (or (r, g, b), opaque).
    Raises ValueError naming row and col of an unknown character or a ragged row."""
    out = []
    for y, row in enumerate(rows):
        if len(row) != len(rows[0]):
            raise ValueError(f"row {y} has {len(row)} chars, row 0 has {len(rows[0])}")
        for x, c in enumerate(row):
            if c not in legend:
                raise ValueError(f"unknown legend char {c!r} at row {y}, col {x}")
            out.append(legend[c])
    return out


class Layer:
    def __init__(self, scene, name, z, cond=NO_COND, fade_ms=1000, dy=0):
        self.scene, self.name, self.z = scene, name, z
        self.cond, self.fade_ms, self.dy = cond, int(fade_ms), dy
        self.states = []  # (cond, fade_ms, rgba bytes of the whole canvas)

    def state(self, pixels, when=None, fade_ms=1000):
        """Add a map state. `pixels` is a list of (r,g,b,a) (linear LED values, straight alpha),
        row-major, either the whole canvas (W+2m)*(H+2m) or only the visible W*H (then the
        margin is transparent). With `when` (a condition string) the state is shown while it holds: the first
        state whose condition holds wins, none = the layer is transparent; switching crossfades over this
        state's fade_ms. At most 8 states per layer."""
        s = self.scene
        fade_ms = _u16(fade_ms, "fade_ms")
        if len(self.states) >= MAX_STATES:
            raise ValueError(f"layer {self.name!r}: more than {MAX_STATES} map states")
        cond = s._cond(when)
        pixels = list(pixels)
        if len(pixels) == s.cw * s.ch:
            canvas = pixels
        elif len(pixels) == s.w * s.h:
            canvas = [(0, 0, 0, 0)] * (s.cw * s.ch)
            for y in range(s.h):
                for x in range(s.w):
                    canvas[(y + s.margin) * s.cw + x + s.margin] = pixels[y * s.w + x]
        else:
            raise ValueError(f"layer {self.name!r}: {len(pixels)} pixels, expected {s.w * s.h} "
                             f"(visible) or {s.cw * s.ch} (canvas with margin)")
        self.states.append((cond, int(fade_ms), b"".join(_rgba(p) for p in canvas)))
        return self


class Scene:
    def __init__(self, w, h, seed=0, margin=2):
        if not (1 <= w <= 255 and 1 <= h <= 255):
            raise ValueError("w and h must be 1..255")
        if not 0 <= seed <= 0xFFFFFFFF:
            raise ValueError(f"seed {seed} does not fit u32 (0..4294967295)")
        if not 0 <= margin <= 255:
            raise ValueError(f"margin {margin} out of range 0..255")
        self.w, self.h, self.seed, self.margin = w, h, seed, margin
        self.cw, self.ch = w + 2 * margin, h + 2 * margin
        self.layers = []
        self.tints = []      # (z, cond, fade_ms, rgba bytes)
        self.brights = []
        self._next_z = 0
        self._vals, self._lits, self._lit_recs, self._conds = [], [], [], []

    def layer(self, name, z=None, when=None, fade_ms=1000, dy=0):
        """New layer. Layers are ordered by z only; z=None: above the layers added so far (0, 1, 2...).
        `when`: the layer fades in/out over fade_ms as the condition changes. `dy`: vertical offset in
        pixels (a number or ByValue; fractional offsets resample linearly)."""
        if len(self.layers) >= 256:
            raise ValueError("more than 256 layers (the layer index is u8)")
        fade_ms = _u16(fade_ms, "fade_ms")
        cond = self._cond(when)    # may raise: validate before touching _next_z
        self._check_param(dy)
        if z is None:
            z = self._next_z
            self._next_z += 1
        layer = Layer(self, name, z, cond, fade_ms, dy)
        self.layers.append(layer)
        return layer

    def tint(self, rgba, when=None, z=0, fade_ms=1000):
        """A translucent colour veil (linear r,g,b,a; a = strength) at z. It acts only on the layers
        below it (strictly lower z) and fades in/out over fade_ms. No exception masks."""
        fade_ms = _u16(fade_ms, "fade_ms")
        self.tints.append((int(z), self._cond(when), fade_ms, _rgba(rgba)))

    def brightness(self, param):
        """Scene brightness in steps: a number or ByValue('time', {'day': 1, 'night': -1}). Reported
        per frame as Frame.level_shift_q8 (steps * 256); several calls add up."""
        self._check_param(param)
        self.brights.append(param)

    # --- values and conditions -------------------------------------------------------------------

    def _val(self, name):
        if name not in self._vals:
            if len(self._vals) >= MAX_VALS:
                raise ValueError(f"more than {MAX_VALS} distinct values")
            self._vals.append(name)
        return self._vals.index(name)

    def _lit(self, text):
        if text not in self._lits:
            if len(self._lits) >= MAX_LITS:
                raise ValueError(f"no more than {MAX_LITS} distinct literals in a scene")
            m = _LIT_PARTS.fullmatch(text)
            key, op, rhs = (m.group(1), "", "") if m.group(2) is None and m.group(4) is None else \
                (m.group(1), m.group(2) or m.group(4), m.group(3) or m.group(5))
            self._lit_recs.append(bytes([_OPS.get(op, 0), self._val(key)]) + rhs.encode())
            self._lits.append(text)
        return self._lits.index(text)

    def _cond(self, when):
        """Condition string -> id in the COND table (None = always = 0xFFFF). Identical ones are shared."""
        if when is None:
            return NO_COND
        rec = b""
        alts = parse_when(when)
        for st, cl in alts:
            rec += struct.pack("<II", sum(1 << self._lit(n) for n in st), sum(1 << self._lit(n) for n in cl))
        rec = bytes([len(alts)]) + rec
        if rec not in self._conds:
            self._conds.append(rec)
        return self._conds.index(rec)

    def _check_param(self, p):
        if isinstance(p, ByValue):
            self._val(p.key)
        elif not isinstance(p, (int, float)):
            raise ValueError(f"param must be a number or ByValue, got {p!r}")

    def _param(self, p):
        if isinstance(p, ByValue):
            out = bytes([1, self._val(p.key), 1 if p.str else 0, len(p.points)])
            for k, v in p.points:
                out += (bytes([len(k.encode())]) + k.encode() if p.str else struct.pack("<i", _q8(k))) \
                    + struct.pack("<i", _q8(v))
            return out
        return b"\x00" + struct.pack("<i", _q8(p))

    def write(self, path):
        """Write the file, return its bytes."""
        layr = maps = fx = b""
        for i, layer in enumerate(self.layers):
            layr += self._record(1, struct.pack("<hHH", layer.z, layer.cond, layer.fade_ms) + self._param(layer.dy))
            for cond, fade, rgba in layer.states:
                maps += self._record(1, struct.pack("<BHH", i, cond, fade) + rgba)
        for z, cond, fade, rgba in self.tints:
            fx += self._record(1, struct.pack("<hHH", z, cond, fade) + rgba)
        for p in self.brights:
            fx += self._record(2, self._param(p))
        # values and conditions were registered while the scene was built; params may add more
        vals = b"".join(self._record(1, v.encode()) for v in self._vals)
        cond = b"".join(self._record(1, r) for r in self._lit_recs) + b"".join(self._record(2, c) for c in self._conds)
        body = b"".join(self._section(t, d) for t, d in
                        ((TAG_VALS, vals), (TAG_COND, cond), (TAG_LAYR, layr), (TAG_MAPS, maps), (TAG_FX, fx)) if d)
        if len(body) > MAX_RAW:
            raise ValueError(f"scene body {len(body)} bytes exceeds the 1 MiB limit")
        head = b"LPS2" + struct.pack("<HBBIIB3x", 2, self.w, self.h, self.seed, len(body), self.margin)
        data = head + zlib.compress(body, 9)
        Path(path).write_bytes(data)
        return data

    @staticmethod
    def _section(tag, payload):
        return bytes([tag]) + len(payload).to_bytes(3, "little") + payload

    @staticmethod
    def _record(kind, payload):
        if len(payload) > MAX_RECORD:
            raise ValueError(f"record of {len(payload)} bytes exceeds 65535 (u16 length): canvas too big")
        return bytes([kind]) + struct.pack("<H", len(payload)) + payload
