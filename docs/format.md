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
| 16 | 1 | margin m (default 2): the core composes on (w+2m) x (h+2m), the frame is the middle w x h |
| 17 | 3 | reserved, 0 |

Body = zlib stream (RFC 1950) of sections, starting at offset 20. The core inflates through a
pluggable function (host: zlib, firmware: ROM tinfl).

Errors (lpsim exit 2): bad magic, file shorter than the header, version other than 2, zero w/h,
raw_size over 1 MiB, corrupt zlib body.

## Sections

`u8 tag, u24 length, payload`. Unknown tag: skipped. A trailing partial section header
(1..3 bytes left at the end of the body) is an error, as is a section that overruns the body.

| tag | name | state |
|---|---|---|
| 1 | `VALS` | value names |
| 2 | `COND` | literals and conditions |
| 3 | `LAYR` | layers |
| 4 | `MAPS` | pixel maps |
| 5 | `FX` | tints, scene brightness |
| 6 | `MODS` | pixel modifiers |

`scene.py` writes the non-empty ones in the order VALS, COND, LAYR, MAPS, FX, MODS (each needs the earlier
ones: a reader may rely on this order).

## Values and conditions

A *value* is a named key set at runtime (`set_value("season", "winter")`, HA, HTTP). Values are strings;
a numeric string also has a number. The player keeps them in a **fixed table sized at load** from the
`VALS` names: at most 64 names, each value at most 23 characters. `set_value` allocates nothing. A key
the scene does not name, or a value that is too long, is **ignored and counted** (`ignored_sets()`,
`"ignored"` in the lpsim trace); it does not rebuild anything. `clear_value` unsets a key.

### VALS kind 1: value name

Payload = the name (UTF-8). Index = order of the records; `COND` and params refer to it as `u8`.

### Condition grammar (`when=` strings, same as the old `led.py`)

`,` = or, `+` = and, `!` = not; up to 4 alternatives, up to 32 distinct literals per scene. A literal:

| text | true when |
|---|---|
| `key` | value is the string `true` |
| `key=a\|b` | value equals `a` or `b` |
| `key<n`, `key>n`, `key<=n`, `key>=n` | value is a number and the comparison holds (`n` may be fractional, negative) |

A missing value makes every literal false (so `!literal` is true); a non-numeric value makes a
comparison false. Numbers are parsed locale-free as plain decimals `[-+]digits[.digits]` (at most 9 integer digits; anything else, e.g. `1e3`, is non-numeric) into q8 (value x 256, rounded half away from zero); comparisons and ByValue use only that integer, so resolution is 1/256. `scene.py` has `parse_when()` (checked against
`tests/core/fixtures/when_cases.json`, frozen from the old `led.py` output) and rejects bad text with a
`ValueError`.

### COND kind 1: literal (index = order among kind 1 records)

`u8 op, u8 value, rhs text`. `op`: 0 `key` (no rhs), 1 `=` (rhs = `a|b`), 2 `<`, 3 `>`, 4 `<=`, 5 `>=`
(rhs = the number as text).

### COND kind 2: condition (id = order among kind 2 records)

`u8 n, n x (u32 set, u32 clr)` with bits over the literal table: an alternative holds when all `set`
literals are true and no `clr` literal is true; the condition holds if any alternative does (`n` = 0:
always). `cond` fields elsewhere are such an id, `0xFFFF` = always. `scene.py` shares identical ones.

### Param (layer `dy`, brightness, modifier parameters; Task 7 generalises)

A number, `ByValue` or `Range`, 8.8 fixed (value x 256) as `i32`:

- `u8 0, i32 const`
- `u8 2, i32 lo_q8, i32 hi_q8` (`lo <= hi`): `Range(lo, hi)`, a random value drawn at load, once per pixel (once per
  modifier for wave and glow) from the modifier's own stream; allowed only in modifier parameters
  (`scene.py` refuses it in `dy` and brightness; the core gives it the midpoint there)
- `u8 1, u8 value, u8 mode, u8 n, points`: mode 0 numeric: `n x (i32 key_q8, i32 result_q8)`, keys
  ascending, linear between them, held at the ends, a missing / non-numeric value takes the first
  point; mode 1 strings: `n x (u8 len, bytes, i32 result_q8)`, exact match, no match (or no value) = 0.

`scene.py`: a plain number, `Range(200, 600)`, or `ByValue('sun', {0: 10, 1000: 40})`, `ByValue('time', {'day': 1, 'night': -1})`.

## Records

Inside a section: `u8 kind, u16 length, payload`. Unknown kind: skipped. The length is u16, so a
record is at most 65535 bytes. A map record is 5 + 4*(w+2m)*(h+2m) bytes, so the canvas holds at most
16382 pixels (about 125x125 with margin 2, 128x128 without); `scene.py` refuses a bigger one.

### LAYR kind 1: layer (one per layer; order = layer index)

`i16 z, u16 cond, u16 fade_ms, param dy` (`cond` 0xFFFF = always; `fade_ms` and `dy` are optional
in the reader: default 1000 and 0). While `cond` is false the layer is faded out; it fades in/out over
`fade_ms` (0 = at once). `dy` = vertical pixel offset (the layer moves down by `dy`; fractional values
resample linearly between two rows, so a numeric value moves it continuously). Layers compose bottom to top by z, ties by layer index.
`scene.py`: `layer()` without z takes 0, 1, 2... in creation order. Layers are ordered by z only. At most 256 layers (the MAPS layer index is u8).

### MAPS kind 1: map state (one per state of a layer)

`u8 layer, u16 cond, u16 fade_ms, RGBA8 x (w+2m)*(h+2m)`, row-major over the whole canvas (margin
included). Colour is linear LED value, alpha straight 0..255. A layer has at most 8 states. **Map
states**: the first state (in file order) whose `cond` holds is shown, none = the layer is transparent.
A change crossfades over the new state's `fade_ms` (leaving to "none": the fade_ms of the most visible
state). A state's weight moves at 1/fade_ms per ms and the other states shrink to what is left of 1, so
a second change in the middle of a crossfade continues from the current mix, with no jump. At load (first
frame) every layer and state starts at its target: no fade-in at boot.

`Layer.state(pixels, when=None, fade_ms=1000)`: `when` is a condition string.

`Layer.state` accepts the whole canvas or only the visible w x h (margin then transparent).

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

**Target** (canvas coordinates in the file): `u8 0, u16 n, n x (u16 x, u16 y)` a list; `u8 1, u16 x, y,
w, h` a rectangle; `u8 2` + a bitset over the whole canvas (row-major, bit i = byte i/8, LSB first)
a mask. The core resolves every form to a sorted, unique list of canvas pixels; a pixel outside the
canvas, an empty target, an unknown layer or a size mismatch is an error (lpsim exit 2).
**`scene.py` takes visible coordinates**: (0, 0) is the top-left LED, negatives and `x >= w`, `y >= h`
reach into the margin (`-m .. w+m-1`) and are shifted by the margin when written; outside the canvas is
a `ValueError`. Forms: `(x, y)`, a list of them, `Rect(x, y, w, h)`, `Mask(flags)` (visible w*h flags or
canvas-sized, row-major).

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
| 4 | `sway` | `param amp_px, param period_ms` |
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
  intensity is kept; the part that leaves the canvas is lost.
- **glow**: a pixel of the composed stack spreads light to the neighbours within Chebyshev `radius`;
  a neighbour at distance `d` gets `strength * (radius + 1 - d) / radius` of the source's colour added
  (radius 1: exactly `strength` on the 8 neighbours; strength clamped 0..1). **Off by default: strength 0**
  (`scene.py` `glow(pixels, radius=1, strength=0.0)`). It is an effect in the stack like a tint: it takes
  its sources and its neighbours from what is composed from its layer **and below** (it sits right after
  its layer, at its z) and never touches layers above. Sources are read before any light is added (no
  cascade). The source may be in the margin and light the visible edge pixels. It will pass through the
  crosstalk compensation later (Task 8).

Modifiers act on the layer's own mix (alpha and colour sums, before it is laid over the stack), in file
order per layer. Parameters: number, `ByValue` (the same value for every pixel) or `Range` (per pixel).
`scene.py`: `Layer.flicker(pixels, colours=None, strength=None, period_ms=Range(200, 600))`,
`.blink(pixels, on_ms, off_ms, jitter=0.0)`, `.wave(area, direction, speed, width, colour=None, strength=None)`,
`.sway(pixels, amp_px, period_ms)`, `.glow(pixels, radius=1, strength=0.0)`.

## Composition

8.8 fixed point per channel (255 -> 65280); alpha-over: `out = (s*a + d*(255-a) + 127) / 255`.
A layer is the weighted mix of its states (premultiplied, `out = d*(1 - sum w*a) + sum w*a*s`), times
the layer fade. With full weight this is exactly the alpha-over above. Layers and tints are processed in
z order (at equal z a tint goes before the layers, then layer index; a glow goes right after its layer).
**Static-run cache**: layers with modifiers and glows are dynamic and drawn every frame; the items between
them (layers without modifiers, tints) form runs. A run is folded once into a per-pixel map
`out = below * K + B` (K = remaining transparency q16, B = the run composed over black; with nothing below,
B is exactly the sequential alpha-over) and recomposed only when a value changed or a fade is under
way (`cache_rebuilds()` counts these); over a dynamic layer the map is within a few LSB (8.8) of the sequential
result. Frames are identical with the cache off (`--no-cache` recomputes the runs every frame).
The frame is the middle w x h of the canvas, output as 16-bit 8.8 values (r, g, b per pixel).

## Random streams

`stream(seed, index, purpose)`: `h = mix(mix(seed ^ index) ^ purpose)` with a 32-bit integer hash
`mix`, then xorshift32 (state 0 never).
