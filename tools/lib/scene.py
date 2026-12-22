"""Writer for LPS2 scene files (layout: docs/format.md).

    sc = Scene(13, 11, seed=1)
    sc.layer("sky").state([(10, 20, 80, 255)] * (13 * 11))
    sc.write("out.lps")
"""
import math
import re
import struct
import zlib
from pathlib import Path

from ledlib import srgb, led, mix  # re-exported colour helpers

__all__ = ["Scene", "Layer", "ByValue", "ByVar", "Range", "Rect", "Mask", "Still", "Pass", "Hover", "Sprite", "Obj", "Group", "Plane", "Opaque", "Surface",
           "parse_when", "chars", "srgb", "led", "mix"]

# --- lint thresholds (docs/drawing.md) and the cost table (calibrated on the board, Task 13a) ---
LINT_PART_ALIVE, LINT_OBJ_ALIVE = 64, 16
LINT_WHITE_MIN, LINT_DARK_MAX = 250, 40
# Fitted on three measured scenes of the 13x11 board (ESP32-S3, max of the Render time sensor, 2026-11-27):
# village 8.7 ms, sakura (weather 5) 9.0 ms, field 7.3 ms; the fit is within 6 % of each (estimates 8.2 / 8.5 / 7.8 ms). A coarse model on purpose:
# the board spends a fixed few ms per frame (step, output, gamma) and the rest scales with the features.
COST_US = {
    "frame": 3000.0,          # fixed per frame: step, clock, output, gamma
    "pixel_layer": 0.2,       # per visible pixel per layer composed
    "dynamic_layer": 60.0,    # per layer that has modifiers, objects, particles or clips (extra bookkeeping)
    "mod_pixel": 0.9,         # per pixel a modifier targets
    "obj_pixel": 0.3,         # per sprite pixel of every possible instance (max_alive x w x h)
    "particle": 25.0,         # per particle of every source (max_alive)
    "xt_pass": 0.05,          # per visible pixel per crosstalk pass (two passes: near and reflected)
}
XT_PASSES = 2

NO_COND = 0xFFFF
TAG_VALS, TAG_COND, TAG_LAYR, TAG_MAPS, TAG_FX, TAG_MODS, TAG_OBJS, TAG_PART, TAG_SCEN, TAG_EVNT, TAG_CLIP = 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11
MAX_CLIPS, MAX_CLIP_BYTES = 16, 1 << 20
MAX_VARS, MAX_EVENTS, MAX_FADES, MAX_EVENT_MS = 32, 64, 64, 86400000
MAX_WARMUP_MS = 600000
MAX_WARMUP_STEP_MS = 2000
DEFAULT_WARMUP_STEP_MS = 250
MAX_PART_ALIVE, MAX_PLANES, MAX_PART_COLOURS, MAX_LYING = 64, 8, 8, 255
B_STILL, B_PASS, B_HOVER = 1, 2, 3
MOTIONS = {"smooth": 0, "snap": 1, "trail": 2}
BLENDS = {"normal": 0, "light": 1, "shade": 2}
MAX_ALIVE = 32
# Caps the core enforces (docs/format.md "Limits"); the writer refuses a scene over one.
MAX_MARGIN, MAX_CANVAS_PX, MAX_MOD_PIXELS, LINE_SLACK = 8, 16382, 65536, 16
LIMITS = {"layers": 64, "tints": 64, "brights": 16, "mods": 64, "sprites": 128, "groups": 32, "objs": 128,
          "lines": 64, "psrcs": 32, "surfaces": 16, "conds": 1024, "points": 4096}
MAX_OBJS, MAX_SPRITES = LIMITS["objs"], LIMITS["sprites"]
MOD_FLICKER, MOD_BLINK, MOD_WAVE, MOD_SWAY, MOD_GLOW = 1, 2, 3, 4, 5
DIRECTIONS = {"right": 0, "left": 1, "down": 2, "up": 3}
MAX_GLOW_RADIUS, MAX_FLICKER_COLOURS = 4, 8
MAX_RAW = 1 << 20
MAX_RECORD = 0xFFFF
COND_OR, MAX_LITS, MAX_VALS, MAX_STATES, LIT_LEN = 4, 32, 64, 8, 32
KEY_LEN = 23  # a value name, in bytes: the firmware's flags (HTTP / HA) take no longer key
LIT_RE = re.compile(r"[A-Za-z_][\w-]*(?:=[\w.-]+(?:\|[\w.-]+)*|(?:<=|>=|<|>)-?[0-9]{1,9}(?:\.[0-9]+)?)?")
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
    match = 0). A missing numeric value takes the first point. fade_ms: when the value changes the
    result moves linearly to its new target over that long instead of jumping (0 = jump)."""

    def __init__(self, key, points, fade_ms=0):
        if not points:
            raise ValueError("ByValue needs at least one point")
        if not re.fullmatch(r"[A-Za-z_][\w-]*", key) or len(key) >= LIT_LEN:
            raise ValueError(f"ByValue key {key!r} is not a value name")
        strs = [isinstance(k, str) for k in points]
        if any(strs) and not all(strs):
            raise ValueError("ByValue keys must be all numbers or all strings")
        if len(points) > 255:
            raise ValueError("ByValue has more than 255 points")
        if not isinstance(fade_ms, int) or isinstance(fade_ms, bool) or not 0 <= fade_ms <= 0xFFFF:
            raise ValueError("ByValue fade_ms: an integer 0..65535")
        self.fade_ms = fade_ms
        self.key, self.str = key, all(strs)
        self.points = sorted(points.items()) if not self.str else list(points.items())


class ByVar:
    """A parameter that follows a scene variable (see Scene.var / Scene.event): offset + variable * scale."""

    def __init__(self, var, scale=1, offset=0):
        if not isinstance(var, str) or not re.fullmatch(r"[A-Za-z_][\w-]*", var) or len(var) >= LIT_LEN:
            raise ValueError(f"ByVar variable {var!r} is not a variable name")
        for what, v in (("scale", scale), ("offset", offset)):
            if not isinstance(v, (int, float)) or isinstance(v, bool):
                raise ValueError(f"ByVar {what}: a number")
        self.var, self.scale, self.offset = var, scale, offset


class Range:
    """A parameter drawn at random once per pixel at load (per modifier for wave and glow):
    Range(200, 600) is a value between 200 and 600, fixed for that pixel from then on."""

    def __init__(self, lo, hi):
        if not (isinstance(lo, (int, float)) and isinstance(hi, (int, float))) or lo > hi:
            raise ValueError(f"Range({lo!r}, {hi!r}): needs two numbers, lo <= hi")
        self.lo, self.hi = lo, hi


class Rect:
    """A rectangle of pixels in visible coordinates (0,0 = top-left LED; negatives and overflow reach
    into the margin)."""

    def __init__(self, x, y, w, h):
        if w < 1 or h < 1:
            raise ValueError(f"Rect({x}, {y}, {w}, {h}): w and h must be at least 1")
        self.x, self.y, self.w, self.h = int(x), int(y), int(w), int(h)


class Mask:
    """A bitset over the picture: one flag per pixel, row-major, either the visible w*h or the whole
    canvas (w+2m)*(h+2m) (the margin is then included)."""

    def __init__(self, flags):
        self.flags = [bool(f) for f in flags]


class Sprite:
    """Frames of a small RGBA image (see Scene.sprite)."""

    def __init__(self, index, w, h, phase_ms, frames):
        self.index, self.w, self.h, self.phase_ms, self.frames = index, w, h, phase_ms, frames


class Group:
    """A cap on how many instances of its objects live at once (see Scene.group)."""

    def __init__(self, index, name):
        self.index, self.name = index, name


class Obj:
    """Handle of an object made by Scene.obj (its index is the record index)."""

    def __init__(self, index, sprite, layer, max_alive):
        self.index, self.sprite, self.layer, self.max_alive = index, sprite, layer, max_alive


class Still:
    """The object sits at a point (visible coordinates, may be fractional; the sprite's top-left pixel)."""

    def __init__(self, at=(0, 0)):
        self.at = at


class Pass:
    """The object enters from outside the canvas, crosses along `path` (points, straight lines between them,
    px) at `speed` px/s, leaves, waits `pause` ms and repeats. dir='any': each crossing runs the path forward
    or backward at random; 'fwd': always forward. flip: the sprite is mirrored when it moves left; flip_y: mirrored
    vertically when it moves up (towards smaller y; both from the crossing's first and last point). The first
    and the last point must be off the visible picture (in the margin or beyond); a path that ends inside
    the canvas goes on straight until the sprite has left it. speed_at: 'live' (default) reads a ByValue / ByVar
    speed at every step; 'spawn' reads it once when the crossing starts and keeps it (a streak spawned during a gust
    keeps the gust's speed and leaves); a Range is always drawn per crossing. hidden_ends: the first and the last point
    may be inside the picture, where the scene hides them itself (behind a layer above, or with a condition that
    fades the object out): an alien that comes out of a saucer and goes back in."""

    def __init__(self, path, speed, dir="any", pause=Range(2000, 8000), flip=True, speed_at="live", hidden_ends=False,
                 flip_y=False):
        if speed_at not in ("live", "spawn"):
            raise ValueError("Pass: speed_at is 'live' or 'spawn'")
        self.path, self.speed, self.dir, self.pause, self.flip = list(path), speed, dir, pause, flip
        self.speed_at, self.hidden_ends, self.flip_y = speed_at, hidden_ends, flip_y


class Hover:
    """The object flies between the listed points at `speed` px/s, dwelling `dwell` ms at each; at the end of
    a dwell it flies off the canvas with chance `leave_chance` (0..1) and returns after `away` ms."""

    def __init__(self, points, speed=3, dwell=Range(500, 3000), leave_chance=0.0, away=Range(3000, 10000)):
        self.points, self.speed, self.dwell, self.leave_chance, self.away = list(points), speed, dwell, leave_chance, away


class Plane:
    """One depth plane of a particle source: the layer its particles are drawn on, their `share` of the
    spawns (relative to the other planes), multipliers for `size` (edge in px), `speed` (velocity and drift) and
    `bright` (alpha, at most 1 in effect), the `surface` (Scene.surface) they lie on (None: they fall
    out of the canvas) and `land`: 'first' (the first surface cell reached) or 'scatter' (a random cell of the
    surface in the column of the spawn, so a several-row field fills evenly)."""

    def __init__(self, layer, share=1, size=1, speed=1, bright=1, surface=None, land="first"):
        if share <= 0 or size < 0 or speed < 0 or bright < 0:
            raise ValueError("Plane: share > 0 and size, speed, bright >= 0")
        if land not in ("first", "scatter"):
            raise ValueError("Plane: land is 'first' or 'scatter'")
        self.land = land
        self.layer, self.share, self.size, self.speed, self.bright, self.surface = layer, share, size, speed, bright, surface


class Opaque:
    """Surface mask from a layer: the cells whose pixel alpha in state `state` is at least `min_alpha`."""

    def __init__(self, layer, state=0, min_alpha=128):
        self.layer, self.state, self.min_alpha = layer, state, min_alpha


class Surface:
    """Cells where particles may lie, and how many lie at once (see Scene.surface); `sheet` = (w, h) of the sheet it
    lies on (the planes that use it must have that sheet)."""

    def __init__(self, index, max_lying, sheet=None):
        self.index, self.max_lying, self.sheet = index, max_lying, sheet


def _u16(v, what):
    v = int(v)
    if not 0 <= v <= 0xFFFF:
        raise ValueError(f"{what} {v} out of range 0..65535")
    return v


def _bits(idx):
    """literal indices -> a bit mask (a literal named twice is one bit, not a carry into the next)"""
    m = 0
    for i in idx:
        m |= 1 << i
    return m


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
    def __init__(self, scene, name, z, cond=NO_COND, fade_ms=1000, dy=0, dx=0, sw=None, sh=None, ox=0, oy=0):
        self.scene, self.name, self.z = scene, name, z
        self.cond, self.fade_ms, self.dy, self.dx = cond, int(fade_ms), dy, dx
        # the sheet: sw x sh pixels, its top-left pixel at canvas (ox, oy) (default: the canvas)
        self.sw, self.sh = (scene.cw if sw is None else sw), (scene.ch if sh is None else sh)
        self.ox, self.oy = ox, oy
        self.states = []  # (cond, fade_ms, rgba bytes of the whole sheet)
        self.mods = []    # (kind, bytes after the layer index): pixel modifiers, in file order
        self.sway_y = False   # a vertical sway (the core then uses the sheet buffer)
        self.veil = False     # a computed veil over other layers (a shade), not a drawing: lint skips its lines
        self.xpad = 0         # how far a sideways sway can bring a pixel into the window (the buffered sheet columns)

    @property
    def canvas_sheet(self):
        """the sheet is the canvas at its corner (the default layer)"""
        s = self.scene
        return (self.sw, self.sh, self.ox, self.oy) == (s.cw, s.ch, 0, 0)

    def _sheet_fields(self):
        """write the sheet fields (param dx, u16 sw, sh, i16 ox, oy) only when one differs from the default"""
        return not (self.canvas_sheet and isinstance(self.dx, (int, float)) and self.dx == 0)

    def sheet_xy(self, x, y):
        """visible coordinates of the sheet at rest -> sheet coordinates"""
        m = self.scene.margin
        return x + m - self.ox, y + m - self.oy

    def _pixels(self, pixels, what):
        """a raster of the layer -> one value per sheet pixel: the sheet (sw*sh); for a default layer also the visible
        w*h (the margin then gets `None`)"""
        s = self.scene
        pixels = list(pixels)
        if len(pixels) == self.sw * self.sh:
            return pixels
        if self.canvas_sheet and len(pixels) == s.w * s.h:
            out = [None] * (s.cw * s.ch)
            for y in range(s.h):
                for x in range(s.w):
                    out[(y + s.margin) * s.cw + x + s.margin] = pixels[y * s.w + x]
            return out
        if self.canvas_sheet:
            raise ValueError(f"layer {self.name!r}: {what} of {len(pixels)} pixels, expected {s.w * s.h} "
                             f"(visible) or {s.cw * s.ch} (canvas with margin)")
        raise ValueError(f"layer {self.name!r}: {what} of {len(pixels)} pixels, expected {self.sw * self.sh} "
                         f"(its {self.sw} x {self.sh} sheet)")

    def _mask(self, flags):
        """mask flags -> one per sheet pixel (a default layer: also the visible w*h)"""
        s = self.scene
        f = list(flags)
        if len(f) == self.sw * self.sh or (self.canvas_sheet and len(f) == s.w * s.h):
            return self._pixels(f, "a mask")
        if self.canvas_sheet:
            raise ValueError(f"mask has {len(f)} flags, expected {s.w * s.h} (visible) or {s.cw * s.ch} (canvas)")
        raise ValueError(f"mask has {len(f)} flags, expected {self.sw * self.sh} (the layer's {self.sw} x {self.sh} sheet)")

    def state(self, pixels, when=None, fade_ms=1000):
        """Add a map state. `pixels` is a list of (r,g,b,a) (linear LED values, straight alpha), row-major over the
        layer's sheet (sw*sh); for a default layer (the sheet is the canvas) either the whole canvas (W+2m)*(H+2m)
        or only the visible W*H (then the margin is transparent). With `when` (a condition string) the state is
        shown while it holds: the first state whose condition holds wins, none = the layer is transparent;
        switching crossfades over this state's fade_ms. At most 8 states per layer."""
        s = self.scene
        fade_ms = _u16(fade_ms, "fade_ms")
        if len(self.states) >= MAX_STATES:
            raise ValueError(f"layer {self.name!r}: more than {MAX_STATES} map states")
        cond = s._cond(when)
        sheet = [(0, 0, 0, 0) if p is None else p for p in self._pixels(pixels, "a state")]
        self.states.append((cond, int(fade_ms), b"".join(_rgba(p) for p in sheet)))
        return self

    # --- pixel modifiers -------------------------------------------------------------------------
    # `pixels` (a target) is one (x, y), a list of them, a Rect or a Mask, in VISIBLE coordinates:
    # (0, 0) is the top-left LED, negatives and x >= w / y >= h reach into the margin; anything outside
    # the canvas (margin included) is a ValueError. Every targeted pixel lives on its own random stream.
    # Parameters are numbers, ByValue or Range (drawn at load per pixel).

    def _mod(self, kind, target, *parts):
        s = self.scene
        if sum(len(l.mods) for l in s.layers) >= LIMITS["mods"]:
            raise ValueError(f"more than {LIMITS['mods']} modifiers")
        t = s._target(target, self)
        s._mod_px += Scene._target_pixels(t)
        if s._mod_px > MAX_MOD_PIXELS:
            raise ValueError(f"more than {MAX_MOD_PIXELS} modifier pixels in all")
        self.mods.append((kind, bytes([s.layers.index(self)]) + t + b"".join(parts)))
        return self

    def flicker(self, pixels, colours=None, strength=None, period_ms=Range(200, 600)):
        """Random flicker, each pixel with its own phase and rhythm (period_ms around `period_ms`).
        colours=[(r,g,b[,a]), ...] (1..8): the pixel's colour wanders between them, replacing the map's
        colour (alpha from the colour; opaque if omitted). strength (0..1): the map's colour dips to
        (1 - strength) at the darkest. Give colours or strength, not both."""
        s = self.scene
        if (colours is None) == (strength is None):
            raise ValueError("flicker: give colours or strength (exactly one)")
        s._check_param(period_ms, True)
        if colours is not None:
            colours = list(colours)
            if not 1 <= len(colours) <= MAX_FLICKER_COLOURS:
                raise ValueError(f"flicker: 1..{MAX_FLICKER_COLOURS} colours")
            head = bytes([1, len(colours)]) + b"".join(_rgba(c) for c in colours)
        else:
            s._check_param(strength, True)
            head = b"\x00" + s._param(strength)
        return self._mod(MOD_FLICKER, pixels, head, s._param(period_ms))

    def blink(self, pixels, on_ms, off_ms, jitter=0.0):
        """Pixel alternates visible (the map's pixel) for on_ms and hidden for off_ms; each phase is
        stretched by a random factor 1 +- jitter (0..1). Random start phase per pixel."""
        s = self.scene
        for p in (on_ms, off_ms, jitter):
            s._check_param(p, True)
        return self._mod(MOD_BLINK, pixels, s._param(on_ms), s._param(off_ms), s._param(jitter))

    def wave(self, area, direction, speed, width, colour=None, strength=None):
        """A crest running over `area` along direction (right|left|down|up) at `speed` px/s, `width` px
        wide, wrapping at the end. strength: brightness x (1 + strength) at the crest (negative =
        darker); colour (r,g,b,a): the pixels blend toward it at the crest. Give one of them."""
        s = self.scene
        if direction not in DIRECTIONS:
            raise ValueError(f"wave: direction must be one of {sorted(DIRECTIONS)}, got {direction!r}")
        if (colour is None) == (strength is None):
            raise ValueError("wave: give colour or strength (exactly one)")
        s._check_param(speed, True)
        s._check_param(width, True)
        if colour is not None:
            tail = b"\x01" + _rgba(colour)
        else:
            s._check_param(strength, True)
            tail = b"\x00" + s._param(strength)
        return self._mod(MOD_WAVE, area, bytes([DIRECTIONS[direction]]), s._param(speed), s._param(width), tail)

    def sway(self, pixels, amp_px, period_ms, axis="x"):
        """Each pixel's content swings by up to amp_px (split between two pixels), random phase: sideways (axis 'x')
        or up and down (axis 'y': the layer is then composed through the sheet buffer)."""
        s = self.scene
        if axis not in ("x", "y"):
            raise ValueError(f"sway: axis is 'x' or 'y', got {axis!r}")
        s._check_param(amp_px, True)
        s._check_param(period_ms, True)
        self.sway_y |= axis == "y"
        if axis == "x":
            if isinstance(amp_px, Range):
                a = max(abs(amp_px.lo), abs(amp_px.hi))
            elif isinstance(amp_px, ByValue):
                a = max([0] + [abs(v) for _, v in amp_px.points])
            elif isinstance(amp_px, ByVar):
                a = self.sw            # unknown here: the core bounds it by the variable's events
            else:
                a = abs(amp_px)
            self.xpad = min(self.sw, max(self.xpad, math.ceil(a) + 1))
        return self._mod(MOD_SWAY, pixels, s._param(amp_px), s._param(period_ms), b"\x01" if axis == "y" else b"")

    def glow(self, pixels, radius=1, strength=0.0):
        """The pixels spread light onto neighbours within `radius` (1..4, Chebyshev distance): a
        neighbour at distance d gets strength * (radius + 1 - d) / radius of the source's colour. Acts on
        what is composed from this layer and below (not on layers above); the source may sit in the
        margin. strength 0 (the default) = off."""
        s = self.scene
        if not isinstance(radius, int) or not 1 <= radius <= MAX_GLOW_RADIUS:
            raise ValueError(f"glow: radius must be an integer 1..{MAX_GLOW_RADIUS}")
        s._check_param(strength, True)
        return self._mod(MOD_GLOW, pixels, bytes([radius]), s._param(strength))


class Scene:
    def __init__(self, w, h, seed=0, margin=2):
        if not (1 <= w <= 255 and 1 <= h <= 255):
            raise ValueError("w and h must be 1..255")
        if not 0 <= seed <= 0xFFFFFFFF:
            raise ValueError(f"seed {seed} does not fit u32 (0..4294967295)")
        if not 0 <= margin <= MAX_MARGIN:
            raise ValueError(f"margin {margin} out of range 0..{MAX_MARGIN}")
        if (w + 2 * margin) * (h + 2 * margin) > MAX_CANVAS_PX:
            raise ValueError(f"canvas {w + 2 * margin}x{h + 2 * margin} has more than {MAX_CANVAS_PX} pixels "
                             "((w+2m) x (h+2m))")
        self.w, self.h, self.seed, self.margin = w, h, seed, margin
        self.cw, self.ch = w + 2 * margin, h + 2 * margin
        self.layers = []
        self.tints = []      # (z, cond, fade_ms, rgba bytes)
        self.brights = []
        self.sprites, self.groups, self.objs, self.lines = [], [], [], []   # objects (OBJS)
        self._group_objs = []   # the Group handles made by group() (group= must name one of them)
        self.surfaces, self.psrcs, self.warmup_ms = [], [], 0   # PART surfaces and sources, SCEN warmup
        self.warmup_step_ms = DEFAULT_WARMUP_STEP_MS
        self._next_z = 0
        self._vals, self._lits, self._lit_recs, self._conds = [], [], [], []
        self._fades = self._points = 0
        self._vars, self._events = [], []   # EVNT: (name, rest q8), event records
        self._egroups = []                  # event group names (index = the id in the records)
        self.clips = []                     # CLIP records
        self._mod_px = 0                    # targeted pixels of all modifiers (capped)
        self._dyn = set()                   # layer indexes particles and clips draw on (for cost())

    def layer(self, name, z=None, when=None, fade_ms=1000, dy=0, dx=0, size=None, at=None):
        """New layer. Layers are ordered by z only; z=None: above the layers added so far (0, 1, 2...).
        `when`: the layer fades in/out over fade_ms as the condition changes. `dy`, `dx`: vertical / horizontal
        offset in pixels (a number, ByValue or ByVar; fractional offsets resample linearly on both axes).
        `size=(w, h)`: the layer is a sheet of that many pixels (default: the canvas), its top-left pixel at
        `at=(x, y)` in visible coordinates (default (-m, -m): the canvas corner). Everything later placed on the
        layer (states, modifier targets, object paths and points, line anchors, particle areas, surface masks, clip
        frames) is given in visible coordinates of the sheet at rest (as if dx = dy = 0)."""
        if len(self.layers) >= LIMITS["layers"]:
            raise ValueError(f"more than {LIMITS['layers']} layers")
        fade_ms = _u16(fade_ms, "fade_ms")
        cond = self._cond(when)    # may raise: validate before touching _next_z
        self._check_param(dy)    # a Range here is refused: it has nothing to be drawn for
        self._check_param(dx)
        sw, sh = (self.cw, self.ch) if size is None else size
        if not all(isinstance(v, int) and not isinstance(v, bool) for v in (sw, sh)) or not (
                1 <= sw <= 0xFFFF and 1 <= sh <= 0xFFFF and sw * sh <= MAX_CANVAS_PX):
            raise ValueError(f"layer {name!r}: a sheet of 1 .. {MAX_CANVAS_PX} pixels (w x h, integers), got {size!r}")
        ax, ay = (-self.margin, -self.margin) if at is None else at
        if not all(isinstance(v, int) and not isinstance(v, bool) for v in (ax, ay)) or not (
                -0x8000 <= ax + self.margin <= 0x7FFF and -0x8000 <= ay + self.margin <= 0x7FFF):
            raise ValueError(f"layer {name!r}: at=(x, y) integers (visible coordinates), got {at!r}")
        if z is None:
            z = self._next_z
            self._next_z += 1
        layer = Layer(self, name, z, cond, fade_ms, dy, dx, sw, sh, ax + self.margin, ay + self.margin)
        self.layers.append(layer)
        return layer

    def tint(self, rgba, when=None, z=0, fade_ms=1000):
        """A translucent colour veil (linear r,g,b,a; a = strength) at z. It acts only on the layers
        below it (strictly lower z) and fades in/out over fade_ms. No exception masks."""
        fade_ms = _u16(fade_ms, "fade_ms")
        if len(self.tints) >= LIMITS["tints"]:
            raise ValueError(f"more than {LIMITS['tints']} tints")
        self.tints.append((int(z), self._cond(when), fade_ms, _rgba(rgba)))

    def brightness(self, param):
        """Scene brightness in steps: a number or ByValue('time', {'day': 1, 'night': -1}). Reported
        per frame as Frame.level_shift_q8 (steps * 256); several calls add up."""
        self._check_param(param)
        if len(self.brights) >= LIMITS["brights"]:
            raise ValueError(f"more than {LIMITS['brights']} brightness records")
        self.brights.append(param)

    # --- objects -----------------------------------------------------------------------------------

    def sprite(self, phases, phase_ms=200, legend=None):
        """A small RGBA image with phases (animation frames, switched every phase_ms ms): `phases` is a list of
        frames, a frame a list of rows, a row a list of (r,g,b[,a]) tuples (linear LED values) or, with `legend`
        (char -> colour), a string. All frames have the same size (at most 255 x 255; a record holds 65535 bytes)."""
        if len(self.sprites) >= MAX_SPRITES:
            raise ValueError(f"more than {MAX_SPRITES} sprites")
        phase_ms = _u16(phase_ms, "phase_ms")
        if not phase_ms or not phases or len(phases) > 255:
            raise ValueError("sprite: phase_ms >= 1 and 1..255 phases")
        frames, w, h = [], None, None
        for fi, rows in enumerate(phases):
            pix = []
            for y, row in enumerate(rows):
                if isinstance(row, str):
                    if legend is None:
                        raise ValueError("sprite: string rows need a legend")
                    row = chars([row], legend)
                if w is None:
                    w = len(row)
                if len(row) != w or not row:
                    raise ValueError(f"sprite phase {fi} row {y} has {len(row)} pixels, expected {w}")
                pix += [_rgba(p) for p in row]
            if h is None:
                h = len(rows)
            if len(rows) != h or not rows:
                raise ValueError(f"sprite phase {fi} has {len(rows)} rows, expected {h}")
            frames.append(b"".join(pix))
        if not (w <= 255 and h <= 255) or 4 * w * h * len(frames) + 6 > MAX_RECORD:
            raise ValueError(f"sprite {w}x{h} with {len(frames)} phases does not fit a 65535-byte record")
        sp = Sprite(len(self.sprites), w, h, phase_ms, frames)
        self.sprites.append(sp)
        return sp

    def group(self, name, max, min=0):
        """A group: objects made with group=it spawn only while fewer than `max` (a number or ByValue)
        instances of the group are alive. `min` (default 0, a number or ByValue): while fewer than `min` are
        alive, a member that could spawn (its `when` holds, every group of it has room) spawns without waiting
        for its pause, one per step; never above `max`. Only Pass members wait for a pause, so only they are
        forced."""
        self._check_param(max)
        self._check_param(min)
        for what, p in (("max", max), ("min", min)):
            if isinstance(p, (int, float)) and p < 0:
                raise ValueError(f"group {what} must not be negative")
        if isinstance(max, (int, float)) and isinstance(min, (int, float)) and min > max:
            raise ValueError(f"group min {min} is above its max {max}")
        if len(self.groups) >= LIMITS["groups"]:
            raise ValueError(f"more than {LIMITS['groups']} groups")
        g = Group(len(self.groups), name)
        self.groups.append((name, max, min))
        self._group_objs.append(g)
        return g

    def _visible_off(self, sp, p, what, layer):
        """a Pass end must be off the visible picture (a default layer) or off the layer's sheet at rest (a sheet
        layer, where the object lives until it has left the sheet)"""
        x, y = p
        if layer.canvas_sheet:
            x0, y0, w, h, where = 0, 0, self.w, self.h, "the visible picture"
        else:
            x0, y0, w, h, where = layer.ox - self.margin, layer.oy - self.margin, layer.sw, layer.sh, "the layer's sheet"
        sx, sy = math.ceil(x) + sp.w - 1, math.ceil(y) + sp.h - 1       # last pixel touched (smooth spread)
        if not (sx < x0 or math.floor(x) >= x0 + w or sy < y0 or math.floor(y) >= y0 + h):
            raise ValueError(f"Pass: the {what} point {p} is not outside {where} "
                             f"(the sprite would touch it): start and end beyond its edge")

    def _anchor(self, a, layer):
        if isinstance(a, Obj):
            a = (a, 0, 0)
        S = LINE_SLACK
        if isinstance(a, tuple) and len(a) == 3 and isinstance(a[0], Obj):
            if abs(a[1]) > self.cw + S or abs(a[2]) > self.ch + S:
                raise ValueError(f"line anchor offset {a[1:]} is further than the canvas size + {S} px")
            return bytes([1, a[0].index]) + struct.pack("<ii", _q8(a[1]), _q8(a[2]))
        if isinstance(a, tuple) and len(a) == 2 and all(isinstance(v, (int, float)) for v in a):
            x, y = layer.sheet_xy(*a)
            if not (-S <= x <= layer.sw + S and -S <= y <= layer.sh + S):
                raise ValueError(f"line anchor {a} is further than {S} px outside the "
                                 f"{'canvas' if layer.canvas_sheet else 'sheet'}")
            return bytes([0, 0xFF]) + struct.pack("<ii", _q8(x), _q8(y))
        raise ValueError(f"line anchor {a!r}: an object, (object, dx, dy) or a fixed (x, y)")

    def obj(self, sprite, layer, behaviour=None, when=None, fade_ms=1000, group=None, motion="smooth",
            blend="normal", variants=None, attach=None, link=None, max_alive=1):
        """An object: instances of `sprite` drawn on `layer` (at its z; within a layer in creation order)
        in canvas coordinates with sub-pixel position (smooth: bilinear between pixels, snap: whole pixels,
        trail: snap plus a fading copy where it stood). behaviour: Still / Pass / Hover (default Still((0, 0))).
        `when`: fades in/out over fade_ms (a Pass does not spawn while it is false). `group`: see group().
        `variants`: each instance picks one at spawn: a Sprite or an (r,g,b[,a]) tint (sprite colour x tint
        colour / 255, alpha x tint alpha / 255). `attach=(parent, dx, dy)`: the position is the parent's plus an
        offset; the instance exists exactly while the parent's (same slot) does and is visible, fading with it.
        `link=other`: shares its lifetime and phase clock with `other` (the same slot), at its own Still point
        on its own layer with its own sprite and blend; attach or link, not both. blend: normal (alpha over),
        light (add) or shade (darken by sprite colour x alpha). max_alive: instances at once (Pass, Hover)."""
        if len(self.objs) >= MAX_OBJS:
            raise ValueError(f"more than {MAX_OBJS} objects")
        if motion not in MOTIONS:
            raise ValueError(f"motion must be one of {sorted(MOTIONS)}, got {motion!r}")
        if blend not in BLENDS:
            raise ValueError(f"blend must be one of {sorted(BLENDS)}, got {blend!r}")
        if attach is not None and link is not None:
            raise ValueError("an object takes attach or link, not both")
        fade_ms = _u16(fade_ms, "fade_ms")
        cond = self._cond(when)
        beh = behaviour if behaviour is not None else Still((0, 0))
        follow, mode, dx, dy = 0xFF, 0, 0, 0
        if attach is not None or link is not None:
            if group is not None:
                raise ValueError("an attached or linked object has no group (it follows its parent)")
            if not isinstance(beh, Still):
                raise ValueError("an attached or linked object takes no behaviour of its own (Still for the position of a link)")
            master = attach[0] if attach is not None else link
            if not isinstance(master, Obj):
                raise ValueError("attach=(parent, dx, dy) / link=object: an object made by obj()")
            follow, mode = master.index, 1 if attach is not None else 2
            if attach is not None:
                dx, dy = _q8(attach[1]), _q8(attach[2])
            max_alive = master.max_alive
        elif isinstance(beh, Still):
            max_alive = 1
        if not 1 <= max_alive <= MAX_ALIVE:
            raise ValueError(f"max_alive 1..{MAX_ALIVE}")
        vrecs = b""
        sprites = [sprite]
        for v in variants or []:
            if isinstance(v, Sprite):
                vrecs += bytes([0, v.index, 0, 0, 0, 0])
                sprites.append(v)
            else:
                vrecs += bytes([1, 0]) + _rgba(v)
        if len(variants or []) > 255:
            raise ValueError("more than 255 variants")
        if layer not in self.layers:
            raise ValueError("obj: layer is not a layer of this scene")

        def pt(p):      # visible coordinates of the sheet at rest -> sheet coordinates, q8
            return struct.pack("<ii", *(_q8(v) for v in layer.sheet_xy(*p)))
        if isinstance(beh, Still):
            bt = bytes([B_STILL]) + pt(beh.at)
        elif isinstance(beh, Pass):
            if len(beh.path) < 2:
                raise ValueError("Pass: a path of at least 2 points")
            if beh.dir not in ("any", "fwd"):
                raise ValueError("Pass: dir is 'any' or 'fwd'")
            self._check_param(beh.speed, True)
            self._check_param(beh.pause, True)
            if isinstance(beh.speed, (int, float)) and beh.speed <= 0:
                raise ValueError("Pass: speed must be above 0")
            for sp in sprites if not beh.hidden_ends else ():
                self._visible_off(sp, beh.path[0], "first", layer)
                self._visible_off(sp, beh.path[-1], "last", layer)
            bt = bytes([B_PASS, (1 if beh.dir == "any" else 0) | (2 if beh.flip else 0)
                        | (4 if beh.speed_at == "spawn" else 0) | (8 if beh.flip_y else 0)]) \
                + self._param(beh.speed) + self._param(beh.pause) + bytes([len(beh.path)]) \
                + b"".join(pt(p) for p in beh.path)
        elif isinstance(beh, Hover):
            if not beh.points:
                raise ValueError("Hover: at least one point")
            for p in (beh.speed, beh.dwell, beh.leave_chance, beh.away):
                self._check_param(p, True)
            if isinstance(beh.speed, (int, float)) and beh.speed <= 0:
                raise ValueError("Hover: speed must be above 0")
            bt = bytes([B_HOVER]) + self._param(beh.speed) + self._param(beh.dwell) + self._param(beh.leave_chance) \
                + self._param(beh.away) + bytes([len(beh.points)]) \
                + b"".join(pt(p) for p in beh.points)
        else:
            raise ValueError(f"behaviour {beh!r}: Still, Pass or Hover")
        li = self.layers.index(layer)
        gs = () if group is None else tuple(group) if isinstance(group, (tuple, list)) else (group,)
        if len(gs) > 2:
            raise ValueError("an object belongs to at most two groups")
        if not all(any(g is h for h in self._group_objs) for g in gs):
            raise ValueError("group= takes a group of this scene (Scene.group) or a tuple of two")
        if len(gs) == 2 and gs[0] is gs[1]:
            raise ValueError("an object names the same group twice")
        gi = 0xFF if not gs else gs[0].index
        g2 = bytes([gs[1].index]) if len(gs) == 2 else b""     # trailing optional byte after the behaviour
        head = struct.pack("<BBHHBBBBBBii", sprite.index, li, cond, fade_ms, MOTIONS[motion], BLENDS[blend], gi,
                           max_alive, follow, mode, dx, dy) + bytes([len(variants or [])]) + vrecs
        o = Obj(len(self.objs), sprite, layer, max_alive)
        self.objs.append(head + bt + g2)
        return o

    def line(self, a, b, rgba, layer):
        """A straight line (whole pixels, Bresenham) between two anchors, redrawn every frame on `layer`
        under that layer's objects. An anchor: an object (the position of its first live instance, the
        line is not drawn while it has none), (object, dx, dy) or a fixed (x, y) in visible coordinates."""
        if len(self.lines) >= LIMITS["lines"]:
            raise ValueError(f"more than {LIMITS['lines']} lines")
        self.lines.append(bytes([self.layers.index(layer)]) + self._anchor(a, layer) + self._anchor(b, layer) + _rgba(rgba))

    # --- particles ---------------------------------------------------------------------------------

    def _sheet_flags(self, t, layer):
        """Surface mask (Rect, Mask, Opaque, a cell (x, y) or a list of cells; visible coordinates of the layer's sheet
        at rest) -> one flag per sheet cell."""
        m = self.margin
        full = [False] * (layer.sw * layer.sh)

        def mark(x, y):
            cx, cy = layer.sheet_xy(int(x), int(y))
            if not (0 <= cx < layer.sw and 0 <= cy < layer.sh):
                if layer.canvas_sheet:
                    raise ValueError(f"surface cell ({x}, {y}) is outside the canvas: visible x {-m}..{self.w + m - 1}, "
                                     f"y {-m}..{self.h + m - 1}")
                raise ValueError(f"surface cell ({x}, {y}) is outside the layer's sheet")
            full[cy * layer.sw + cx] = True
        if isinstance(t, Opaque):
            if t.layer not in self.layers or not 0 <= t.state < len(t.layer.states):
                raise ValueError("Opaque: a layer of this scene and one of its states")
            rgba = t.layer.states[t.state][2]
            for i in range(layer.sw * layer.sh):
                full[i] = rgba[4 * i + 3] >= t.min_alpha
        elif isinstance(t, Rect):
            for y in range(t.y, t.y + t.h):
                for x in range(t.x, t.x + t.w):
                    mark(x, y)
        elif isinstance(t, Mask):
            full = [f is not None and bool(f) for f in layer._mask(t.flags)]
        else:
            if isinstance(t, tuple) and len(t) == 2 and all(isinstance(v, int) for v in t):
                t = [t]
            for x, y in t:
                mark(x, y)
        return full

    def surface(self, mask, max_lying, layer=None):
        """A surface: the cells particles of a plane may lie on. `mask`: a list of cells, a Rect, a Mask or
        Opaque(layer, state, min_alpha) (the opaque pixels of a layer's state). A particle falling through the
        cells lands on the first free one it reaches; at most `max_lying` (1..255) lie at once on a surface (all
        its planes together): beyond that the oldest starts to melt. `layer`: the layer whose sheet the mask is on
        (visible coordinates of the sheet at rest; default the canvas, or Opaque's layer); every plane that uses the
        surface must have a sheet of that size."""
        if not isinstance(max_lying, int) or not 1 <= max_lying <= MAX_LYING:
            raise ValueError(f"max_lying must be an integer 1..{MAX_LYING}")
        if len(self.surfaces) >= LIMITS["surfaces"]:
            raise ValueError(f"more than {LIMITS['surfaces']} surfaces")
        if layer is None and isinstance(mask, Opaque):
            layer = mask.layer
        if layer is not None and layer not in self.layers:
            raise ValueError("surface: layer is not a layer of this scene")
        if isinstance(mask, Opaque) and layer is not mask.layer and (layer.sw, layer.sh) != (mask.layer.sw, mask.layer.sh):
            raise ValueError("surface: Opaque's layer has another sheet than `layer`")
        geo = layer if layer is not None else Layer(self, "", 0)      # a default layer: the canvas
        flags = self._sheet_flags(mask, geo)
        if not any(flags):
            raise ValueError("surface mask selects no cells")
        bits = bytearray((len(flags) + 7) // 8)
        for i, b in enumerate(flags):
            if b:
                bits[i >> 3] |= 1 << (i & 7)
        rec = struct.pack("<H", max_lying) + bytes(bits)
        if (geo.sw, geo.sh) != (self.cw, self.ch):
            # trailing sheet size; a record as long as a canvas-sized one would read as one
            if len(rec) == 2 + (self.cw * self.ch + 7) // 8 - 4:
                raise ValueError(f"surface: a {geo.sw} x {geo.sh} sheet gives a record as long as a canvas surface's "
                                 "(the reader could not tell them apart): make the sheet a little larger")
            rec += struct.pack("<HH", geo.sw, geo.sh)
        sf = Surface(len(self.surfaces), max_lying, (geo.sw, geo.sh))
        self.surfaces.append(rec)
        return sf

    def warmup(self, ms, step_ms=DEFAULT_WARMUP_STEP_MS):
        """Before the first frame the core steps the whole scene `ms` ms, in steps of `step_ms` (default 250: a scene
        loads in a fraction of a second on the board; 40 ms steps would take 6x longer) so lying particles, passing
        objects and the like are already in place. The scene clock still starts at 0."""
        if not isinstance(ms, int) or not 0 <= ms <= MAX_WARMUP_MS:
            raise ValueError(f"warmup_ms: an integer 0..{MAX_WARMUP_MS}")
        if not isinstance(step_ms, int) or not 1 <= step_ms <= MAX_WARMUP_STEP_MS:
            raise ValueError(f"warmup step_ms: an integer 1..{MAX_WARMUP_STEP_MS}")
        self.warmup_ms = ms
        self.warmup_step_ms = step_ms

    def particles(self, colours, planes, rate, velocity=20, drift=0, wobble=0, life=0, area="canvas", attach=None,
                  lie_ms=Range(5000, 10000), melt_ms=600, max_alive=32, relaunch=None,
                  blend="normal", motion="smooth", when=None, fade_in_ms=0, relaunch_velocity=None, axis="y"):
        """A particle source: one mechanism for snow, rain, petals, leaves, sparks, bubbles and smoke.
        rate: particles per second (number or ByValue, so the weather sets the density). velocity: px/s along y
        (positive = down; a Range is drawn per particle; a source with a negative velocity spawns on the bottom
        row). drift: px/s along x (a number or ByValue('wind', ...), applies to flying particles at once).
        wobble: amplitude px of a side-to-side sway (each particle its own phase, period 1.5..2.5 s). life: ms
        (Range allowed; 0 = until it lands or leaves the canvas; a limited life fades out over its last quarter).
        colours: [(r, g, b[, a])], 1..8, each particle picks one at spawn. planes: [Plane(...)], 1..8 depth planes
        (a particle belongs to one, drawn on its layer). area: 'canvas' (default: the whole canvas width incl.
        the margin, on the top row) or a Rect (visible coordinates); attach=(obj, dx, dy): particles start at the
        object's live instances (the offset is mirrored with a mirrored parent), none while it has none, and the
        ones already flying finish their life. A particle of a plane with a surface lands on the first free
        surface cell it reaches while moving down (a cell that is already taken absorbs it: it never passes through
        a surface); it lies lie_ms (Range, drawn per particle), then melts on its own over melt_ms. relaunch=(value or variable name, threshold): while the value is above the
        threshold each lying particle of this source takes off again with a chance per second of (value -
        threshold) / 4, with a fresh velocity (relaunch_velocity, px/s along y, Range allowed; default: `velocity`,
        a negative one blows them up) and the drift of the moment. fade_in_ms: a new particle (not a relaunched one)
        ramps from 0 to full over this long (Range: drawn per particle; 0 = at once). max_alive: flying particles of this
        source at once (1..64). blend: normal or light. motion: smooth (bilinear) or snap (whole cells). when:
        spawns only while it holds. axis: 'y' (the default: velocity along y, drift along x, spawning on the top / bottom
        edge) or 'x' (velocity along x, positive = right, drift along y, spawning on the left edge, or the right one
        for a negative velocity; the wobble is across the motion and particles land on a surface sideways).
        A particle lives in the sheet of its plane's layer: area='canvas' is the window of that sheet under the
        picture at the spawn, a Rect is in visible coordinates of the sheet at rest."""
        if axis not in ("x", "y"):
            raise ValueError(f"particles: axis is 'x' or 'y', got {axis!r}")
        if len(self.psrcs) >= LIMITS["psrcs"]:
            raise ValueError(f"more than {LIMITS['psrcs']} particle sources")
        if not planes or len(planes) > MAX_PLANES or not all(isinstance(pl, Plane) for pl in planes):
            raise ValueError(f"planes: 1..{MAX_PLANES} Plane objects")
        colours = list(colours)
        if not 1 <= len(colours) <= MAX_PART_COLOURS:
            raise ValueError(f"colours: 1..{MAX_PART_COLOURS}")
        if not isinstance(max_alive, int) or not 1 <= max_alive <= MAX_PART_ALIVE:
            raise ValueError(f"max_alive 1..{MAX_PART_ALIVE}")
        if blend not in ("normal", "light") or motion not in ("smooth", "snap"):
            raise ValueError("blend: normal or light; motion: smooth or snap")
        melt_ms = _u16(melt_ms, "melt_ms")
        for p in (rate, drift, wobble):
            self._check_param(p)
        for p in (velocity, life, lie_ms, fade_in_ms) + (() if relaunch_velocity is None else (relaunch_velocity,)):
            self._check_param(p, True)
        if isinstance(fade_in_ms, (int, float)) and fade_in_ms < 0 or isinstance(fade_in_ms, Range) and fade_in_ms.lo < 0:
            raise ValueError("fade_in_ms: not negative")
        cond = self._cond(when)
        m = self.margin
        akind, follow, dx, dy, rect = 0, 0xFF, 0, 0, (0, 0, 0, 0)
        if attach is not None:
            if not (isinstance(attach, tuple) and len(attach) == 3 and isinstance(attach[0], Obj)):
                raise ValueError("attach=(object, dx, dy)")
            if area != "canvas":
                raise ValueError("a source takes an area or attach, not both")
            akind, follow, dx, dy = 2, attach[0].index, _q8(attach[1]), _q8(attach[2])
        elif isinstance(area, Rect):
            geo = {(pl.layer.sw, pl.layer.sh, pl.layer.ox, pl.layer.oy) for pl in planes if isinstance(pl.layer, Layer)}
            if len(geo) > 1:
                raise ValueError("area Rect: all planes need layers with the same sheet (size and place)")
            lay = planes[0].layer
            if lay not in self.layers:
                raise ValueError("Plane: a layer of this scene")
            x, y = lay.sheet_xy(area.x, area.y)
            if x < 0 or y < 0 or x + area.w > lay.sw or y + area.h > lay.sh:
                raise ValueError("area Rect is outside the " + ("canvas" if lay.canvas_sheet else "layer's sheet"))
            akind, rect = 1, (x, y, area.w, area.h)
        elif area != "canvas":
            raise ValueError("area: 'canvas' or a Rect")
        rvi, rthr = 0xFF, 0
        if relaunch is not None:
            if not (isinstance(relaunch, tuple) and len(relaunch) == 2 and isinstance(relaunch[0], str)
                    and isinstance(relaunch[1], (int, float))):
                raise ValueError("relaunch=(value name, threshold)")
            vn = [n for n, _ in self._vars]
            rvi, rthr = (0x80 + vn.index(relaunch[0]) if relaunch[0] in vn else self._val(relaunch[0])), _q8(relaunch[1])
        total = sum(pl.share for pl in planes)
        recs = b""
        for pl in planes:
            if pl.layer not in self.layers:
                raise ValueError("Plane: a layer of this scene")
            if pl.surface is not None and not isinstance(pl.surface, Surface):
                raise ValueError("Plane: surface made by Scene.surface()")
            if pl.surface is not None and pl.surface.sheet != (pl.layer.sw, pl.layer.sh):
                raise ValueError(f"Plane: its layer's {pl.layer.sw} x {pl.layer.sh} sheet differs from its surface's "
                                 f"{pl.surface.sheet[0]} x {pl.surface.sheet[1]} (Scene.surface(..., layer=))")
            self._dyn.add(self.layers.index(pl.layer))
            recs += struct.pack("<BHBBiii", self.layers.index(pl.layer), max(1, round(pl.share / total * 65535)),
                                0xFF if pl.surface is None else pl.surface.index, 1 if pl.land == "scatter" else 0,
                                _q8(pl.size), _q8(pl.speed), _q8(pl.bright))
        head = struct.pack("<BBBBBHiiHHHHHBiB", akind, BLENDS[blend], 0 if motion == "smooth" else 1, max_alive, follow, cond, dx, dy, *rect, melt_ms, rvi, rthr,
                           len(colours))
        self.psrcs.append(head + b"".join(_rgba(c) for c in colours) + b"".join(
            self._param(p) for p in (rate, velocity, drift, wobble, life, lie_ms)) + bytes([len(planes)]) + recs
            + self._param(fade_in_ms) + (b"" if relaunch_velocity is None else self._param(relaunch_velocity))
            + (b"\x01" if axis == "x" else b""))

    def clip(self, frames, frame_ms, layer, when=None, every=None, loop=False):
        """Frame clip, the fallback for what objects and particles cannot express: `frames` is a list of RGBA
        images (each the layer's sheet, or for a default layer the visible w*h or the whole canvas with margin, like
        Layer.state) laid over `layer` (through its offset)
        (above its states, objects and particles), one every `frame_ms` ms. Stored delta-coded and zlib-packed;
        the core unpacks a clip only while it plays. Plays while `when` holds (it stops at once when the condition
        ends); the play starts when the condition begins (every=None, loop=False: once; loop=True: again and again
        while it holds) or, with `every` (a number or Range in ms, drawn anew each time), once after each interval
        counted while the condition holds. loop with every is refused. One clip plays at a time (one buffer)."""
        if layer not in self.layers:
            raise ValueError("clip: layer is not a layer of this scene")
        frames = [list(f) for f in frames]
        if not frames or len(frames) > 0xFFFF:
            raise ValueError("clip: frames is a non-empty list (at most 65535)")
        if not isinstance(frame_ms, int) or isinstance(frame_ms, bool) or not 1 <= frame_ms <= 0xFFFF:
            raise ValueError("clip: frame_ms is an integer 1..65535")
        if loop and every is not None:
            raise ValueError("clip: loop plays continuously; with every= the clip plays once per interval (loop=False)")
        if len(self.clips) >= MAX_CLIPS:
            raise ValueError(f"more than {MAX_CLIPS} clips")
        if every is None:
            lo = hi = 0
            mode = 0 if loop else 1
        else:
            ev = Range(every, every) if isinstance(every, (int, float)) and not isinstance(every, bool) else every
            if not isinstance(ev, Range) or ev.lo < 0 or round(ev.hi) > MAX_EVENT_MS:
                raise ValueError(f"clip: every is a number or Range of ms, 0..{MAX_EVENT_MS}")
            lo, hi, mode = round(ev.lo), round(ev.hi), 2
        cond = self._cond(when)
        data = bytearray()
        prev = bytes(layer.sw * layer.sh * 4)
        for f in frames:
            sheet = [(0, 0, 0, 0) if p is None else p for p in layer._pixels(f, "a clip frame")]
            cur = b"".join(_rgba(px) for px in sheet)
            data += bytes((a - b) & 255 for a, b in zip(cur, prev))
            prev = cur
        if len(data) > MAX_CLIP_BYTES:
            raise ValueError(f"clip: {len(data)} bytes unpacked exceeds the 1 MiB limit")
        z = zlib.compress(bytes(data), 9)
        if len(z) > MAX_RECORD - 20:
            raise ValueError(f"clip: {len(z)} bytes packed, a CLIP record holds {MAX_RECORD - 20}: fewer or simpler frames")
        self._dyn.add(self.layers.index(layer))
        self.clips.append(struct.pack("<BHBIIHHI", self.layers.index(layer), cond, mode, lo, hi, frame_ms, len(frames),
                                      len(data)) + z)

    # --- values and conditions -------------------------------------------------------------------

    def var(self, name, rest=0):
        """Declare a scene variable with a resting value. Events raise and lower it (event()); params read it
        with ByVar. Its name must not be a value name used by the scene (conditions, ByValue, relaunch)."""
        if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z_][\w-]*", name) or len(name) >= LIT_LEN:
            raise ValueError(f"variable name {name!r}")
        if not isinstance(rest, (int, float)) or isinstance(rest, bool):
            raise ValueError("variable rest: a number")
        if name in self._vals:
            raise ValueError(f"variable {name!r} has the name of a value used in the scene")
        if any(n == name for n, _ in self._vars):
            raise ValueError(f"variable {name!r} declared twice")
        if len(self._vars) >= MAX_VARS:
            raise ValueError(f"more than {MAX_VARS} variables")
        self._vars.append((name, _q8(rest)))

    def event(self, every_ms, var, to, rise_ms, hold, fall_ms, when=None, chance=1.0, after_end=False, group=None,
              weight=1, in_turn=False, no_repeat=0):
        """Every `every_ms` ms (Range or number, drawn anew each time) while `when` holds: raise variable
        `var` to `to` over rise_ms, hold it for `hold` ms (Range or number), then lower it back over fall_ms.
        An event never overlaps itself: a firing that is due while the last is still falling waits for it. Several
        events may drive one variable: its value is the highest of its rest and all their contributions (so `to`
        is at least the rest). chance (0..1): each scheduled firing happens with this probability.
        after_end: the interval counts from the end of a firing, not its start (the pause you see is every_ms).
        group (a name): the events of a group share one schedule, the first one's (every_ms, chance, after_end and
        `when` gate it; the later ones pass every_ms=None): one firing at a time, each picking one member whose own
        `when` holds, `weight` (1..255) times per round of the group's weights. in_turn (on the group's first event):
        the members fire strictly in the order they were added instead, skipping one whose `when` fails (a story:
        land, walk, take off). no_repeat (on the group's first event, 0..2): a pick never repeats any of the last that
        many members while another one may fire (news clips: never one of the last two)."""
        if in_turn and (group is None or group in self._egroups):
            raise ValueError("event: in_turn goes on the first event of a group")
        if no_repeat not in (0, 1, 2) or (no_repeat and (group is None or group in self._egroups)):
            raise ValueError("event: no_repeat (0..2) goes on the first event of a group")
        if group is not None:
            if not isinstance(group, str):
                raise ValueError("event: group is a name")
            first = group not in self._egroups
            if first and len(self._egroups) >= 255:
                raise ValueError("event: at most 255 groups")
            if first:
                self._egroups.append(group)
            elif every_ms is not None or chance != 1.0 or after_end:
                raise ValueError(f"event: group {group!r} runs on its first event's schedule: pass every_ms=None "
                                 "(and no chance / after_end) for the others")
            if not first:
                every_ms = 0
        if every_ms is None:
            raise ValueError("event: every_ms is needed (None only for a later member of a group)")
        if not isinstance(weight, int) or isinstance(weight, bool) or not 1 <= weight <= 255:
            raise ValueError("event: weight 1..255")
        names = [n for n, _ in self._vars]
        if var not in names:
            raise ValueError(f"event: variable {var!r} is not declared (Scene.var)")
        if len(self._events) >= MAX_EVENTS:
            raise ValueError(f"more than {MAX_EVENTS} events")
        if not isinstance(to, (int, float)) or isinstance(to, bool) or _q8(to) < self._vars[names.index(var)][1]:
            raise ValueError("event: `to` is a number not below the variable's rest")
        ev = Range(every_ms, every_ms) if isinstance(every_ms, (int, float)) and not isinstance(every_ms, bool) else every_ms
        hd = Range(hold, hold) if isinstance(hold, (int, float)) and not isinstance(hold, bool) else hold
        if not isinstance(ev, Range) or not isinstance(hd, Range) or ev.lo < 0 or hd.lo < 0:
            raise ValueError("event: every_ms and hold are non-negative numbers or Range")
        if not isinstance(chance, (int, float)) or isinstance(chance, bool) or not 0 <= chance <= 1:
            raise ValueError("event: chance 0..1")
        ms = [round(ev.lo), round(ev.hi), int(rise_ms), round(hd.lo), round(hd.hi), int(fall_ms)]
        if any(not 0 <= x <= MAX_EVENT_MS for x in ms):
            raise ValueError("event: durations 0..86400000 ms")
        cond = self._cond(when)
        rec = struct.pack("<HBi6II", cond, names.index(var), _q8(to), *ms, round(chance * 65536))
        if after_end or group is not None or weight != 1 or in_turn or no_repeat:
            rec += struct.pack("<BBH", int(bool(after_end)) | int(bool(in_turn)) << 1 | no_repeat << 2,
                               0xFF if group is None else self._egroups.index(group),
                               weight)
        self._events.append(rec)

    def _val(self, name):
        if any(n == name for n, _ in self._vars):
            raise ValueError(f"{name!r} is a variable, not a value (a name is one or the other)")
        if name not in self._vals:
            if len(name.encode()) > KEY_LEN:
                raise ValueError(f"value name {name!r}: at most {KEY_LEN} bytes (the board takes no longer key)")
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
            vn = [n for n, _ in self._vars]
            if key in vn:          # a declared variable: 0x80 + its index; numeric literals and the bare name only
                if op == "=":
                    raise ValueError(f"when - '{text}': {key!r} is a variable, compare it with < > <= >= "
                                     f"(or the bare name: not 0)")
                ref = 0x80 + vn.index(key)
            else:
                ref = self._val(key)
            self._lit_recs.append(bytes([_OPS.get(op, 0), ref]) + rhs.encode())
            self._lits.append(text)
        return self._lits.index(text)

    def _cond(self, when):
        """Condition string -> id in the COND table (None = always = 0xFFFF). Identical ones are shared."""
        if when is None:
            return NO_COND
        rec = b""
        alts = parse_when(when)
        for st, cl in alts:
            rec += struct.pack("<II", _bits(self._lit(n) for n in st), _bits(self._lit(n) for n in cl))
        rec = bytes([len(alts)]) + rec
        if rec not in self._conds:
            if len(self._conds) >= LIMITS["conds"]:
                raise ValueError(f"more than {LIMITS['conds']} distinct conditions")
            self._conds.append(rec)
        return self._conds.index(rec)

    def _check_param(self, p, allow_range=False):
        if isinstance(p, ByValue):
            self._val(p.key)
        elif isinstance(p, ByVar):
            if all(n != p.var for n, _ in self._vars):
                raise ValueError(f"ByVar: variable {p.var!r} is not declared (Scene.var)")
        elif isinstance(p, Range):
            if not allow_range:
                raise ValueError("a Range is only for modifier parameters (it is drawn per pixel)")
        elif not isinstance(p, (int, float)) or isinstance(p, bool):
            raise ValueError(f"param must be a number, ByValue or ByVar, got {p!r}")

    def _target(self, t, layer):
        """Modifier target (visible coordinates of the layer's sheet at rest) -> bytes: u8 0 list (u16 n, n x (u16 x,
        u16 y)), 1 rect (u16 x, y, w, h), 2 mask (bitset over the sheet, LSB first). Sheet coordinates."""
        m = self.margin

        def cv(x, y):
            cx, cy = layer.sheet_xy(int(x), int(y))
            if not (0 <= cx < layer.sw and 0 <= cy < layer.sh):
                if layer.canvas_sheet:
                    raise ValueError(f"pixel ({x}, {y}) is outside the canvas: visible x {-m}..{self.w + m - 1}, "
                                     f"y {-m}..{self.h + m - 1}")
                x0, y0 = layer.ox - m, layer.oy - m
                raise ValueError(f"pixel ({x}, {y}) is outside the layer's sheet: visible x {x0}..{x0 + layer.sw - 1}, "
                                 f"y {y0}..{y0 + layer.sh - 1} at rest")
            return cx, cy
        if isinstance(t, Rect):
            x0, y0 = cv(t.x, t.y)
            cv(t.x + t.w - 1, t.y + t.h - 1)
            return struct.pack("<BHHHH", 1, x0, y0, t.w, t.h)
        if isinstance(t, Mask):
            full = [f is not None and bool(f) for f in layer._mask(t.flags)]
            if not any(full):
                raise ValueError("mask selects no pixels")
            bits = bytearray((len(full) + 7) // 8)
            for i, b in enumerate(full):
                if b:
                    bits[i >> 3] |= 1 << (i & 7)
            return b"\x02" + bytes(bits)
        if isinstance(t, tuple) and len(t) == 2 and all(isinstance(v, int) for v in t):
            t = [t]
        pts = [cv(*p) for p in t]
        if not pts:
            raise ValueError("modifier names no pixels")
        if len(pts) > 0xFFFF:
            raise ValueError("a pixel list has more than 65535 pixels: use a Rect or a Mask")
        return b"\x00" + struct.pack("<H", len(pts)) + b"".join(struct.pack("<HH", x, y) for x, y in pts)

    def _param(self, p):
        if isinstance(p, Range):
            return b"\x02" + struct.pack("<ii", _q8(p.lo), _q8(p.hi))
        if isinstance(p, ByVar):
            return bytes([3, [n for n, _ in self._vars].index(p.var)]) + struct.pack("<ii", _q8(p.scale), _q8(p.offset))
        if isinstance(p, ByValue):
            if p.fade_ms:
                self._fades += 1
                if self._fades > MAX_FADES:
                    raise ValueError(f"more than {MAX_FADES} ByValue params with fade_ms")
            self._points += len(p.points)
            if self._points > LIMITS["points"]:
                raise ValueError(f"more than {LIMITS['points']} ByValue points over all params")
            out = (bytes([4]) + struct.pack("<H", p.fade_ms) if p.fade_ms else b"\x01") + \
                bytes([self._val(p.key), 1 if p.str else 0, len(p.points)])
            for k, v in p.points:
                out += (bytes([len(k.encode())]) + k.encode() if p.str else struct.pack("<i", _q8(k))) \
                    + struct.pack("<i", _q8(v))
            return out
        return b"\x00" + struct.pack("<i", _q8(p))

    def write(self, path):
        """Write the file, return its bytes."""
        layr = maps = fx = b""
        # the params encoded here (layers, brightness, groups) count on top of those encoded while the scene was
        # built (modifiers, objects, particles): the core caps them all together; restored after, so a second
        # write counts the same
        built = (self._fades, self._points)
        try:
            return self._write(path)
        finally:
            self._fades, self._points = built

    def _write(self, path):
        layr = maps = fx = b""
        for i, layer in enumerate(self.layers):
            layr += self._record(1, struct.pack("<hHH", layer.z, layer.cond, layer.fade_ms) + self._param(layer.dy) + (
                self._param(layer.dx) + struct.pack("<HHhh", layer.sw, layer.sh, layer.ox, layer.oy)
                if layer._sheet_fields() else b""))
            for cond, fade, rgba in layer.states:
                maps += self._record(1, struct.pack("<BHH", i, cond, fade) + rgba)
        for z, cond, fade, rgba in self.tints:
            fx += self._record(1, struct.pack("<hHH", z, cond, fade) + rgba)
        for p in self.brights:
            fx += self._record(2, self._param(p))
        mods = b"".join(self._record(kind, payload) for layer in self.layers for kind, payload in layer.mods)
        objs = b"".join(self._record(1, bytes([len(sp.frames)]) + struct.pack("<HBB", sp.phase_ms, sp.w, sp.h)
                                     + b"".join(sp.frames)) for sp in self.sprites)
        objs += b"".join(self._record(2, self._param(mx) + (b"" if isinstance(mn, (int, float)) and mn == 0
                                                             else self._param(mn))) for _, mx, mn in self.groups)
        objs += b"".join(self._record(3, o) for o in self.objs) + b"".join(self._record(4, l) for l in self.lines)
        part = b"".join(self._record(1, sf) for sf in self.surfaces) + b"".join(self._record(2, ps) for ps in self.psrcs)
        evnt = b"".join(self._record(1, struct.pack("<i", r) + n.encode()) for n, r in self._vars) + \
            b"".join(self._record(2, e) for e in self._events)
        scen = (self._record(1, struct.pack("<I", self.warmup_ms)) + self._record(2, struct.pack("<H", self.warmup_step_ms))
                if self.warmup_ms else b"")
        clip = b"".join(self._record(1, c) for c in self.clips)
        # values and conditions were registered while the scene was built; params may add more
        vals = b"".join(self._record(1, v.encode()) for v in self._vals)
        cond = b"".join(self._record(1, r) for r in self._lit_recs) + b"".join(self._record(2, c) for c in self._conds)
        body = b"".join(self._section(t, d) for t, d in
                        ((TAG_VALS, vals), (TAG_COND, cond), (TAG_LAYR, layr), (TAG_MAPS, maps), (TAG_FX, fx), (TAG_MODS, mods), (TAG_OBJS, objs),
                         (TAG_PART, part), (TAG_SCEN, scen), (TAG_EVNT, evnt), (TAG_CLIP, clip)) if d)
        if len(body) > MAX_RAW:
            raise ValueError(f"scene body {len(body)} bytes exceeds the 1 MiB limit")
        head = b"LPS2" + struct.pack("<HBBIIB3x", 2, self.w, self.h, self.seed, len(body), self.margin)
        data = head + zlib.compress(body, 9)
        Path(path).write_bytes(data)
        return data

    # --- lint and cost -----------------------------------------------------------------------------------

    @staticmethod
    def _state_px(rgba, w, h):
        """sheet bytes (w x h) -> list of (r, g, b, a) rows"""
        return [[tuple(rgba[4 * (y * w + x):4 * (y * w + x) + 4]) for x in range(w)] for y in range(h)]

    @staticmethod
    def _sheet_path(layer):
        """the core composes the layer through its sheet buffer (docs/format.md, LAYR: Cost)"""
        still = isinstance(layer.dy, (int, float)) and layer.dy == 0
        mods = any(k != MOD_GLOW for k, _ in layer.mods)
        return layer._sheet_fields() or (mods and (not still or layer.sway_y))

    def lint(self):
        """Style warnings from docs/drawing.md: a list of (code, message, where). Codes: white (all channels >= 250,
        opaque, in a map state or sprite), dark (a fully opaque visible map pixel with max channel < 40), halfpixel (a
        static detail on a line between two columns or rows: two neighbouring half-transparent pixels of one colour, at
        least two long, with nothing beside them), partpool (a particle source with max_alive > 64), objpool (an object
        with more than 16 instances)."""
        out, m = [], self.margin
        for layer in self.layers:
            # a default layer: the visible picture; a sheet: all of it (any part may scroll into view), reported in
            # visible coordinates of the sheet at rest
            if layer.canvas_sheet:
                x0, y0, xs, ys = m, m, range(self.w), range(self.h)
            else:
                x0, y0 = 0, 0
                xs, ys = range(layer.ox - m, layer.ox - m + layer.sw), range(layer.oy - m, layer.oy - m + layer.sh)
            for si, (_, _, rgba) in enumerate(layer.states):
                where = f"layer {layer.name!r} state {si}"
                grid = self._state_px(rgba, layer.sw, layer.sh)
                white = dark = None
                nw = nd = 0
                for yi, y in enumerate(ys):
                    for xi, x in enumerate(xs):
                        r, g, b, a = grid[yi + y0][xi + x0]
                        if a == 255 and min(r, g, b) >= LINT_WHITE_MIN:
                            nw += 1
                            white = white or (x, y)
                        if a == 255 and max(r, g, b) < LINT_DARK_MAX:
                            nd += 1
                            dark = dark or (x, y)
                if nw:
                    out.append(("white", f"{nw} pure white pixel(s) (bluish and the brightest: use a warm tone), first at {white}", where))
                if nd:
                    out.append(("dark", f"{nd} opaque pixel(s) with max channel < {LINT_DARK_MAX} (every LED a little lit), first at {dark}", where))
                for (x, y, axis) in () if layer.veil else self._half_lines(grid, layer):
                    kind = "columns" if axis == "v" else "rows"
                    out.append(("halfpixel", f"a line between two {kind} at ({x}, {y}): it splits 50/50 and fades; use whole pixels", where))
        for si, sp in enumerate(self.sprites):
            for fi, fr in enumerate(sp.frames):
                for i in range(0, len(fr), 4):
                    r, g, b, a = fr[i:i + 4]
                    if a == 255 and min(r, g, b) >= LINT_WHITE_MIN:
                        out.append(("white", "pure white pixel (bluish and the brightest: use a warm tone)", f"sprite {si} phase {fi}"))
                        break
        for i, ps in enumerate(self.psrcs):
            if ps[3] > LINT_PART_ALIVE:
                out.append(("partpool", f"max_alive {ps[3]} > {LINT_PART_ALIVE} is more than looks useful", f"particle source {i}"))
        for i, o in enumerate(self.objs):
            if o[9] > LINT_OBJ_ALIVE:
                out.append(("objpool", f"max_alive {o[9]} > {LINT_OBJ_ALIVE} instances is more than looks useful", f"object {i}"))
        return out

    def _half_lines(self, grid, layer):
        """(x, y, 'v'|'h') of the first pixel of each half-pixel line run (visible coordinates of the sheet at rest)"""
        W, H = layer.sw, layer.sh
        def half(p):
            return 96 <= p[3] <= 160

        def same(p, q):
            return all(abs(p[i] - q[i]) <= 24 for i in range(3))

        def empty(x, y):
            return not (0 <= x < W and 0 <= y < H) or grid[y][x][3] < 48
        found = []
        for axis in ("v", "h"):
            n_main, n_cross = (W, H) if axis == "v" else (H, W)
            for main in range(n_main - 1):
                run = 0
                for cross in range(n_cross + 1):
                    x, y = (main, cross) if axis == "v" else (cross, main)
                    x2, y2 = (x + 1, y) if axis == "v" else (x, y + 1)
                    ok = cross < n_cross and half(grid[y][x]) and half(grid[y2][x2]) and same(grid[y][x], grid[y2][x2])
                    if ok:
                        bx, by = (x - 1, y) if axis == "v" else (x, y - 1)
                        ax, ay = (x2 + 1, y2) if axis == "v" else (x2, y2 + 1)
                        ok = empty(bx, by) and empty(ax, ay)
                    if ok:
                        run += 1
                    else:
                        if run >= 2:
                            sx, sy = (main, cross - run) if axis == "v" else (cross - run, main)
                            found.append((sx + layer.ox - self.margin, sy + layer.oy - self.margin, axis))
                        run = 0
        return found

    def cost(self, crosstalk=False):
        """Estimated microseconds per frame on the board, from the per-feature table COST_US (calibrated on the board in
        Task 13a): a fixed frame cost, visible pixels x layers composed (plus the buffered sheet rows of a layer composed through
        the sheet buffer), dynamic layers, modifier pixels, object instance pixels (max_alive
        x sprite size), particles (max_alive of every source), crosstalk passes (when on)."""
        c, t = self.w * self.h, COST_US
        us = t["frame"] + c * len(self.layers) * t["pixel_layer"]
        dyn = {self.layers.index(l) for l in self.layers if l.mods} | {o[1] for o in self.objs} | self._dyn
        for ps in self.psrcs:
            us += ps[3] * t["particle"]
        for i, o in enumerate(self.objs):
            sp = self.sprites[o[0]]
            us += o[9] * sp.w * sp.h * t["obj_pixel"]
        for layer in self.layers:
            for _, payload in layer.mods:
                us += self._target_pixels(payload[1:]) * t["mod_pixel"]
        us += len(dyn) * t["dynamic_layer"]
        for layer in self.layers:      # a sheet-path layer also mixes the sheet rows under the window into its buffer
            if self._sheet_path(layer):
                cols = min(layer.sw, self.cw + 1 + 2 * layer.xpad)     # the window's columns plus the sway pad
                us += cols * min(layer.sh, self.ch + 1) * t["pixel_layer"]
        if crosstalk:
            us += c * XT_PASSES * t["xt_pass"]
        return us

    @staticmethod
    def _target_pixels(b):
        if b[0] == 0:
            return struct.unpack_from("<H", b, 1)[0]
        if b[0] == 1:
            return struct.unpack_from("<HHHH", b, 1)[2] * struct.unpack_from("<HHHH", b, 1)[3]
        return sum(bin(v).count("1") for v in b[1:])

    @staticmethod
    def _section(tag, payload):
        return bytes([tag]) + len(payload).to_bytes(3, "little") + payload

    @staticmethod
    def _record(kind, payload):
        if len(payload) > MAX_RECORD:
            raise ValueError(f"record of {len(payload)} bytes exceeds 65535 (u16 length): canvas too big")
        return bytes([kind]) + struct.pack("<H", len(payload)) + payload


def main(scene, file):
    """`python3 generators/<WxH>/<name>.py`: write the scene where tools/scenes.py build puts it"""
    file = Path(file).resolve()
    out = file.parents[2] / ".build" / "scenes" / file.parent.name / (file.stem + ".lps")
    out.parent.mkdir(parents=True, exist_ok=True)
    scene().write(out)
    print(out)
