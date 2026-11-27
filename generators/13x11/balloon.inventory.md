# balloon: inventory of the old scene (generators/13x11/balloon.py, before scene v2)

Old: an Anim with a still sky base and random layers: three cloud layers, two mountain layers (rare), two bird layers
and the balloon layer (a graph of segments: centre / down with the burner / left / right / two airliner fly-bys). The
"check" column is filled in after the rewrite (present / changed: how / dropped: why).

## Values used

| key | values | what reacts |
|---|---|---|
| `time`, `season`, `moon`, `weather`, `away`, `vacuum`, `heating` | - | none: no scenery.py pieces, no `when` anywhere |

## Elements (static drawing)

| # | element | old | check |
|---|---|---|---|
| S1 | sky | gradient (40,125,255) -> (155,210,255) over the whole picture, no ground | present: layer `sky` (z 0), pixel for pixel |
| S2 | envelope | rows 0-4, x 4-8 / 3-9 / 3-9 / 4-8 / 5-7, horizontal stripes red (255,30,20) / yellow (255,200,0), the right columns shaded (x 7 .18, x 8-9 .3), the top-left lit (.25 white) | present: layer `balloon` (z 9), pixel for pixel |
| S3 | neck, ropes, basket | neck (6,5) dark (80,35,10); ropes (5,6), (7,6) (90,50,20); basket 3 x 2 at rows 7-8 with a darker rim (105,50,15) over (190,105,35) | changed: the same pixels, but rendered with the usual floor (every LED a little lit): the old layer had floor 0 for the airliner's black, which left the neck, the ropes and the basket rim at 20-33 (lint: dark); they are a little brighter now |

## Motion and behaviour

| # | element | old | check |
|---|---|---|---|
| M1 | balloon at rest | in the centre, 3 +- 1.5 s, then: centre again 40 : down 80 : left 20 : right 20 : fly-by 1 + 1 (of 162) | changed: the balloon layer's map states (down / left / right / centre), picked by variables that events raise (100 ms crossfade, as the old frames): it rests in the centre whenever no event is up. Down every 5-12 s of calm (the old ~10 s on average), left and right each every 25-60 s (the old ~40 s); the events exclude each other and pause during a fly-by |
| M2 | down + burner | sinks 1 px (100 ms crossfade), waits 1 +- .25 s, the burner burns 1.6 s down there, the balloon rises back and the burner burns ~1 s more; flame: neck mixed to (255,235,120), a flame pixel (255,140,0) under it, flickering .8-1 | changed: variable `dip` counts 0 -> 36 over 3.6 s: the balloon is down while it is under 26 (2.6 s), the burner (layer `burner`, the old neck and flame pixels at full, flickering .8-1 by a flicker modifier) burns from 10 to the end, first at the low position, then 1 s more at the centre; the old wait of 1 +- .25 s is a fixed 1 s |
| M3 | left / right | shifted a pixel, 2 +- .6 s, back to the centre | present: map states shifted a pixel, 1.4-2.6 s (`drift_l` / `drift_r`), back to the centre |
| M4 | airliner fly-by | ~ every 7 min (4-10): a big airliner (22 x 7, black silhouette: those LEDs go out, red light on the wing, white tail light blinking 400 ms) crosses straight behind the balloon in 10 s, either way, a 1/3 trace behind each step; before it the air stirs (a lazy pixel to one side and back), from when its nose is under the balloon the wake shakes it 1 px, then 2, then 1 (runs of 2-4 steps on one axis every .2-.3 s, rising at most 1, dropping up to 2), the burner flares while it is low; then it calms back to the centre a pixel a step | changed: variable `fly` (an event every 4-10 min: rises 2.5 s, held 7.6 s): the airliner (the old 22 x 7 sprite, black, red wing light, the tail light blinking 400 ms, now warm white) is a Pass object behind the balloon, either way (mirrored), whole pixels with the 1/3 trace (motion trail), 3.5 px/s (10 s across); before the wake the air stirs: a pixel left at fly .2-.44, right at .68-.99 (always left first, the old: away from the plane first); during the hold the calm balloon fades out and a hovering copy (layer `wake`) jumps whole pixels between 16 spots up to 2 px either side, 1 up, 2 down (the 1-px ones twice as likely), dwelling .2-.6 s; the burner on it flares now and then (`flare`: every .5-1.5 s, .3-.9 s) instead of exactly while it is low; it does not grow 1 -> 2 -> 1 px over the crossing; when the plane has passed the calm balloon fades back in at the centre over 400 ms (the old came back a pixel a step) |
| M5 | far clouds | big ones (rows .6, 4.5, 8.6, 70-80 s) and their relatives, left to right, pause 0-6 s, behind the mountains | present: `od.crossings` + `od.relatives` (the old clouds and relatives, same seeds), left to right, layer `clouds-far` (z 1) behind the mountains, the old pause x 6 |
| M6 | middle clouds | rows 1.8, 6.2, 10.0 (33-38 s) and relatives, pause 1-8 s, in front of the mountains | present: layer `clouds-mid` (z 4) in front of the mountains, the old pause x 6 |
| M7 | near clouds | rows 3.0, 9.0 (28-30 s) and relatives, pause 6-20 s | present: layer `clouds-near` (z 5), the old pause x 4 |
| M8 | far peaks | rare (first after 15-60 s, then a pause of 15-60 s after each): 3 named + 12 random ridges (1-4 peaks, snow likelier on high ones, rock tints), 5 rows tall on the bottom, right to left in ~76-125 s, pale with haze | present: layer `peaks-far` (z 2): one Pass object whose variants are the 15 old ridges (same seed and draws), right to left on rows 6-10, smooth, per crossing a speed drawn between the slowest and fastest old ridge, .22-.38 px/s (not tied to the ridge it shows); the first after 15-60 s, then 15-60 s after each |
| M9 | near peaks | rare (pause 22-75 s): 2 named + 12 random ridges, 3 rows tall, ~44-69 s, darker | present: layer `peaks-near` (z 3): the 14 old ridges as variants, rows 8-10, pause 22-75 s, the speed drawn the same way (.37-.65 px/s) |
| M10 | birds high | bird_mix rows 1-3 (seed 9, all kinds incl. a plane), every 5-20 s | present: `od.birds` rows 1-3, seed 9, all kinds (the plane included), the old pause x 12, layer `birds-high` (z 6) |
| M11 | birds low | bird_mix rows 7-9 (swallow, single, flock, sparrows, crow, pair; seed 10), every 10-30 s | present: `od.birds` rows 7-9, the old kinds, seed 10, pause x 12, layer `birds-low` (z 7) |
| M12 | caps | counter `clouds` (all three cloud layers): at least 1, at most 2; counter `birds` (both bird layers): at most 1 | present: one group `clouds` (min 1, max 2) over the three cloud layers, each cloud also in its layer group (`clouds-far`, `clouds-mid`, `clouds-near`, max 1: one per layer, as before); below the minimum a cloud starts without waiting for its pause; `birds` max 1 over both bird layers (group `birds`) |

## The new scene (scene v2)

Layers by z: sky 0 / clouds-far 1 / peaks-far 2 / peaks-near 3 / clouds-mid 4 / clouds-near 5 / birds-high 6 /
birds-low 7 / plane 8 / balloon 9 (4 states) / burner 10 (2 states, flicker) / wake 11 (hover + attached burner).
Variables `dip`, `drift_l`, `drift_r`, `fly`, `flare` (5 events). Warmup 60 s. Estimated cost ~963 us per frame
(budget in tests/core/test_scenes.py: 2000 us). Lint: clean. Dropped: nothing.
