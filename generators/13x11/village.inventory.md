# village: inventory of the old scene (generators/13x11/village.py + tools/lib/scenery.py, before scene v2)

Old: a stack of Anim layers (still frames with variants by value, random segments, clips). The "check" column is filled in
after the rewrite (present / changed: how / dropped: why).

## Values used

| key | values | what reacts |
|---|---|---|
| `season` | spring / summer (default) / autumn / winter | meadow colours, flowers, the left crown (green / dark green / orange / bare branches with snow), snow on the roof, the path (earth / trodden snow), wind waves (none in winter), butterfly (spring, summer), garland on the fir (winter), snow instead of rain |
| `time` | morning / day / evening / night | sky (clear / morning / evening / night with stars, sun), ground shade (evening, night), the window (blue by day, warm lamp evening / night), winter roof snow kept pale at dusk / night, TV (evening, night), moon (night), no clouds at night, no birds / butterfly at night, overcast colours, brightness |
| `moon` | new / first / full (default) / last | the moon's shape at night (2x2 at (6, 0)) |
| `weather` | 0..5 | wind waves (calm / breeze 1-3 / strong >= 4), clouds (more when >= 2), grey skies, overcast band (2-3 light, >= 4 heavy), rain / snow (2-3 sparse, >= 4 dense), no birds / butterfly >= 2, moon hidden >= 4, brightness -1 >= 4, lightning >= 5 (not winter) |
| `wash` | true | laundry on a line by the house (a flag outside the standard set) |
| `away`, `vacuum`, `heating` | - | not used |

## Elements (static drawing)

| # | element | old | check |
|---|---|---|---|
| S1 | sky | 7 skies by time / weather (clear, overcast, morning, evening, wet-morning, wet-evening, night) with a sun spot (clear, morning, evening) and 7 stars at night; horizon row 8.5 | present: `od.sky`, the seven skies as map states (3 s crossfade), sun and stars as before; changed: the overcast sky now also shows when `time` is unset (the old base fell back to the clear sky), the stars twinkle at night (flicker .35, off by day) |
| S2 | house | pixel map: red roof 1-3-5 (rows 4-6), ochre log walls, one window (5,7) blue by day, a door (5,8) | present: one map state per season of layer `ground` (the old drawing, pixel for pixel) |
| S3 | fir | right side rows 3-7 (`E`), trunk (10,8) | present: one map state per season of layer `ground` (the old drawing, pixel for pixel) |
| S4 | left tree | round crown cut by the left edge (`X`, rows 3-6), trunk (0,7-8); spring light green, summer dark green, autumn orange, winter bare branches with snow | present: one map state per season of layer `ground` (the old drawing, pixel for pixel) |
| S5 | path | earth (150,95,45) to the door (rows 9-10), trodden grey snow in winter | present: one map state per season of layer `ground` (the old drawing, pixel for pixel) |
| S6 | meadow | rows 9-10, colours by season; flowers in spring (4), summer (4), autumn (1 dry stalk), none in winter | present: one map state per season of layer `ground` (the old drawing, pixel for pixel) |
| S7 | snow roof | winter: roof white, at dusk / night kept pale (lit, not shaded) | present: the lit roof colours come through the `dusk` overlay exactly |
| S8 | ground shade | evening (40,20,50) x .35, night (5,8,30) x .35 over everything but the lamp and the snow roof | present, exact: layer `dusk` (z 7) over the season states of `ground`, its pixels solved so that the day picture under it gives the old shaded (and lit) pixel to the LSB (checked: max error 0); 8 states (evening / night x the seasons with different silhouettes) |

## Motion and behaviour

| # | element | old | check |
|---|---|---|---|
| M1 | wind waves | pale green light (200,245,150) running right over the meadow (rows 9-10), sin^3 pattern; calm .12 / 6 s, breeze (1-3) .3 / 4 s, strong (>= 4) .42 / 2.5 s; not in winter | changed: three layers (calm / breeze / strong by weather, not in winter), each a wave crest of the old colour and strength running right over the meadow at the old pattern's speed (1.75 / 2.6 / 4.2 px/s, 4 px wide); one crest at a time instead of the sine pattern |
| M2 | TV | evening and night, window (5,7): five "programmes" of 3-6 s each in its own palette (blue, crimson, violet, red, mixed), a cut every 0.3-0.8 s to another colour of it at level .7-1; sometimes a warm lamp (255,170,60) x .75 for 12 +- 8 s | changed: five programme layers on the window pixel, each a per-pixel flicker (0.25-0.7 s) over its palette at full and .72 level (smooth wandering instead of hard cuts); variable `prog` set by four events (every 6-24 s, held 3-6 s) picks the programme; variable `lamp` (every 30-70 s, held 4-20 s) switches the TV off and shows the old lamp colour (fade .6 s); evening and night only |
| M3 | garland | winter, always: 5 bulbs on the fir, colours over yellow / amber / orange / red: a flow (8 s), a step, random switches | changed: layer `garland` (winter): each bulb flickers on its own over the four palette colours (1.8-4.5 s) instead of the flow / step / random patterns |
| M4 | laundry | while `wash`: a line (rows 7, x 1-3) with a blue shirt (2,8) and a pink towel (3,8), brightness swaying +-.15 over 2 s | changed: layer `laundry` while `wash`: the line and the cloth as before; the shirt and the towel sway sideways (.3 px) and dim / brighten (.2) on their own, 1.6-2.4 s |
| M5 | butterfly | spring / summer, light and dry: a 1-px butterfly (pink / white, 200 ms) fluttering around (6.5, 9.6) for 12 s, fading in / out; pause 6 +- 4 s | changed: a Hover object (2 phases pink / warm white at 200 ms, whole pixels) flitting between nine spots over the meadow at 1.5 px/s, dwelling 0.3-1.5 s, now and then (12 %) flying off for 6-16 s; also when `season` is unset (summer is the default; the old condition missed it) |
| M6 | birds | rows 0-3: swallow, sparrows, swallow, pair, crow, single, flock (12 crossings), every 10-30 s, light and dry only | changed: the same bird kinds as Pass objects (`od.birds`: wing-beat sprites, whole pixels, the plane with a trail), group max 1, each waits 12x the old pause so together one crosses about every 10-30 s; light and dry only (rows 0-3, the old kinds list) |
| M7 | clouds | one layer: white clouds on rows 0.4 / 1.6 / 0.0 and grey ones (weight 1:3), each with a random relative, pause 3-15 s; not at night | changed: `od.clouds` with the old rows: white and grey clouds (grey a third as often) and relatives of the white ones, Pass objects, group max 1, 20-90 s pauses each; not at night |
| M8 | moon | 2x2 at (6, 0) by phase, night, hidden at weather >= 4; behind the overcast | present: `od.moon` (no lift: no night tint here), dimmed .35 behind the light overcast, hidden at >= 4; on its own layer below the rain |
| M9 | overcast | weather >= 2: band rows 0-2 (light) / 0-4 (heavy), colours by time of day, sliding sideways | changed: `od.overcast` map states (light / heavy x day / evening / night); the sideways slide replaced by a slow lighter crest (wave 0.6 px/s), as in sakura |
| M10 | precipitation | weather >= 2: rain streaks (light / dense), snow in winter (light / dense), one layer over everything | changed: `od.precip` particles over the whole width at three depths (far behind the ground, middle and near in front); rain 9-25/s by weather, snow 1.3-2.8/s with sway; new: the middle snow plane lies on a surface (20-40 s, melts 2 s): snow lies on the top cell of every column (roof, fir, crown, meadow) |
| M11 | lightning | weather >= 5, not winter: three strikes (right, left, far) with brightness +6 | changed: `od.lightning` (events `flash_r`, `flash_l`, `flash_far`, bolt objects behind the ground on `bolts`, linked light glows on the top `light` layer, brightness +6 / +3 by the variable); the double flash is one flash with a decay |
| M12 | brightness | day +1, night -1, weather >= 4 another -1 | present: `od.levels` (day +1, night -1, weather >= 4 -1) |

## Layers (old order)

sky / moon / clouds / overcast / ground (house, fir, tree, meadow) / wind / birds / butterfly / tv / garland / laundry /
precip / lightning overlay.

## Events

Random pauses for clouds, birds, butterfly, TV programmes and the lamp, garland patterns, lightning.

## The new scene (scene v2)

Layers by z: sky 0 / clouds 1 (objects) / overcast 2 / moon 3 / bolts 4 / rain-far 5 / ground 6 (season states) / dusk 7
(evening / night shade) / wind 8 (three layers by weather) / laundry 9 / tv-* and lamp 10 / garland 11 / butterfly 12 /
birds 13 / rain 20 / light 22. Variables `prog`, `lamp` (TV), `flash_r`, `flash_l`, `flash_far` (lightning). Warmup 40 s.
Estimated cost ~1.54 ms per frame (budget in tests/core/test_scenes.py: 3.1 ms).

Lint: `halfpixel` warnings on `dusk` are false positives (a shade veil over an opaque ground, not a line).
`wash` is outside the standard value set (the emulator does not offer it): kept because the old scene had it.
