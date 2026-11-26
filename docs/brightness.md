# Brightness

Brightness B is counted in "hardware level 1 at full colour". SPI strips (HD107S, APA102,
SK9822) have a 5-bit global field per LED (levels 1..31) on top of 8-bit colours, so they stay
smooth and keep their colour when dim; one-wire strips (WS2812...) have only the colours.
The scale is `firmware/components/lp_common/scale.h`, the emulator has a copy.

The profile's `brightness` block:

| field | default | what |
|---|---|---|
| `virtual_positions` | 51 | how many of the slider's 255 positions lie below level 1 (made through the colours, from 1/32 of level 1 up to level 1); 0 = off: the slider starts at level 1 |
| `modifier_only_levels` | 2 | the top levels the slider never reaches, left for the scene's own shifts (`@level +1 when time=day`, a lightning flash); with 2 the slider ends at level 29 |
| `mod_ratio` | 1.238 | brightness factor of one shift step |
| `fill_to_level` | 4 | up to this level the colours fill in between hardware levels (no dead spans on the slider); above it the nearest plain level |
| `gamma` | 1.0 | applied to the slider before the scale |

Between the slider's positions the steps are even by ratio (each position a fixed percent
brighter), so the bottom of the slider is usable at night.

Strips without the field (`global_brightness_levels: 0` in the strip profile): the same scale,
but the level becomes a colour factor too (level/31 in the driver). Dim scenes then have
fewer distinct steps; use `virtual_positions: 0` and `modifier_only_levels: 0` there (as the
WS2812 demos do).

Animations never set absolute brightness: `@level +-N when ...` shifts the whole scene by N
steps of `mod_ratio`, and an overlay frame's `bri` (a lightning flash) lifts it for a moment.
