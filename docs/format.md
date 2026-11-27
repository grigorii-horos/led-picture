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
| 1 | `VALS` | reserved, not written yet |
| 2 | `COND` | reserved, not written yet |
| 3 | `LAYR` | layers |
| 4 | `MAPS` | pixel maps |

`scene.py` writes `LAYR` then `MAPS` (the reader needs layers before maps).

## Records

Inside a section: `u8 kind, u16 length, payload`. Unknown kind: skipped. The length is u16, so a
record is at most 65535 bytes. A map record is 5 + 4*(w+2m)*(h+2m) bytes, so the canvas holds at most
16382 pixels (about 125x125 with margin 2, 128x128 without); `scene.py` refuses a bigger one.

### LAYR kind 1: layer (one per layer; order = layer index)

`i16 z, u16 cond` (`cond` 0xFFFF = always). Layers compose bottom to top by z, ties by layer index.
`scene.py`: `layer()` without z takes 0, 1, 2... in creation order. Layers are ordered by z only. At most 256 layers (the MAPS layer index is u8).

### MAPS kind 1: map state (one per state of a layer)

`u8 layer, u16 cond, u16 fade_ms, RGBA8 x (w+2m)*(h+2m)`, row-major over the whole canvas (margin
included). Colour is linear LED value, alpha straight 0..255. `scene.py` always writes `cond` 0xFFFF;
the core uses the first state of a layer with `cond` 0xFFFF. Conditions and fades come later.

`Layer.state(pixels)` accepts the whole canvas or only the visible w x h (margin then transparent).

## Composition

8.8 fixed point per channel (255 -> 65280); alpha-over: `out = (s*a + d*(255-a) + 127) / 255`.
The frame is the middle w x h of the canvas, output as 16-bit 8.8 values (r, g, b per pixel).

## Random streams

`stream(seed, index, purpose)`: `h = mix(mix(seed ^ index) ^ purpose)` with a 32-bit integer hash
`mix`, then xorshift32 (state 0 never).
