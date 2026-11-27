# train: inventory of the old scene (generators/13x11/train.py + tools/lib/scenery.py, before scene v2)

The "check" column is filled in after the rewrite (present / changed: how / dropped: why).

## Values used

| key | values | what reacts |
|---|---|---|
| `season` | spring / summer (default) / autumn / winter | far hills, field, rail bed (grey / snowy), tree crown (bare in winter), snow instead of rain |
| `time` | morning / day / evening / night | sky, ground shade, train windows and headlight lit at night, moon, clouds / birds, overcast colours, brightness |
| `moon` | new / first / full / last | the moon at (10, 1) |
| `weather` | 0..5 | clouds, grey skies, overcast, rain / snow, birds, moon, brightness, lightning |
| `away`, `vacuum`, `heating`, `wash` | - | not used |

## Elements (static drawing)

| # | element | old | check |
|---|---|---|---|
| S1 | sky | the shared 7 skies over the far hills | present: `od.sky`, the seven skies as map states (3 s crossfade), sun and stars as before; changed: the overcast sky now also shows when `time` is unset (the old base fell back to the clear sky), the stars twinkle at night (flicker .35, off by day) |
| S2 | far hills | a wavy line around row 5.6, colour by season fading into the field | present: one map state per season of layer `ground` (the old drawing, pixel for pixel) |
| S3 | rails | row 8, gravel grey (snowy in winter) | present: one map state per season of layer `ground` (the old drawing, pixel for pixel) |
| S4 | field | rows 9-10 by season | present: one map state per season of layer `ground` (the old drawing, pixel for pixel) |
| S5 | tree | left edge, crown 7 px by season (bare branches in winter), trunk (1, 6-7) | present: one map state per season of layer `ground` (the old drawing, pixel for pixel) |
| S6 | ground shade | evening / night | present, exact: layer `dusk` (z 7) over the season states of `ground`, its pixels solved so that the day picture under it gives the old shaded (and lit) pixel to the LSB (checked: max error 0); 8 states (evening / night x the seasons with different silhouettes) |

## Motion and behaviour

| # | element | old | check |
|---|---|---|---|
| M1 | trains | every 15 +- 10 s (a pause may repeat): passenger (3 green carriages with windows, a red loco) or freight (3 wagons brown / blue / amber, the loco), left -> right or right -> left (mirrored), 280 ms per px (~9 s across), whole pixels, rows 4-7 on the rails | changed: two Pass objects (passenger, freight), the old 20x4 sprites without the smoke rows, dir any, mirrored going left, 3.2-3.9 px/s (the old 280 ms/px +-10 %), whole pixels, group `trains` max 1, each waits 15-50 s (together about one every 15-25 s as before); a train lives until its last pixel has left the margin |
| M2 | smoke | part of the sprite: 2-px puffs from the chimney drifting back as fast as the train runs (so they stay in the air), rising 2 rows, fading .8 -> .2, 2 phases | changed: particles attached to each train at the chimney (mirrored with it), 3/s, rising .6-1.1 px/s, staying where puffed (no drift in calm, drifting with the wind by weather), 1 and 2 px, life 1.8-3 s fading out, fade-in .1-.25 s |
| M3 | night lights | at night the carriage windows and the cab window warm yellow, a headlight | present: a lit copy (windows, cab window, headlight) attached to each train, shown at night (fades 1 s) |
| M4 | birds | rows 0-2, 12 mixed (seed 41) | changed: the same bird kinds as Pass objects (`od.birds`: wing-beat sprites, whole pixels, the plane with a trail), group max 1, each waits 12x the old pause so together one crosses about every 10-30 s; light and dry only (seed 41) |
| M5 | clouds | two layers (rows 0.4 / 1.6 / 0.0) | changed: `od.clouds` with the old rows (white, grey, relatives), group max 1 (2 when wet) |
| M6 | moon, overcast, precipitation, lightning, brightness | shared (moon at (10, 1), heavy overcast rows 4) | present: `od.moon` (no lift: no night tint here), dimmed .35 behind the light overcast, hidden at >= 4; on its own layer below the rain; changed: `od.overcast` map states (light / heavy x day / evening / night); the sideways slide replaced by a slow lighter crest (wave 0.6 px/s), as in sakura; changed: `od.precip` particles over the whole width at three depths (far behind the ground, middle and near in front); rain 9-25/s by weather, snow 1.3-2.8/s with sway; new: the middle snow plane lies on a surface (20-40 s, melts 2 s): snow lies scattered over the rails and the field (rows 8-10) and on the bare tree tops; changed: `od.lightning` (events `flash_r`, `flash_l`, `flash_far`, bolt objects behind the ground on `bolts`, linked light glows on the top `light` layer, brightness +6 / +3 by the variable); the double flash is one flash with a decay; present: `od.levels` (day +1, night -1, weather >= 4 -1) |

## Layers (old order)

sky / moon / clouds-a / clouds-b / overcast / ground / train / birds / precip / lightning.

## The new scene (scene v2)

Layers by z: sky 0 / clouds 1 / overcast 2 / moon 3 / bolts 4 / rain-far 5 / ground 6 / dusk 7 / train 8 (trains, lights,
smoke) / birds 9 / rain 20 / light 22. Variables `flash_r`, `flash_l`, `flash_far`. Warmup 40 s.
Estimated cost ~1.47 ms per frame (budget: 3.0 ms). Lint: `halfpixel` on `dusk` are false positives.
