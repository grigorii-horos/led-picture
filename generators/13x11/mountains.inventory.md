# mountains: inventory of the old scene (generators/13x11/mountains.py + tools/lib/scenery.py, before scene v2)

Old: a stack of Anim layers: scenery sky / moon / clouds / overcast / ground (variants by value), a 60 s glint loop on
the stream, random crossings for the eagle and birds, scenery.precip (rain / snow, lightning, brightness). The "check"
column is filled in after the rewrite (present / changed: how / dropped: why).

## Values used

| key | values | what reacts |
|---|---|---|
| `season` | spring / summer (default) / autumn / winter | rock colours, snow rows under each apex (2 / 1 / 2 / 4), lower slopes (green / deeper green / ochre / snow), the meadow, flowers (spring 9, summer 3), the stream's colour, the stream frozen in winter (no glints), snow instead of rain |
| `time` | morning / day / evening / night | sky (7 skies with sun and stars), the evening / night shade over the mountains and the meadow, moon (night), no clouds at night, no birds / eagle at night, overcast colours, brightness |
| `moon` | new / first / full (default) / last | the moon's shape at night (2x2 at (6, 0)) |
| `weather` | 0..5 | clouds (1-2 at 1, 2 at >= 2), grey skies, overcast band (2-3 light, >= 4 heavy), rain / snow (2-3 sparse, >= 4 dense), no birds / eagle at >= 2, moon hidden at >= 4, brightness -1 at >= 4, lightning at >= 5 (not winter) |
| `away`, `vacuum`, `heating` | - | not used |

## Elements (static drawing)

| # | element | old | check |
|---|---|---|---|
| S1 | sky | the shared 7 skies over a horizon at row 7 (clear, overcast, morning, evening, wet-morning, wet-evening, night) with a sun spot and stars | present: `od.sky` (horizon row 7), the seven skies as map states (3 s crossfade), sun and stars as before; changed: the overcast sky now also shows when `time` is unset (the old base fell back to the clear sky), the stars twinkle at night (flicker .35, off by day) |
| S2 | left peak | apex (2, 1) cut by the left edge, warm brown-grey rock, the right side in shade, snow under the apex by season | present: one map state per season of layer `ground` (the old drawing, pixel for pixel) |
| S3 | right peak | apex (9, 2) in front, ochre-brown rock, the right side in shade, snow by season (the shaded side bluish) | present: one map state per season of layer `ground` (the old drawing, pixel for pixel) |
| S4 | lower slopes | row 6 of both peaks: green / deeper green / ochre / snow by season | present: one map state per season of layer `ground` (the old drawing, pixel for pixel) |
| S5 | meadow | rows 7-10, colours by season; flowers in spring (9) and summer (3) | present: one map state per season of layer `ground` (the old drawing, pixel for pixel) |
| S6 | stream | 6 px from the foot of the mountain (5,7) to the bottom (7,10), turquoise by season, pale ice in winter | present: one map state per season of layer `ground` (the old drawing, pixel for pixel) |
| S7 | ground shade | evening (40,20,50) x .35, night (5,8,30) x .35 over the mountains and the meadow | present, exact: layer `dusk` (z 7) over the season states of `ground`, solved per pixel so that the day picture under it gives the old shaded pixel (`od.ground`) |

## Motion and behaviour

| # | element | old | check |
|---|---|---|---|
| M1 | glints | bright (230,255,250) x .6 crests (sin^6) flowing down the stream, ~2.4 px/s along it, ~5 px apart; not in winter (frozen) | changed: layer `stream` (z 8, not in winter, 3 s fade): two wave crests of the old glint colour and strength (.6) running down the six stream pixels at 1.2 and 1.55 rows/s, 2 rows wide, each on its own pace (so they meet and part) instead of the sin^6 train of crests; unshaded at dusk as before (the glints were above the shaded ground) |
| M2 | eagle | big slow bird (wide wings, glides between flaps), dark brown: right -> left on row 2, left -> right on row 1, a paler one high (row 0) right -> left; every 15-45 s, light and dry only; one bird at a time with M3 | changed: the three old eagle crossings (`ledlib.birds('big', ...)`, the old rows and colours) as Pass objects via `od.birds(specs=...)`, pause 45-135 s each (the old 15-45 s over three crossings); each crossing may now run either way (Pass dir any, mirrored); one bird at a time with M3 (shared group); light and dry only |
| M3 | birds | bird_mix rows 1, 2, 3, 5 (seed 20), every 8-25 s, light and dry only; one at a time with the eagle | changed: `od.birds` rows 1, 2, 3, 5 seed 20 (the old kinds, own wing beats), Pass objects, the old pause x 12 per kind, sharing the group with the eagle; light and dry only |
| M4 | clouds | scenery.clouds: two layers, white and grey clouds on rows .3 / 1.4 / .8 with relatives; at most 2 (1-2 at weather 1, 2 at >= 2); not at night | changed: `od.clouds` with the old rows (white and grey clouds, grey a third as often, relatives of the white ones), Pass objects behind the mountains, group `clouds` max 2, min 1 at weather 0-1 and 2 from weather 2 (the old counter, present: a cloud starts without waiting for its pause when below the minimum); long pauses (40-200 s): at weather 0 or 1 one cloud is up 64 % of the time and two 36 % (30 simulated minutes), from weather 2 two 99.8 %; not at night |
| M5 | moon | 2x2 at (6, 0) by phase, night, hidden at weather >= 4; behind the overcast | present: `od.moon`, dimmed .35 behind the light overcast, hidden at >= 4 |
| M6 | overcast | weather >= 2: band rows 0-2 (light) / 0-4 (heavy), colours by time of day, sliding sideways | changed: `od.overcast` map states (light / heavy x day / evening / night); the sideways slide replaced by a slow lighter crest |
| M7 | precipitation | rain streaks (light / dense), snow in winter (light / dense), one layer over everything | changed: `od.precip` particles over the whole width at three depths (far behind the mountains, middle and near in front); new: the middle snow plane lies on the top of every column (peaks, slopes, the meadow) 20-40 s |
| M8 | lightning | weather >= 5, not winter: three strikes (right, left, far) with brightness +6 | changed: `od.lightning` (events `flash_r`, `flash_l`, `flash_far`, bolts behind the mountains, linked light over everything, brightness +6 / +3) |
| M9 | brightness | day +1, night -1, weather >= 4 another -1 | present: `od.levels` |

## The new scene (scene v2)

Layers by z: sky 0 / clouds 1 (objects) / overcast 2 / moon 3 / bolts 4 / rain-far 5 / ground 6 (season states) / dusk 7
(evening / night shade) / stream 8 (glints) / birds 9 (eagle and small birds) / rain 20 / light 22. Variables
`flash_r`, `flash_l`, `flash_far`. Warmup 40 s. Estimated cost ~1.32 ms per frame (budget in tests/core/test_scenes.py:
2.7 ms). Lint: clean.

Since 2026-12-22 (the review of all scenes): the sun stands between the peaks (6, 1) instead of behind the left one, at
sunrise in the saddle, at sunset by the right edge; the sunrise and the sunset glow from row 4.5 (before, they were
hidden behind the meadow).
