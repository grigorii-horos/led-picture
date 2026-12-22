# pond: inventory of the old scene (generators/13x11/pond.py + tools/lib/scenery.py, before scene v2)

Old: a stack of Anim layers: a 60 s base loop (the pond with its glints), random crossings for clouds and birds, a
dragonfly as a graph of segments (hovers and darts), scenery.overcast / tint / precip. The "check" column is filled in
after the rewrite (present / changed: how / dropped: why).

## Values used

| key | values | what reacts |
|---|---|---|
| `time` | morning / day / evening / night | the tint over the whole scene (morning warm .07, evening violet .35, night dark blue .3), overcast colours, no clouds at night, no birds / dragonfly at night, brightness (day +1, night -1) |
| `season` | winter | snow instead of rain (nothing else: a summer pond all year) |
| `weather` | 0..5 | clouds (always 1-2, 2 at >= 2), the grey overcast tint by day at >= 2, overcast band (2-3 light, >= 4 heavy), rain / snow (2-3 sparse, >= 4 dense), no birds / dragonfly at >= 2, brightness -1 at >= 4, lightning at >= 5 (not winter) |
| `moon`, `away`, `vacuum`, `heating` | - | not used (no moon in this scene) |

## Elements (static drawing)

| # | element | old | check |
|---|---|---|---|
| S1 | sky | gradient (40,130,255) -> (160,215,255) over rows 0-4, no sun | present: layer `sky` (z 0), the old picture on the open-sky pixels (above the treeline - .3, as the old cloud mask), pixel for pixel |
| S2 | treeline | the far bank's trees: a wavy line about row 3, green (40,175,35) -> (20,135,25) | present: layer `front` (z 6) = the old picture at rest on every other pixel, pixel for pixel; the clouds pass between `sky` and `front` as the old front plane did |
| S3 | pond | an ellipse (centre 6.3, 7.2), crisp shore by the pixel centre, plain turquoise (0,170,175) -> (40,225,200), no reflections | present: layer `front`, pixel for pixel (the glints are a layer above, M1) |
| S4 | lilies | three yellow flowers (3,8), (7,6), (9,8) with green pads beside them | present: layer `front`, pixel for pixel |
| S5 | banks | bright green (100,225,30) -> (60,195,25) around the pond | present: layer `front`, pixel for pixel |
| S6 | reeds | (0,6-9) and (12,7-9) green, brown cattails on top (0,5), (12,6) | present: layer `front`, pixel for pixel |

## Motion and behaviour

| # | element | old | check |
|---|---|---|---|
| M1 | glints | every water pixel (not the lilies / pads) flashes briefly (sin^14) towards (225,255,245) x .65, each on its own rhythm (6-10 flashes a minute) | changed: layer `glints` (z 7): a colour flicker on every open water pixel (lilies and pads left out) over [clear x 4, (225,255,245) x .85]: it rests clear and flashes pale when its own three-sine rhythm (2.5-5 s) peaks, each pixel on its own; softer and less regular than the sin^14 flashes |
| M2 | dragonfly | red head (240,30,20) + darker tail, whole pixels, facing the way it flew: hovers ~2 s at one of four points (a 9.5,3.1; b 6,3.3; c 4,5.6; d 8,6.6) - often staying (3 : 1 per other point) - darts eased at ~2 px/s to another; from a sometimes flies off to the top right, is gone 12 +- 8 s, comes back from the left to c; light and dry only | changed: a Hover object (tail + head, whole pixels) at the four old points (top-left (8,3), (5,3), (3,6), (7,7) = the old heads), dwelling 2-7 s (the old hover with its 3 : 1 stays), darting at 2 px/s to another point, with chance .06 at the end of a dwell flying off through the nearest edge (from the top points: the top) and back after 4-20 s; light and dry only (layer `dragonfly`, 1.5 s fade). The 0.1 px hover wobble is gone (whole pixels did not show it). It does not turn to face the way it flies: a Hover sprite cannot be mirrored (model gap, see the report); it always faces right |
| M3 | clouds | two layers over the open sky (behind the treeline): big ones high (rows 0 / .2, cut by the top edge), pause 1-9 s; mid / small ones lower (1.9, 1.5, 1.3), pause 4-15 s; each with a relative; always 1-2 on screen, 2 at >= 2; not at night | changed: `od.clouds(specs=...)` with the five old clouds (rows, sizes, seconds) and a random relative each, Pass objects behind `front`, group `clouds` max 2 and min `ByValue(weather: 1 below 2, 2 from 2)`: one always (2 from weather 2) on its way, a cloud starts without waiting for its pause when the group is below its minimum (the old counter, present); long pauses (60-300 s each over ten clouds): over 30 simulated minutes at weather 0 or 1 one cloud is up 61 % of the time and two 39 %, from weather 2 two 99.8 % (the one-step gap after a crossing ends); not at night |
| M4 | birds | bird_mix rows 0-1 (seed 19), every 8-25 s, light and dry only | changed: `od.birds` rows 0-1 seed 19, Pass objects, the old pause x 12 per kind, one at a time; light and dry only |
| M5 | overcast | scenery.overcast: weather >= 2 band rows 0-2 (light) / 0-4 (heavy), colours by time of day, sliding | changed: `od.overcast` map states (light / heavy x day / evening / night); the sideways slide replaced by a slow lighter crest |
| M6 | tint | scenery.tint: night / evening / morning / overcast veils over the whole scene | present: `od.tints` (z 20): night / evening / morning / overcast veils at the old colours and strengths, 3 s fade |
| M7 | precipitation | rain streaks (light / dense), snow in winter (light / dense), one layer over everything | changed: `od.precip` particles over the whole width at three depths (far behind the treeline, middle and near in front); new: the middle snow plane lies on the treeline tops 20-40 s |
| M8 | lightning | weather >= 5, not winter: three strikes (right, left, far) with brightness +6 | changed: `od.lightning` (events `flash_r`, `flash_l`, `flash_far`, bolts behind the treeline, linked light over everything, brightness +6 / +3) |
| M9 | brightness | day +1, night -1, weather >= 4 another -1 | present: `od.levels` |
| M10 | cap | at most 4 crossings at once (counter `all`) | present: group `all` (min 1, max 4) over the clouds and the birds, each also in its own group (`clouds`, `birds`); the dragonfly is a hovering object, alive all the time, and is not counted |

## The new scene (scene v2)

Layers by z: sky 0 / clouds 1 (objects) / overcast 2 / bolts 4 / rain-far 5 / front 6 / glints 7 / dragonfly 8 /
birds 9 / rain 11 / tints 20 / light 22. Variables `flash_r`, `flash_l`, `flash_far`. Warmup 40 s. Estimated cost
~1.36 ms per frame (budget in tests/core/test_scenes.py: 2.8 ms). Lint: clean.

Since 2026-12-22 (owner: it snowed over a green pond; then all scenes reviewed for the seasons and the time of day):
- the sky is the shared `od.sky` (a low sun over the wood, stars and the moon at (10, 0) at night), the ground `od.ground` +
  `dusk` over the glints; the old whole-scene tints (M6) are gone. The dips of the treeline are open sky;
- four seasons: spring (fresh green, pads alone), summer (the old drawing), autumn (a wood in many colours, faded banks,
  dry reeds, yellowed pads), winter (pale ice, snowy banks and wood, no glints); the dragonfly in spring and summer only;
- the glints no longer fall on the reed at (12, 7).
Layers now: sky 0 / clouds 1 / overcast 2 / moon 3 / bolts 4 / rain-far 5 / ground 6 / glints 7 / dusk 8 / dragonfly 9 /
birds 10 / rain 20 / light 22.
