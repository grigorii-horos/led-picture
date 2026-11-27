# kite: inventory of the old scene (generators/13x11/kite.py + tools/lib/scenery.py, before scene v2)

The "check" column is filled in after the rewrite (present / changed: how / dropped: why).

## Values used

| key | values | what reacts |
|---|---|---|
| `season` | spring / summer (default) / autumn / winter | grass colours, flowers (spring stronger, summer softer), the tree crown (pink / green / orange / bare branches), snow instead of rain |
| `time` | morning / day / evening / night | sky, ground shade, moon, kid and kite only while light and dry, clouds / birds, overcast colours, brightness |
| `moon` | new / first / full / last | the moon at (9, 1) |
| `weather` | 0..5 | kite swing (weather = 1: wider, faster, higher, tail streaming further), kite and kid gone >= 2, clouds, grey skies, overcast, rain / snow, birds, moon, brightness, lightning |
| `away`, `vacuum`, `heating`, `wash` | - | not used |

## Elements (static drawing)

| # | element | old | check |
|---|---|---|---|
| S1 | sky | the shared 7 skies over a hill line | present: `od.sky`, the seven skies as map states (3 s crossfade), sun and stars as before; changed: the overcast sky now also shows when `time` is unset (the old base fell back to the clear sky), the stars twinkle at night (flicker .35, off by day) |
| S2 | hill | a hill on the left (top at x 3), grass by season with 4 flowers (spring, summer) | present: one map state per season of layer `ground` (the old drawing, pixel for pixel) |
| S3 | tree | cut by the right edge: crown 7 px (pink / green / orange, the edge column darker), trunk (12, 6-7); winter bare branches | present: one map state per season of layer `ground` (the old drawing, pixel for pixel) |
| S4 | kid | head (3,6), blue shirt (3,7) on the hilltop: shown only with the kite (light and dry) | present: a map state of layer `kid` (when light and dry, fade 2 s), as before only with the kite |
| S5 | ground shade | evening / night | present, exact: layer `dusk` (z 7) over the season states of `ground`, its pixels solved so that the day picture under it gives the old shaded (and lit) pixel to the LSB (checked: max error 0); 8 states (evening / night x the seasons with different silhouettes) |

## Motion and behaviour

| # | element | old | check |
|---|---|---|---|
| M1 | kite | 5-px diamond (red / yellow / blue) on whole pixels, swinging on two sines around x 8.5: calm amp .8 + .3, 10 s, y 2.6 +- .4; weather = 1 amp 1.6 + .5, 5 s, y 2.0 +- .6; 20 s loop | changed: two Hover kites on two layers that crossfade (1.5 s) by the weather: calm (8 spots, top-left x 6..9, y 1..2: the old calm swing area, .7 px/s, dwell 1.3-2.3 s) and breeze (weather 1: 10 spots, x 5..9, y 0..1: wider and higher as the old breeze swing, 1.5 px/s, dwell .4-.8 s). Drifts between spots and stops instead of the two-sine swing |
| M2 | tail | 4 px (red / yellow) below the kite, leaning away from the wind (.4 / .9 px per px), fluttering 1 s | present: each kite has its tail attached (lean .4 calm, .9 breeze), the old flutter as 10 phases at 100 ms, alpha .85 |
| M3 | string | faint (235,235,240) x .45 straight line from the hand (4, 6) to the kite | changed: each kite has a line from the hand (4, 6) to it (`scene.line`, faded with its layer), whole pixels (Bresenham) at the old colour and .45 alpha instead of the soft anti-aliased line |
| M4 | birds | rows 0-2, 12 mixed (seed 31) | changed: the same bird kinds as Pass objects (`od.birds`: wing-beat sprites, whole pixels, the plane with a trail), group max 1, each waits 12x the old pause so together one crosses about every 10-30 s; light and dry only (seed 31) |
| M5 | clouds | two layers, default rows | changed: `od.clouds` with the old default rows (white, grey, relatives), group max 1 (2 when wet) |
| M6 | moon, overcast, precipitation, lightning, brightness | shared (moon at (9, 1), heavy overcast rows 4) | present: `od.moon` (no lift: no night tint here), dimmed .35 behind the light overcast, hidden at >= 4; on its own layer below the rain; changed: `od.overcast` map states (light / heavy x day / evening / night); the sideways slide replaced by a slow lighter crest (wave 0.6 px/s), as in sakura; changed: `od.precip` particles over the whole width at three depths (far behind the ground, middle and near in front); rain 9-25/s by weather, snow 1.3-2.8/s with sway; new: the middle snow plane lies on a surface (20-40 s, melts 2 s): snow lies on the top cell of every column (hill, tree); changed: `od.lightning` (events `flash_r`, `flash_l`, `flash_far`, bolt objects behind the ground on `bolts`, linked light glows on the top `light` layer, brightness +6 / +3 by the variable); the double flash is one flash with a decay; present: `od.levels` (day +1, night -1, weather >= 4 -1) |

## Layers (old order)

sky / moon / clouds-a / clouds-b / overcast / ground / kite (kid, kite, tail, string) / birds / precip / lightning.

## The new scene (scene v2)

Layers by z: sky 0 / clouds 1 / overcast 2 / moon 3 / bolts 4 / rain-far 5 / ground 6 / dusk 7 / kid 8, kite-calm 8, kite-breeze 8 (string,
kite and tail each) / birds 9 / rain 20 / light 22. Variables `flash_r`, `flash_l`, `flash_far`. Warmup 40 s.
Estimated cost ~1.29 ms per frame (budget: 2.6 ms). Lint: `halfpixel` on `dusk` are false positives.
