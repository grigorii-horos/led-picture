# The player

`firmware/player.h` plays an animation from the board's library at 25 fps, mixing in 16 bits
with temporal dithering. An animation is not a fixed loop:

- **Layers**: the base (opaque) and up to 11 sprite layers with transparency over it (clouds,
  birds, a balloon), each running its own graph of segments all the time.
- **Segments**: ranges of frames (or a sprite moving along a path, a *clip*); after one ends,
  the next is picked by weight from its `next` list - so scenes vary on their own.
- **Overlays / events**: frames shown now and then over everything (lightning, a passing train).
- **Values (flags)**: key=value pairs on the board (`time=night`, `season=winter`,
  `weather=3`), set over HTTP or from Home Assistant. Segments, layers, overlays and variants
  have `when` conditions on them; a change switches with a fade.
- **Counters**: how many marked objects may be on screen at once (`@counter clouds 1 2`).
- **Variants**: a layer's frames swapped by a condition (winter roofs) with a crossfade.
- **Levels**: `@level +-N when ...` shifts the whole scene's brightness (docs/brightness.md).
- **Front planes**: a layer synced to the base that draws parts of it in front of other layers
  (trees in front of the clouds).
- **Switching** between animations: a short random transition (crossfade, wipe, circle,
  dissolve), never through black.

The `.led` text format with every directive: `tools/led.py -H`. Compiled `.led` -> a blob
(header with the grid size, records, frames as byte differences + zlib); the board keeps the
compressed library in a flash partition and unpacks the playing animation into PSRAM.

Values the reference scenes use (`tools/flags.py`, `ha/blueprints/led_picture_flags.yaml`):
`time` morning/day/evening/night, `season`, `moon` new/first/full/last, `weather` 0..5
(0 calm, 1 windy, 2 rain/snow, 3 rain with wind, 4 pouring/hail, 5 thunderstorm); optional
`away`, `vacuum`, `heating` (true/false).
