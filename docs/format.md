# LPS2 scene format (Task 1 subset; Task 2 completes it)

All integers little-endian.

## Header (20 bytes)

| off | size | field |
|---|---|---|
| 0 | 4 | magic `LPS2` |
| 4 | 2 | version (2) |
| 6 | 1 | w (visible LED columns) |
| 7 | 1 | h |
| 8 | 4 | seed |
| 12 | 4 | raw_size (bytes of the inflated body) |
| 16 | 1 | margin m (default 2): the core composes on (w+2m) x (h+2m), the frame is the middle w x h |
| 17 | 3 | reserved, 0 |

Body = zlib stream (RFC 1950) of sections. The core inflates through a pluggable function
(host: zlib, firmware: ROM tinfl).

## Sections and records

Section: `u8 tag, u24 length, payload`. Unknown tag: skipped. Records inside a section:
`u8 kind, u16 length, payload`. Unknown kind: skipped.

Tags: `VALS`=1, `COND`=2, `LAYR`=3, `MAPS`=4 (rest assigned in Task 2).

`LAYR` record kind 1 (one per layer, order = layer index): `i16 z, u16 cond` (`cond` 0xFFFF = always).
Layers compose bottom to top by z, ties by layer index.

`MAPS` record kind 1 (one per map state): `u8 layer, u16 cond, u16 fade_ms, RGBA8 x (w+2m)*(h+2m)`,
row-major over the whole canvas (margin included). Colour is linear LED value, alpha straight 0..255.
Task 1 uses the first state with `cond` 0xFFFF; conditions come in Task 3.

## Composition

8.8 fixed point per channel (255 -> 65280); alpha-over: `out = (s*a + d*(255-a) + 127) / 255`.
