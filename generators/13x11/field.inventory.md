# field: inventory of the old scene (generators/13x11/field.py + tools/lib/scenery.py, before scene v2)

The "check" column is filled in after the rewrite (present / changed: how / dropped: why).

## Values used

| key | values | what reacts |
|---|---|---|
| `season` | spring / summer (default) / autumn / winter | the field (lavender rows / sunflowers / golden stubble with two haystacks / snow with furrows), snow on the mill cap, wind waves (none in winter), snow instead of rain |
| `time` | morning / day / evening / night | sky (7 skies, sun, stars), ground shade, sail shade (evening, night), moon, no clouds / birds at night, overcast colours, brightness |
| `moon` | new / first / full / last | the moon at (2, 0) |
| `weather` | 0..5 | sail speed (calm / >= 1 / >= 4), wind waves (calm / breeze / strong), clouds, grey skies, overcast (heavy rows 3), rain / snow, birds, moon hidden >= 4, brightness, lightning |
| `away`, `vacuum`, `heating`, `wash` | - | not used |

## Elements (static drawing)

| # | element | old | check |
|---|---|---|---|
| S1 | sky | the shared 7 skies (horizon 4.5) | present: `od.sky`, the seven skies as map states (3 s crossfade), sun and stars as before; changed: the overcast sky now also shows when `time` is unset (the old base fell back to the clear sky), the stars twinkle at night (flicker .35, off by day) |
| S2 | field | rows 5-10 in pixel rows converging to the horizon (`ROWS` map), colours per season, a haze far away | present: one map state per season of layer `ground` (the old drawing, pixel for pixel) |
| S3 | mill tower | 3x2 (9-11, 3-4) light ochre; snow on the cap in winter | present: one map state per season of layer `ground` (the old drawing, pixel for pixel) |
| S4 | haystacks | autumn: two (2-3, 5-6) and (10-11, 6-7), rust | present: one map state per season of layer `ground` (the old drawing, pixel for pixel) |
| S5 | ground shade | evening / night as the shared ground | present, exact: layer `dusk` (z 7) over the season states of `ground`, its pixels solved so that the day picture under it gives the old shaded (and lit) pixel to the LSB (checked: max error 0); 8 states (evening / night x the seasons with different silhouettes) |

## Motion and behaviour

| # | element | old | check |
|---|---|---|---|
| M1 | sails | 4 arms of 2 px around the hub (10, 2), a quarter turn = 4 steps, each step held 400 / 200 / 80 ms + a 100 ms crossfade by the weather (calm / 1-3 / >= 4); shaded at evening / night | changed: nine Still objects (calm / windy / storm x day / evening / night), each a 5x5 sprite of the four quarter-turn steps held 400 / 200 / 80 ms with a 100 ms half-mix phase between steps (the old crossfade); shaded by the old SHADE mix; switching speed or time of day crossfades .4 s |
| M2 | wind waves | warm light (255,245,210) running right over the field, calm .12 / 6 s, breeze .3 / 4 s, strong .42 / 2.5 s; not in winter | changed: `od.wind_waves` (three layers by weather, not in winter), a crest of the old colour and strength running right over rows 5-10 at the old speed; one crest at a time |
| M3 | birds | rows 0-2, 12 mixed crossings (seed 15), light and dry | changed: the same bird kinds as Pass objects (`od.birds`: wing-beat sprites, whole pixels, the plane with a trail), group max 1, each waits 12x the old pause so together one crosses about every 10-30 s; light and dry only (seed 15) |
| M4 | clouds | two layers (rows 0.1 / 1.6 / 0.8, white and grey), not at night, more when wet | changed: `od.clouds` with the old rows (white, grey, relatives), group max 1 (2 when wet); not at night |
| M5 | moon | 2x2 at (2, 0) by phase at night | present: `od.moon` (no lift: no night tint here), dimmed .35 behind the light overcast, hidden at >= 4; on its own layer below the rain |
| M6 | overcast | weather >= 2, heavy rows 3 (stays above the field) | changed: `od.overcast` map states (light / heavy x day / evening / night); the sideways slide replaced by a slow lighter crest (wave 0.6 px/s), as in sakura; heavy rows 3 as before |
| M7 | precipitation | rain / snow over everything | changed: `od.precip` particles over the whole width at three depths (far behind the ground, middle and near in front); rain 9-25/s by weather, snow 1.3-2.8/s with sway; new: the middle snow plane lies on a surface (20-40 s, melts 2 s): snow lies scattered over the field rows 5-10 (`scatter`) |
| M8 | lightning | weather >= 5, not winter | changed: `od.lightning` (events `flash_r`, `flash_l`, `flash_far`, bolt objects behind the ground on `bolts`, linked light glows on the top `light` layer, brightness +6 / +3 by the variable); the double flash is one flash with a decay |
| M9 | brightness | day +1, night -1, weather >= 4 -1 | present: `od.levels` (day +1, night -1, weather >= 4 -1) |

## Layers (old order)

sky / moon / clouds-a / clouds-b / overcast / ground (field, tower) / mill / wind / birds / precip / lightning.

## The new scene (scene v2)

Layers by z: sky 0 / clouds 1 / overcast 2 / moon 3 / bolts 4 / rain-far 5 / ground 6 / dusk 7 / mill 8 (sail objects) /
wind 9 (three layers) / birds 10 / rain 20 / light 22. Variables `flash_r`, `flash_l`, `flash_far`. Warmup 40 s.
Estimated cost ~1.68 ms per frame (budget: 3.4 ms). Lint: `halfpixel` on `dusk` are false positives.
