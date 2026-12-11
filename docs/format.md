# LPS2 scene format

Reference for what exists now. Writer: `tools/lib/scene.py`. Reader: `firmware/components/lp_core/`
(portable C++17; host simulator `tools/lpsim/`). All integers little-endian.

## File = header + zlib body

### Header (20 bytes)

| off | size | field |
|---|---|---|
| 0 | 4 | magic `LPS2` |
| 4 | 2 | version (2) |
| 6 | 1 | w (visible LED columns, 1..255) |
| 7 | 1 | h (1..255) |
| 8 | 4 | seed |
| 12 | 4 | raw_size: bytes of the inflated body. Max 1 MiB (1048576): a larger value is refused with an error |
| 16 | 1 | margin m (default 2, at most 8): the core composes on (w+2m) x (h+2m), the frame is the middle w x h |
| 17 | 3 | reserved, 0 |

Body = zlib stream (RFC 1950) of sections, starting at offset 20. The core inflates through a
pluggable function (host: zlib, firmware: ROM tinfl).

Errors (lpsim exit 2): bad magic, file shorter than the header, version other than 2, zero w/h,
raw_size over 1 MiB, corrupt zlib body, margin over 8, a canvas (w+2m) x (h+2m) over 16382 pixels.

### Limits

A file over one of these is refused with an error (lpsim exit 2) before the player allocates anything for
it; `scene.py` refuses to write it (`scene.LIMITS`). They bound what a file, even a hostile one, can make the
player allocate or loop over.

| what | at most |
|---|---|
| margin | 8 |
| canvas (w+2m) x (h+2m), a layer's sheet sw x sh | 16382 pixels (what one MAPS record holds) |
| layers (LAYR) | 64 |
| map states per layer | 8 |
| tints / brightness records (FX) | 64 / 16 |
| modifiers (MODS) | 64; each target at most its layer's sheet, **65536 targeted pixels over all modifiers** |
| sprites / groups / objects / lines (OBJS) | 128 / 32 / 128 / 64 |
| particle sources / surfaces (PART) | 32 / 16 |
| values / literals / variables / events / clips | 64 / 32 / 32 / 64 / 16 |
| conditions (COND kind 2) | 1024 |
| ByValue points over all params | 4096 |
| ByValue params with `fade_ms` | 64 |
| a clip's zlib stream | 65515 bytes (what one CLIP record holds) |

Line anchors are clamped, not refused: a fixed anchor to its layer's sheet (the canvas for a default layer) plus 16
pixels around it, an object offset to the canvas size plus 16 either way (`scene.py` refuses anchors past that); when
drawn, a line with an end beyond a canvas-sized band around the canvas (an object far out on its path, a long
line on a wide sheet) is clipped to the window, one pixel around the canvas, keeping its slope; a line within the
band is drawn whole (Bresenham, the off-canvas pixels skipped).

**Memory.** `Player::needed(scene)` gives, for a parsed scene and without allocating it, the exact bytes the
load and the first render allocate (value table, layer state, the static-run buffers, row scratch, modifier
state, object / particle / surface pools, event and clip state, the clip buffer, crosstalk scratch, the
canvas and the frame) and the largest single block. The firmware compares it with the free PSRAM before
loading (`not enough memory: ...`); `lpsim scene.lps --needed` prints it (and the measured figure).

## Sections

`u8 tag, u24 length, payload`. Unknown tag: skipped and counted in `warnings()` (`"warnings"` in the lpsim trace). A trailing partial section header
(1..3 bytes left at the end of the body) is an error, as is a section that overruns the body.

| tag | name | state |
|---|---|---|
| 1 | `VALS` | value names |
| 2 | `COND` | literals and conditions |
| 3 | `LAYR` | layers |
| 4 | `MAPS` | pixel maps |
| 5 | `FX` | tints, scene brightness |
| 6 | `MODS` | pixel modifiers |
| 7 | `OBJS` | sprites, groups, objects, lines |
| 8 | `PART` | surfaces, particle sources |
| 9 | `SCEN` | scene parameters (warmup, warmup step) |
| 10 | `EVNT` | variables and events |
| 11 | `CLIP` | frame clips (fallback) |

`scene.py` writes the non-empty ones in the order VALS, COND, LAYR, MAPS, FX, MODS, OBJS, PART, SCEN, EVNT, CLIP (each needs the earlier
ones: a reader may rely on this order).

## Values and conditions

A *value* is a named key set at runtime (`set_value("season", "winter")`, HA, HTTP). Values are strings;
a numeric string also has a number. The player keeps them in a **fixed table sized at load** from the
`VALS` names: at most 64 names, each value at most 23 characters (a name at most 23 bytes too: the firmware's
flags take no longer key; `scene.py` refuses one). `set_value` allocates nothing. A key
the scene does not name, or a value that is too long, is **ignored and counted** (`ignored_sets()`,
`"ignored"` in the lpsim trace); it does not rebuild anything. `clear_value` unsets a key.

### VALS kind 1: value name

Payload = the name (UTF-8). Index = order of the records; `COND` and params refer to it as `u8`.

### Condition grammar (`when=` strings)

`,` = or, `+` = and, `!` = not; up to 4 alternatives, up to 32 distinct literals per scene. A literal:

| text | true when |
|---|---|
| `key` | value is the string `true` |
| `key=a\|b` | value equals `a` or `b` |
| `key<n`, `key>n`, `key<=n`, `key>=n` | value is a number and the comparison holds (`n` may be fractional, negative) |

A missing value makes every literal false (so `!literal` is true); a non-numeric value makes a
comparison false.

**A literal may name a scene variable** (EVNT, declared with `scene.var` **before** the condition that names it;
otherwise the name is taken for a value and declaring the variable later fails): `flash>0`, `gust>=4.5`, and the
bare name `flash` (true while the variable is not 0). `=` is refused for a variable (`ValueError` in `scene.py`,
a load error in the core). Every site that takes a `when` reads them: layers, map states, tints, objects, particle
sources, clips, events. The core recomputes the literal mask whenever a variable that a literal reads has moved,
right after the events of a step, so layers, objects, particles and clips see the new value in the same step; an
event's own condition sees the variables of the step before. Numbers are parsed locale-free as plain decimals `[-+]digits[.digits]` (at most 9 integer digits; anything else, e.g. `1e3`, is non-numeric) into q8 (value x 256, rounded half away from zero); comparisons and ByValue use only that integer, so resolution is 1/256. `scene.py` has `parse_when()` (checked against
`tests/core/fixtures/when_cases.json`) and rejects bad text with a
`ValueError`.

### COND kind 1: literal (index = order among kind 1 records)

`u8 op, u8 value, rhs text`. `op`: 0 `key` (no rhs), 1 `=` (rhs = `a|b`), 2 `<`, 3 `>`, 4 `<=`, 5 `>=`
(rhs = the number as text). `value`: 0..0x7F a VALS index; 0x80 + n the EVNT variable n (ops 0 and 2..5 only;
op 0 = the variable is not 0; comparisons on its q8). An unknown value or variable index is a load error.

### COND kind 2: condition (id = order among kind 2 records)

`u8 n, n x (u32 set, u32 clr)` with bits over the literal table: an alternative holds when all `set`
literals are true and no `clr` literal is true; the condition holds if any alternative does (`n` = 0:
always). `cond` fields elsewhere are such an id, `0xFFFF` = always. `scene.py` shares identical ones.

### Param (layer `dy` and `dx`, brightness, modifier, group, object and particle parameters)

A number, `ByValue`, `ByVar` or `Range`, 8.8 fixed (value x 256) as `i32`:

- `u8 0, i32 const`
- `u8 2, i32 lo_q8, i32 hi_q8` (`lo <= hi`): `Range(lo, hi)`, a random value drawn at load, once per pixel (once per
  modifier for wave and glow) from the modifier's own stream; allowed only in modifier parameters
  (`scene.py` refuses it in `dy`, `dx` and brightness; the core gives it the midpoint there)
- `u8 1, u8 value, u8 mode, u8 n, points`: mode 0 numeric: `n x (i32 key_q8, i32 result_q8)`, keys
  ascending, linear between them, held at the ends, a missing / non-numeric value takes the first
  point; mode 1 strings: `n x (u8 len, bytes, i32 result_q8)`, exact match, no match (or no value) = 0.

- `u8 4, u16 fade_ms, u8 value, u8 mode, u8 n, points`: the same as kind 1 with a fade. The result follows the
  target of kind 1 but, when the target changes (a value changed), moves from where it is **linearly to the new
  target over `fade_ms`** (a new change in between restarts the move from the current result). The first
  evaluation takes the target at once (no fade at start). `scene.py` writes kind 1 when `fade_ms` is 0.
  At most 64 faded params per scene (the core keeps one slot each, sized at load).
- `u8 3, u8 var, i32 scale_q8, i32 offset_q8`: `ByVar(var, scale, offset)`: `offset + variable * scale` (q8 maths,
  `var` indexes the EVNT variables).

All sites (layer `dy` and `dx`, brightness, modifiers, groups, objects, particle sources) take every kind through the one
evaluator `eval_param`; the cache of static runs is rebuilt while a variable or a fade moves.

`scene.py`: a plain number, `Range(200, 600)`, `ByValue('sun', {0: 10, 1000: 40})`, `ByValue('time', {'day': 1, 'night': -1})`,
`ByValue('weather', {0: 0, 1: 1, 4: 2}, fade_ms=2000)` (numeric keys interpolate between points and are clamped at the ends,
string keys select), `ByVar('wind', scale=10)`.

## Records

Inside a section: `u8 kind, u16 length, payload`. **Forward compatibility:** a record of an unknown kind, in
any section, is skipped and counted in `warnings()`; so is a modifier with an unknown target kind, a line with
an unknown anchor kind (the whole record is skipped) and an object variant of an unknown kind (left out, the
object keeps its other variants). An older player thus loads a newer file and leaves out what it does not
know. The length is u16, so a
record is at most 65535 bytes. A map record is 5 + 4*sw*sh bytes (the layer's sheet), so a sheet and the canvas hold
at most 16382 pixels (about 125x125 with margin 2, 128x128 without); `scene.py` refuses a bigger one.

### LAYR kind 1: layer (one per layer; order = layer index)

`i16 z, u16 cond, u16 fade_ms, param dy [, param dx, u16 sw, u16 sh, i16 ox, i16 oy]` (`cond` 0xFFFF = always;
`fade_ms` and `dy` are optional in the reader: default 1000 and 0; the sheet fields come all or none, a record
with only some of them is an error; so is a record of 5 bytes, a cut `fade_ms`). While `cond` is false the layer is faded out; it fades in/out over `fade_ms`
(0 = at once). Layers compose bottom to top by z, ties by layer index.

**Sheet.** A layer is a sheet of `sw x sh` pixels (default: the canvas, `(w+2m) x (h+2m)`; at least 1 x 1, at most
16382 pixels, what a map record holds) whose top-left pixel sits at canvas `(ox, oy)` (default 0, 0), shifted by
`dx`, `dy` (q8 params, number, `ByValue` or `ByVar`): sheet pixel `(sx, sy)` shows at canvas `(ox + dx + sx,
oy + dy + sy)`. Fractional offsets resample linearly on both axes (bilinear), so a numeric value moves the layer
continuously; a sheet pixel outside the canvas is not drawn, the canvas outside the sheet is transparent. The writer
emits the sheet fields only when one of them differs from the default, so a file without sheets is byte-identical
to an older one.

**Everything of a layer is in its sheet's coordinates** and moves with it: map states, modifier targets (applied on
the sheet before it is resampled; a glow's pixels are translated by the whole-pixel part (floor) of the offset),
objects and their paths and points, the fixed anchors of its lines, particles flying and lying on its planes,
surfaces, clip frames. **What is drawn for a layer (objects, trails, lines, particles) is clipped to the canvas
rectangle its sheet covers now**, `[ox + dx, ox + dx + sw) x [oy + dy, oy + dy + sh)`, a pixel on a fractional edge
by its covered share (blend modes still act on the canvas). So leaving the sheet means leaving sight, also on a sheet
that does not cover the picture: a Hover that is away, a Pass or a particle past the sheet's edge are not seen. A
sheet that covers the whole canvas clips nothing.

**Cost.** `scene.py`'s `cost()` adds, for a layer composed through the sheet buffer, its buffered pixels
(`min(sw, cw + 1 + 2 * pad) x min(sh, ch + 1)` at the per-layer pixel rate); default layers cost as before. `lint()` checks every
pixel of a sheet layer's states (any part may scroll into view), in visible coordinates of the sheet at rest.
A layer whose sheet is the canvas at (0, 0) and does not move sideways is mixed row by row as before (two
taps per state for a fractional `dy`), modifiers included while it does not move at all. Any other layer (a sheet of
another size or place, a `dx`, modifiers on a moving layer, a vertical sway) is mixed through a **sheet buffer** of
`min(sh, ch + 1) x min(sw, cw + 1 + 2 * pad)` premultiplied pixels (32 bytes each, sized at load for the largest such
layer): only the sheet rows and columns the canvas window samples, plus `pad` columns either side (how far a sideways
sway of the layer can bring a pixel in: `ceil(max |amp_px|) + 1`, the bound of a `ByVar` taken from the variable's rest
and its events' `to`; 0 without one), the modifiers applied to them, then every canvas pixel resampled from four of
them. A long strip thus costs its window, not its length.
A static sheet layer (no modifiers, objects, particles or clips) is still cached; the cache reads its `dx` like `dy`
and rebuilds while it moves.

`scene.py`: `layer(name, z=None, when=None, fade_ms=1000, dy=0, dx=0, size=None, at=None)`; `size=(w, h)` the sheet,
`at=(x, y)` its top-left pixel in **visible** coordinates (default `(-m, -m)`, the canvas corner). Everything later
placed on the layer is given in visible coordinates of the sheet at rest (as if `dx = dy = 0`): the writer converts
them to sheet coordinates (`visible + m - ox`). `layer()` without z takes 0, 1, 2... in creation order. Layers are
ordered by z only. At most 64 layers.

### MAPS kind 1: map state (one per state of a layer)

`u8 layer, u16 cond, u16 fade_ms, RGBA8 x sw*sh`, row-major over the layer's sheet (for a default layer the whole
canvas, margin included). Colour is linear LED value, alpha straight 0..255. A layer has at most 8 states. **Map
states**: the first state (in file order) whose `cond` holds is shown, none = the layer is transparent.
A change crossfades over the new state's `fade_ms` (leaving to "none": the fade_ms of the most visible
state). A state's weight moves at 1/fade_ms per ms and the other states shrink to what is left of 1, so
a second change in the middle of a crossfade continues from the current mix, with no jump. At load (first
frame) every layer and state starts at its target: no fade-in at boot.

`Layer.state(pixels, when=None, fade_ms=1000)`: `when` is a condition string.

`Layer.state` takes the sheet (`sw*sh` pixels); for a default layer the whole canvas or only the visible w x h
(margin then transparent).

### FX kind 1: tint

`i16 z, u16 cond, u16 fade_ms, u8 r, g, b, a` (10 bytes). `scene.tint(rgba, when, z, fade_ms)`. A
translucent colour veil that sits at `z` in the stack and acts **only on what is below it** (layers with
a strictly lower z; a layer of equal z is above the tint). Fades in/out over `fade_ms` as `cond`
changes; `a` is the full strength. There are no exception masks.

### FX kind 2: scene brightness

A param (steps). `scene.brightness(param)`; several records add up. Reported per frame as
`Frame.level_shift_q8` = steps x 256 (lpsim trace: `"level"`); it is not smoothed by the core.

### MODS: pixel modifiers

Section tag 6, after LAYR (each record names a layer). Record = `u8 kind, u16 length, payload`;
payload = `u8 layer, target, kind fields`. The record index (file order) feeds the random streams.

**Target** (coordinates of the layer's sheet in the file; for a default layer the canvas): `u8 0, u16 n, n x
(u16 x, u16 y)` a list; `u8 1, u16 x, y, w, h` a rectangle; `u8 2` + a bitset over the whole sheet (`sw*sh` bits,
row-major, bit i = byte i/8, LSB first) a mask. The core resolves every form to a sorted, unique list of sheet
pixels; a pixel outside the sheet, an empty target, an unknown layer or a size mismatch is an error (lpsim exit 2);
an unknown target kind skips the modifier (counted warning). The modifiers act on the sheet before it is resampled to
the canvas, so they move with the layer.
**`scene.py` takes visible coordinates** of the sheet at rest: (0, 0) is the top-left LED, negatives and `x >= w`,
`y >= h` reach into the margin (`-m .. w+m-1`) and beyond on a larger sheet, and are converted when written; outside
the sheet (the canvas for a default layer) is a `ValueError`. Forms: `(x, y)`, a list of them, `Rect(x, y, w, h)`,
`Mask(flags)` (sheet-sized, `sw*sh` flags row-major; for a default layer also the visible w*h).

**Each targeted pixel lives on its own stream** `stream(seed, record index, canvas pixel index)`
(wave and glow: purpose `0xFFFF0000`, one stream per modifier): phase, rhythm and every `Range` draw
come from it, at the first frame after load (or `reseed`; all storage is sized at load, reseeding only refills it), so pixels are never in step and the same seed
gives the same frames. Phases advance by integration, so a `ByValue` period changes the rate without a jump.
Sines come from a 256-entry q15 table (linear interpolation); no float anywhere.

| kind | modifier | fields after the target |
|---|---|---|
| 1 | `flicker` | `u8 mode`; mode 0: `param strength`; mode 1: `u8 n (1..8), n x rgba`; then `param period_ms` |
| 2 | `blink` | `param on_ms, param off_ms, param jitter` |
| 3 | `wave` | `u8 dir (0 right, 1 left, 2 down, 3 up), param speed, param width, u8 mode`; mode 0: `param strength`, mode 1: `rgba` |
| 4 | `sway` | `param amp_px, param period_ms [, u8 axis]` (0 x, the default; 1 y) |
| 5 | `glow` | `u8 radius (1..4), param strength` |

- **flicker**: position `w` in 0..1 is the mean of three sines of the pixel's own rhythm: the first has period
  `period_ms` times a per-pixel factor 0.6..1.4, the others run at 0.45..0.85 and 1.4..2.2 times its speed,
  all with random phases. Strength mode: the layer pixel's colour is multiplied by `1 - strength * w` (strength clamped
  0..1; alpha unchanged). Colour mode: the pixel's colour and alpha are replaced by the colour list
  interpolated at `w` (so it stays within the listed colours, and works on a transparent map pixel).
- **blink**: the pixel alternates visible (the map's pixel) for `on_ms` and hidden for `off_ms`; each phase is
  stretched by a random factor `1 + jitter * u`, u uniform in -1..1 (jitter clamped 0..1); random start
  (the on/off split and the time left in it), so the long-run duty is `on / (on + off)`.
- **wave**: a crest travels along `dir` over the target's bounding box at `speed` px/s, starting outside the
  start edge at t = 0, and wraps once it is `width` past the far edge. Intensity `I` is a triangle, 1 at
  the crest to 0 at `width / 2` away (`width` at least 1). Strength mode: colour x `(1 + strength * I)`
  (negative = darker, at least -1, clamped at 16); colour mode: the pixel blends toward the colour
  (alpha included) by `I`, also over a transparent map pixel.
- **sway**: the pixel's content is lifted out and put back at `x + amp * sin` (a swing of up to `amp_px`),
  split between the two nearest pixels of the same row, so its centre moves by up to `amp_px` and
  intensity is kept; the part that leaves the sheet is lost. With `axis` 1 it swings along y instead, between the
  two nearest pixels of its column (the layer is then composed through the sheet buffer, so only the sheet rows the
  canvas window samples take part: a pixel just outside them does not swing in; the margin hides that for
  `amp_px` up to the margin). The axis byte is written only for 1.
- **glow**: a pixel of the composed stack spreads light to the neighbours within Chebyshev `radius`;
  a neighbour at distance `d` gets `strength * (radius + 1 - d) / radius` of the source's colour added
  (radius 1: exactly `strength` on the 8 neighbours; strength clamped 0..1). **Off by default: strength 0**
  (`scene.py` `glow(pixels, radius=1, strength=0.0)`). It is an effect in the stack like a tint: it takes
  its sources and its neighbours from what is composed from its layer **and below** (it sits right after
  its layer, at its z) and never touches layers above. Sources are read before any light is added (no
  cascade). The source may be in the margin and light the visible edge pixels. On a shifted layer its pixels are
  translated by the whole-pixel part of the offset (`floor(dx)`, `floor(dy)`, plus the sheet's `ox, oy`); a source
  off the canvas gives no light.

Modifiers act on the layer's own mix (alpha and colour sums, before it is laid over the stack), in file
order per layer. Parameters: number, `ByValue` (the same value for every pixel) or `Range` (per pixel).
`scene.py`: `Layer.flicker(pixels, colours=None, strength=None, period_ms=Range(200, 600))`,
`.blink(pixels, on_ms, off_ms, jitter=0.0)`, `.wave(area, direction, speed, width, colour=None, strength=None)`,
`.sway(pixels, amp_px, period_ms, axis='x')`, `.glow(pixels, radius=1, strength=0.0)`.

### OBJS: sprites, groups, objects, lines

Section tag 7, after LAYR. Record kinds (an **unknown record kind is skipped and counted** in `warnings()`,
`"warnings"` in the lpsim trace): 1 sprite, 2 group, 3 object, 4 line. Indices = order among records of
a kind (an object index is also its stream index: `stream(seed, index, 0x0B1E0000)`; every spawn, variant,
`Range` draw, direction, pause and hover choice comes from that stream, so a seed gives the same frames; the counted choices are balanced, see Random streams).
All positions in the file are coordinates of the object's layer's sheet (for a default layer the canvas), q8
(`i32`, px x 256); `scene.py` takes visible coordinates of the sheet at rest (fractions allowed). An object's position
is its sprite's **top-left pixel**; it is drawn through its layer's offset now, so it moves with the layer.

- **sprite (1)**: `u8 phases, u16 phase_ms, u8 w, u8 h, RGBA8 x phases*w*h`. Phase = `(age / phase_ms) mod phases`.
  A record is at most 65535 bytes. `scene.sprite(phases, phase_ms=200, legend=None)`: phases = list of
  frames, a frame = list of rows, a row = list of colour tuples (or a string with `legend`).
- **group (2)**: `param max [, param min]`. `scene.group(name, max=Param, min=Param=0)`. The `min` param is
  optional and written only when it is not the constant 0, so a file without it (an older one) reads as min 0.
- **object (3)**: `u8 sprite, u8 layer, u16 cond, u16 fade_ms, u8 motion (0 smooth, 1 snap, 2 trail),
  u8 blend (0 normal, 1 light, 2 shade), u8 group (0xFF none), u8 max_alive (1..32), u8 follow (0xFF none),
  u8 follow_mode (0 none, 1 attach, 2 link), i32 dx, i32 dy, u8 nvariants, nvariants x (u8 kind, u8 sprite,
  rgba), u8 behaviour kind, behaviour fields`. Behaviours: `1 Still`: `i32 x, i32 y`; `2 Pass`:
  `u8 flags (bit0 dir any, bit1 flip, bit2 speed at spawn, bit3 flip_y), param speed, param pause, u8 n, n x (i32 x, i32 y)`; `3 Hover`:
  `param speed, param dwell, param leave_chance, param away, u8 n, n x (i32 x, i32 y)`. An **unknown
  behaviour kind** keeps the object's index but it never spawns (counted warning). After the behaviour fields
  an object may carry **one optional trailing byte: its second group** (`u8 group2`, an object is in at most two
  groups: `u8 group` is the first; absent = only the first; it needs a first group and differs from it).
  `group=` takes a group or a tuple of two.
- **line (4)**: `u8 layer, anchor a, anchor b, rgba`; anchor = `u8 kind (0 fixed, 1 object), u8 object,
  i32 x, i32 y` (fixed point in the line layer's sheet, drawn through that layer's offset; or offset from the
  object, which is drawn through its own layer's offset; clamped, see Limits).

**Drawing.** Objects belong to a layer and are drawn at its z, after the layer's own mix and modifiers,
**lines first, then the objects in record order**, scaled by the layer fade; a layer holding objects or
lines is dynamic for the static-run cache. `scene.obj(sprite, layer, behaviour=Still((0, 0)), when=None,
fade_ms=1000, group=None, motion='smooth', blend='normal', variants=None, attach=None, link=None,
max_alive=1)`; `scene.line(a, b, rgba, layer)` (a, b: an object, `(object, dx, dy)` or a fixed `(x, y)`).

- **motion**: `smooth` splits the sprite bilinearly between pixels (sprite pixels are resampled as
  premultiplied colour, weights `(1-|dx|)(1-|dy|)`, so a solid interior stays solid); `snap` rounds the
  position to whole pixels; `trail` = snap plus a copy at the previous whole-pixel position at 1/3 of the
  colour, fading linearly over `min(200 ms, 60 % of one pixel's travel time)`.
- **blend** (per pixel, 8.8, integer): `normal` alpha-over; `light` adds colour x alpha, clamped (a tinted
  glow sprite); `shade` darkens: `d * (1 - a + a * c / 255)` (colour x alpha as the multiplier).
- **variants**: each instance picks one at spawn: a sprite (replaces the object's) or an rgba tint
  (sprite colour x tint / 255, alpha x tint alpha / 255).
- **when / fade_ms**: each instance fades in/out like a layer; a Pass does not spawn while `cond` is false.
- **Still**: one instance at a point, alive from the start. **Pass**: `speed` px/s (number, `ByValue`, `ByVar` or
  `Range`: a Range is drawn per crossing; a `ByValue` / `ByVar` is read every step, or once at the spawn with
  `Pass(speed_at='spawn')` (flag bit 2), so a streak spawned during a gust keeps the gust's speed and leaves; a speed
  of 0 or less spawns nothing, and a crossing already under way never goes slower than 1/16 px/s (q8 16), only so
  that it cannot stall and still leaves; any speed above that is kept as given), `pause` ms (`Range` drawn per wait; the first crossing starts after one
  pause). It spawns at the first point (`dir='any'`: at random the first or the last, the path reversed),
  follows the path in straight lines, and goes on straight past the last point if that is still inside the
  sheet. **It is dropped only when its last pixel (smooth spread and trail included) has left its layer's sheet**
  (for a default layer the canvas incl. the margin), after having been inside it or past the path end; then it waits
  `pause`. On a sheet larger than the picture it lives on while it is out of view. `scene.py` requires the first and
  last point to be off the visible picture (a default layer) or off the sheet at rest (a sheet layer; a ValueError
  otherwise), so the sprite enters and leaves through the margin and the edge pixel fades with the sub-pixel position,
  no pop.
  `flip=True`: mirrored when the crossing runs towards smaller x; `flip_y=True`: mirrored vertically when it runs
  towards smaller y (both from the crossing's first and last point; an attached child mirrors its `dy` offset and
  sprite with the parent's `flip_y` as it does for `flip`). **Hover**: starts at the first point,
  dwells `dwell` ms, then flies to another listed point at random at `speed`; with chance `leave_chance`
  (0..1, a `Range` is drawn from the object's stream each time) at the end of a dwell it flies off through the nearest
  edge of its sheet and returns after `away` ms to a
  random point (it stays alive while away).
- **Instances**: a pool of `max_alive` per object, sized at load; no allocation after. **Groups**: an
  object with a group spawns only while the number of live instances in the group (all its objects, away
  hovers included) times 256 is below the group's `max` (q8, may be `ByValue`); a max that falls does not
  remove instances, it only stops new ones. An object in **two groups** counts in both and spawns only with room
  in **every** one of them. **Minimum**: a Pass member whose `when` holds and whose groups all have room spawns
  without waiting for its pause while the live instances of any of its groups, times 256, are below that group's
  `min` (q8, may be `ByValue`); at most one such forced spawn per group per step (the objects are tried in record
  order, and a spawn of any member of the group in the same step counts), so a minimum of 2 fills over two
  steps; one spawn of an object in both groups serves both minimums. It never goes above `max` (room is
  required first). A forced spawn goes to the first eligible dead slot in record order (object order, then slot order). Each group has its own one-per-step allowance, so a spawn forced by one group may be a second spawn, in the other group, within that step. The forced spawn is an ordinary one (same stream draws); the pause of the dead slot is simply
  not waited for. Still and Hover members spawn at load and never wait, so a minimum does not concern them. Only
  objects are counted: particle sources are not in groups (a live-particle count would need the particle
  pools while objects step first, and a source is counted in particles, not in the old unit, a bubble column).
- **attach=(parent, dx, dy)**: the child's instance k exists exactly while the parent's instance k
  does; its position is the parent's plus the offset (in the parent's sheet coordinates; a child on a layer with
  another offset is placed by the difference of the two layer offsets, so on the canvas it is always the parent's
  drawn position plus the offset); when the parent instance is mirrored (`flip`) the offset is mirrored (`parent width - dx - child width`) and so is the child's sprite (smoke stays on the chimney of a train running left); its fade is its own `when` times the
  parent's, so it fades with the parent's `when` and is gone when the parent is dropped. **link=other**:
  the same lifetime and phase clock (age) as `other`'s instance k, its own layer, sprite, blend and fade,
  at its own `Still` point. Attach or link, one parent, defined earlier; the child's `max_alive` is the
  parent's and it takes no group. Lightning: a bolt on the sky layer behind the trees (Still, `when='flash>3'` on an
  event-driven variable, see EVNT)
  plus a linked full-scene sprite on the top layer with `blend='light'`.

Player API: `warnings()`, `object_count()`, `object_alive(i)` (lpsim trace: `"warnings"`, `"objs"` = live
instances per object).

### PART: surfaces and particle sources

Section tag 8, after OBJS (a source may attach to an object). Record kinds (unknown kinds are skipped and counted
in `warnings()`): 1 surface, 2 source; indices = order among records of a kind. A source's random stream is
`stream(seed, source index, 0x50415254)`: every spawn (plane, position, colour, velocity, life, wobble phase), landing
time and relaunch draw comes from it. One mechanism serves snow, rain, petals, leaves, sparks, bubbles and smoke.

- **surface (1)**: `u16 max_lying (1..255), bitset over its sheet [, u16 w, u16 h]` (row-major, LSB first, `w*h`
  bits; without the trailing size the sheet is the canvas, `(w+2m)*(h+2m)` bits, as in older files). The reader
  takes a record exactly as long as a canvas-sized one for a canvas surface; the writer refuses the rare sheet size
  whose record would be that long. Every plane that uses a surface must be on a layer whose sheet has the
  surface's size (`check_refs` refuses the file otherwise: "its layer's sheet differs from its surface").
  `scene.surface(mask, max_lying, layer=None)`: `mask` = a list of cells, a `Rect`, a `Mask` or `Opaque(layer,
  state=0, min_alpha=128)` (the cells where that layer state's alpha is at least min_alpha); visible coordinates of
  the sheet at rest of `layer` (default: the canvas, or Opaque's layer), margin reachable, an empty mask is a
  ValueError. A surface holds at most `max_lying` lying particles, all its planes and sources together; its pool
  has 8 more slots for the ones melting.
- **source (2)**: `u8 area (0 canvas, 1 rect, 2 attach), u8 blend (0 normal, 1 light), u8 motion (0 smooth, 1 snap),
  u8 max_alive (1..64), u8 follow (object, attach only), u16 cond, i32 dx, i32 dy,
  u16 rx, ry, rw, rh (rect, cells of the planes' sheet; it must fit every plane's sheet), u16 melt_ms, u8 relaunch source (0xFF none, 0..0x7F a value, 0x80 + n variable n), i32 relaunch threshold,
  u8 ncolours (1..8), ncolours x rgba, params rate, velocity, drift, wobble, life, lie_ms, u8 nplanes (1..8),
  nplanes x (u8 layer, u16 share, u8 surface (0xFF none), u8 land (0 first, 1 scatter), i32 size, i32 speed, i32 bright)` (multipliers q8),
  then an optional tail: `param fade_in_ms` (absent = 0), after it `param relaunch_velocity` (absent = the
  source's `velocity`), and last `u8 axis` (absent = 0; a single byte left is the axis, never a param).
  `scene.particles(colours, planes, rate, velocity=20, drift=0, wobble=0, life=0, area='canvas', attach=None,
  lie_ms=Range(5000, 10000), melt_ms=600, max_alive=32, relaunch=None, blend='normal',
  motion='smooth', when=None, fade_in_ms=0, relaunch_velocity=None, axis='y')`, `Plane(layer, share=1, size=1, speed=1, bright=1, surface=None, land='first')`.
  The axis byte is written only for `axis='x'`.

**Particles.** A particle lives in the sheet of its plane's layer (its position, its kill zone, its surface) and is
drawn through that layer's offset, so it moves with the layer. **Axis**: 0 vertical (`axis='y'`, as before), 1
horizontal (`axis='x'`): the particle code works in a turned frame, *across* and *along* the motion, which is (x, y)
for axis 0 and (y, x) for axis 1, and maps to the sheet at its edges (spawn, surface lookups, occupancy, drawing).
`rate` particles per second (a number or `ByValue`: the weather sets the density; an accumulator
turns it into whole spawns, so the count is exact, not random). `velocity` px/s along the motion (axis 0: along y,
positive = down, a negative one spawns on the bottom row: bubbles, smoke; axis 1: along x, positive = right, spawning
on the left edge, a negative one on the right edge; a `Range` is drawn per particle); `drift` px/s across it (axis 0
along x, axis 1 along y), read every step (`ByValue('wind', ...)` moves particles already in flight); `wobble`
amplitude px of a sway across the motion
(each particle its own phase, period 1.5 .. 2.5 s); `life` ms (`Range` drawn per particle; 0 = until it lands or
leaves the canvas; with a limited life the particle fades out over its last quarter); `fade_in_ms` (number or `Range`
drawn per particle, as the last draw of its spawn, so a source without it keeps its random stream): a new particle's
alpha ramps linearly from 0 to full over its first `fade_in_ms` ms of age (integer, `alpha * age / fade_in`), so a
particle born in the middle of the picture does not pop; a relaunched one starts at full. Planes: each spawn picks a
plane by `share` (relative); the particle is drawn on the plane's **layer** (after the layer's own mix and objects, scaled
by the layer fade), its square is `size` px on a side (1 = a single bilinear dot), its velocity and drift are
multiplied by `speed`, its alpha by `bright` (at most opaque). Closer planes: larger, faster. Colour: each particle
picks one of `colours` at spawn. Drawing: `smooth` gives every pixel its covered share of the square (bilinear for
size 1), `snap` rounds to cells. Pixel weights go through the same blend as objects (`light` adds).
**Area:** default (`'canvas'`) the **window of the plane's sheet under the canvas** at the spawn (for a default
layer the whole canvas incl. the margin, as before): its whole width on its top row (the bottom row for a negative
velocity; axis 1: its whole height on its left column, the right one for a negative velocity); the spawn column
(axis 1: row) comes from the deck over the canvas width (height), the window is not clipped to the sheet (a particle off the sheet is not drawn: the sheet clip, LAYR);
`area=Rect(...)` (visible coordinates of the sheet at rest; all planes on layers with the same sheet) a rectangle;
`attach=(obj, dx, dy)`: the drawn position of a live, visible instance of the object (its sheet position through its
layer's offset) plus the offset (mirrored like an attached object: `parent width - dx - 1`, and with `flip_y`
`parent height - dy - 1`), taken into the plane's sheet, one instance chosen at random per spawn; with no live
instance there are no spawns, and particles already flying **finish their life** (they do not vanish with the
parent). A particle that is more than 16 cells outside its plane's sheet is dropped. `max_alive` bounds the flying particles of a source (a full pool drops the spawn, no burst after).
`when` stops spawning while false.

**Surfaces.** A particle of a plane with a surface, while it moves down (`vy > 0`; axis 1: while it moves right),
lands on the **first mask cell it reaches** (axis 1: the first along its row in the direction of motion) (the path of a step is walked cell by cell, so a fast particle cannot skip the mask). If that cell
already holds a lying particle the newcomer is **absorbed**: it disappears there, merging into the pile (counter
`absorbed`); a particle never passes through a mask cell, so a full thin roof lets nothing through. Landing mode
per plane: `land='first'` (default) the rule above; `land='scatter'`: at spawn the particle picks a random mask
cell of the column it spawns in (axis 1: of its row; from the source's stream) and lands on the first mask cell it
meets at or beyond that cell in the direction of motion (absorbed if taken), so a several-row field fills in all rows. It lies in its cell, drawn on the plane's layer, for `lie_ms`
(`Range`, drawn per particle), then **melts on its own** (alpha falls to 0 over `melt_ms`, the cell is freed): every
particle fades individually after its own lie time, there is no queue. When more than `max_lying` lie, the **oldest**
(by landing order, a wrap-safe signed difference of a 32-bit counter that starts near the wrap) starts to melt at
once. A cell's occupancy is a bitset over the surface's sheet, kept up to date on landing, melting and relaunch.
A plane without a surface: its particles leave the sheet. A particle with no `life` limit that cannot move (zero
velocity and drift) is dropped after 2 s, so it does not pin a pool slot for ever.

**Relaunch.** `relaunch=(name, threshold)`: while the value (a scene value or a variable, numeric, q8) is above the
threshold every lying particle of the source takes off again with a chance of `(value - threshold) / 4` per second
(per step: `excess * dt * 64 / 1000` in 1/65536), none at or below it; it flies on with a fresh velocity along the
motion from the source (`relaunch_velocity`, drawn per particle, when given: a negative one blows the lying particles
up, or back to the left for axis 1; else `velocity`) and
the drift of the moment, and cannot land again for 500 ms. No free flying slot: it stays. A name is a value or a variable (`scene.py`
looks the name up in the declared variables first).

**Warmup.** `scene.warmup(ms, step_ms=250)` (`ms` 0 .. 600000, longer is clamped; `step_ms` 1 .. 2000): SCEN record kind 1,
`u32 warmup_ms`, and kind 2, `u16 warmup_step_ms` (absent = 250). On the first step or render after load (and after
`reseed`, once the values set at start are in) the core steps the whole scene `ms` ms in `step_ms` steps (modifiers,
objects, particles, fades), so lying particles are in place on the first frame; `time_ms()` still starts at 0. The
wake-up costs `ms / step_ms` steps once: 40 s is 160 steps at the default (it was 1000 steps at 40 ms, 4-6 s on the
board; the target is under 0.5 s). Every mechanism has to be right with a long step: particles walk the cells between
the old and the new position (no jumping over a surface), and a source spawns each particle at its own moment of the
step (a step longer than 64 ms advances it by the rest of the step, so no rows of particles born together), at most one
pool's worth per step; events walk through rise / hold / fall in one step; fades and rates are capped at their end;
an object spawns, moves and leaves at most once per step (a Hover state changes once per step, so its dwell lasts up
to one step longer; a crossing's pause too). `Player::ready()` is false until that first step; the firmware times it
apart ("scene load ms", DEBUG) and keeps it out of the Render time sensor.

**Pools and counters.** Flying: `max_alive` per source; lying: `max_lying + 8` per surface; nothing is allocated
after load. Particles keep only relative ms counters (age bounded by life, timers counting down), no absolute clock,
so a scene that runs for days does not drift; the landing counter is compared by a signed difference. Player API:
`parts()` (lpsim `--pstats`: per source `alive`, `lying`, `spawned`, `landed`, `died`, `relaunched`, `peak`, spawn column
histogram `hx` (canvas columns of the spawn position), per-plane spawns `ps`, flying `fl` (q8) and lying `ly` (cells)
particles in the sheet of their plane's layer; `--step MS` sets the simulation step
apart from the output interval `--every`).

## EVNT: variables and events

Section tag 10. Internal scene variables (not set from outside) that events raise and lower; params read them with
`ByVar`, conditions with a literal on the variable (`when='flash>0'`, see COND). Not a language: an event is "every N..M ms while the condition holds: variable X to V over rise, hold D, back
over fall".

- **variable (1)**: `i32 rest_q8, name` (index = order among kind 1 records, at most 32). `scene.var(name, rest=0)`.
  **A variable must not have the name of a value** used in the scene (conditions, `ByValue`, set from outside):
  `scene.py` raises either way round; a relaunch name is looked up as a variable first.
- **event (2)** (35 or 39 bytes, at most 64): `u16 cond, u8 var, i32 to_q8, u32 every_lo_ms, u32 every_hi_ms, u32 rise_ms,
  u32 hold_lo_ms, u32 hold_hi_ms, u32 fall_ms, u32 chance` (`chance` 0..65536, 65536 = 1; each duration at most a day),
  then optionally `u8 flags (bit 0 after_end, bit 1 in_turn, bits 2-3 no_repeat 0..2), u8 group (0xFF none), u16 weight (1..255)`; the writer adds them only
  when one differs from the default (`after_end=False, group=None, weight=1, in_turn=False, no_repeat=0`).
  `scene.event(every_ms, var, to, rise_ms, hold, fall_ms, when=None, chance=1.0, after_end=False, group=None, weight=1)`: every duration is in **ms**
  (`every_ms` and `hold` a number or `Range`; the clip `every` is in ms too) (drawn from the event's stream), `to` not below the variable's rest.

Semantics (`lp_events.cpp`): the schedule draws `every` and counts down only while `cond` holds (also while a firing runs);
at zero a firing starts with probability `chance` (from the event's own stream, `stream(seed, event index, 0xE7E70000)`)
and the next interval is drawn either way. The firing rises linearly rest -> `to` over `rise_ms`, holds a drawn
`hold`, falls back over `fall_ms`. An event never overlaps itself: a firing due while the last one is still going
waits until it has finished falling. Several events may drive one variable: its value is the **maximum** of its rest and
all contributions. **after_end**: the interval is drawn when the firing has finished, and counts from there, so the pause
between two firings is exactly `every` (the countdown stops while a firing runs). **Groups**: the events with one `group`
id share one schedule, the first one's (its `every`, `chance`, `after_end` and `cond` gate it; the others' `every`,
`chance` and flags are ignored). When it is due and no member is firing, it picks one member whose own `cond` holds
from a bag of the members' weights (each `weight` times per bag, refilled when the members that may fire now have
none left) and fires it; with **in_turn** on the first event it takes the next member after the one that fired last, in
record order, skipping those whose `cond` fails (a story: walk, fly, walk...). With **no_repeat** n (1..2) on the first event
the bag pick skips the last n members picked while another member may fire (news clips: never one of the last two). A due firing waits while any member is still going. The bag and the pick use the first event's
stream. all contributions. The variables are written every step before the fades and the other records are evaluated; `Player::var_q8(i)`,
lpsim trace `"vars"` (q8, in declaration order).

## CLIP: frame clips (fallback)

Section tag 11, after EVNT. For what objects, particles and modifiers cannot express: whole RGBA frames laid over a layer
(above that layer's states, objects and particles, scaled by the layer fade; the layer is dynamic, never cached).
**clip (1)** (at most 16, `scene.clip(frames, frame_ms, layer, when=None, every=None, loop=False)`): `u8 layer, u16 cond,
u8 mode, u32 every_lo_ms, u32 every_hi_ms, u16 frame_ms, u16 nframes, u32 unpacked_size`, then a zlib stream of
`nframes` frames of the layer's sheet (`sw x sh x 4` RGBA each; for a default layer the canvas `(W+2m) x (H+2m)`)
**delta-coded**: frame 0 as is, frame k = byte-wise `(frame k - frame k-1) mod 256`. `unpacked_size = nframes * sw *
sh * 4` (checked, at most 1 MiB). A frame is drawn through the layer's offset (a whole-pixel offset copies it, a
fractional one resamples it bilinearly), so the clip moves with its layer.
Modes: 0 loop (plays again and again while `cond` holds), 1 once (a play starts when `cond` becomes true),
2 every (`every` ms, a number or `Range`, drawn from the clip's stream `stream(seed, clip index, 0xC11C0000)`,
counted down while `cond` holds and no play runs; each time it reaches 0 the clip plays once). `loop` with `every` is refused
by the writer. A clip stops at once when `cond` ends (no fade of its own; the frames carry their alpha).
**Lazy unpack**: the core keeps one buffer, allocated at load, as large as the biggest clip; only the clip that
plays is inflated and delta-decoded into it (when its play starts) and the buffer is released when the play ends, so
one clip plays at a time and one that finds the buffer taken starts in the next step it is free (a once clip keeps its pending start). A clip whose stream
does not inflate (corrupt, or not `usize` bytes) never plays: it is not tried again (until the scene is reseeded). lpsim trace `"clipmem"` =
bytes of the clip that plays (0 when nothing plays), `"inflates"` = inflate calls so far (the body, then one per clip start), `"clipcap"` = the buffer (exactly the largest clip's unpacked size, allocated at load; 0 without clips); `Player::clip_mem()`, `clip_capacity()`. A once clip whose start finds the buffer taken keeps its pending start (cleared when it plays or `cond` ends).

## Crosstalk and scene brightness

**Crosstalk compensation** ("light bleeding"): the light a LED gets from its
neighbours is taken off its drive value so the panel shows closer to the intended colour. `Player::set_crosstalk(on, near_q8,
refl_q8)`, off by default; lpsim `--crosstalk on,NEAR,REFL` (fractions, default 0.05, 0.03). `near`: the share the side
neighbour gives (spread by a gauss curve over 2 px; diagonal ~0.6 of it, 2 px ~0.2), `refl`: a share of the mean of
the picture. Starting from target / (1 + the whole share), 3 passes of `drive = max(0, target - near - refl * mean)`.
It works on the **visible W x H only** (the real LEDs; the margin does not emit light), on the finished composed frame, so glow,
objects, particles and clips pass through it. Integer / q16 arithmetic; `tests/core/ref_crosstalk.cpp` is the old
float function copied verbatim (host test reference) and the core agrees with it within 1 of the 8-bit output.

**Scene brightness** (`scene.brightness(param)`, FX kind 2): the params add up to `Frame.level_shift_q8` (steps * 256),
read every frame, so a `ByVar` brightness driven by an event (lightning) raises it for the time of the event. It is not
part of the cached runs.

## Composition

8.8 fixed point per channel (255 -> 65280); alpha-over: `out = (s*a + d*(255-a) + 127) / 255`.
A layer is the weighted mix of its states (premultiplied, `out = d*(1 - sum w*a) + sum w*a*s`), times
the layer fade. With full weight this is exactly the alpha-over above. Layers and tints are processed in
z order (at equal z a tint goes before the layers, then layer index; a glow goes right after its layer).
**Static-run cache**: layers with modifiers, objects or particle planes, and glows are dynamic and drawn every frame; the items between
them (layers without modifiers, tints) form runs. A run is folded once into a per-pixel map
`out = below * K + B` (K = remaining transparency q16, B = the run composed over black; with nothing below,
B is exactly the sequential alpha-over) and recomposed only when something a cached layer reads changed: a condition (fade under way), or a variable, fading
param or value that a cached layer's `dy` or `dx` reads (events that drive only particles, objects or brightness never
rebuild; `cache_rebuilds()` counts these, lpsim trace `"rebuilds"`); over a dynamic layer the map is within a few LSB (8.8) of the sequential
result. Frames are identical with the cache off (`--no-cache` recomputes the runs every frame).
The frame is the middle w x h of the canvas, output as 16-bit 8.8 values (r, g, b per pixel).

## Random streams

`stream(seed, index, purpose)`: `h = mix(mix(seed ^ index) ^ purpose)` with a 32-bit integer hash
`mix`, then xorshift32 (state 0 never).

**Balanced draws** (`lp_rng.h`). The decisions a viewer counts are drawn so that they never run into long
streaks, while the long-run shares stay those of a plain draw. Each keeps a few bytes per record:

- `Coin` (a Pass object's `dir='any'`): a bag of two "forward" and two "back", refilled when empty: at most
  four crossings the same way in a row, half each.
- `Deck` (an object's variant; a Hover object's next point, never its current one): every choice once
  before any comes again, never the same twice in a row; above 32 choices a plain draw that skips the last.
- `Deck` also gives a particle's spawn column (canvas or rect area, not at a parent): rain and snow fall
  evenly over the width; the spot inside the column, the plane and everything else stay plain draws.
- `Bag4` (a `Range` for an object's pause, speed, dwell and away; an event's `every` and `hold`; a clip's
  `every`): the range in four quarters drawn from a bag, uniform inside the quarter: at most two in a row
  from the same quarter.
- `Luck` (an event's `chance`, a Hover object's `leave_chance`): an accumulator `acc` (q16) grows by the
  chance on every roll, the roll is "yes" with probability `acc` (certain at 65536 or more, never at 0 or
  less) and a "yes" takes 65536 off. A chance of 0 is always "no" (whatever `acc` starts at). The long-run rate is exactly the chance; long dry spells and a "yes"
  right after a "yes" are rare. It starts at a random value in -32768..32767 (drawn at init, before the
  first `every` / pause draw).

Everything else per pixel or per particle (modifiers, particle planes, speeds, colours, the Range of a pixel parameter) stays a plain
draw: a flame or a snowfall should look chaotic.
