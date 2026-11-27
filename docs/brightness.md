# Brightness

Brightness B is counted in "hardware level 1 at full colour". SPI strips (HD107S, APA102,
SK9822) have a 5-bit global field per LED (levels 1..31) on top of 8-bit colours, so they stay
smooth and keep their colour when dim; one-wire strips (WS2812...) have only the colours.
The scale is `firmware/components/lp_common/scale.h`, the emulator has a copy.

The profile's `brightness` block:

| field | default | what |
|---|---|---|
| `virtual_positions` | 51 | how many of the slider's 255 positions lie below level 1 (made through the colours, from 1/32 of level 1 up to level 1); 0 = off: the slider starts at level 1 |
| `modifier_only_levels` | 2 | the top levels the slider never reaches, left for the scene's own shifts (a scene brightness shift by time of day, a lightning flash); with 2 the slider ends at level 29 |
| `mod_ratio` | 1.238 | brightness factor of one shift step |
| `fill_to_level` | 4 | up to this level the colours fill in between hardware levels (no dead spans on the slider); above it the nearest plain level |
| `gamma` | 1.0 | applied to the slider before the scale |

Between the slider's positions the steps are even by ratio (each position a fixed percent
brighter), so the bottom of the slider is usable at night.

Strips without the field (`global_brightness_levels: 0` in the strip profile): the same scale,
but the level becomes a colour factor too (level/31 in the driver). Dim scenes then have
fewer distinct steps; use `virtual_positions: 0` and `modifier_only_levels: 0` there (as the
WS2812 demos do).

Scenes never set absolute brightness. A scene has a **brightness parameter** (`scene.brightness(param)`,
in steps; several add up): a number, or a value-driven curve (`ByValue('time', {'day': 1, 'night': -1})`),
or one driven by a variable (`ByVar`, for a lightning flash that lifts it for a moment). The sum shifts
the whole scene by that many steps of `mod_ratio` on top of the slider, and the core reports it per
frame (`Frame.level_shift_q8`, steps x 256). The shift is not smoothed by the core; a by-value
parameter with `fade_ms` fades it. See [format.md](format.md), FX kind 2.
