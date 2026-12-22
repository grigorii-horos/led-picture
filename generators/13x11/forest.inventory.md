# forest: inventory of the old scene (generators/13x11/forest.py + tools/lib/scenery.py, before scene v2)

Old: a stack of Anim layers: a 60 s base in two segments (calm / windy), random crossings for clouds and birds,
squirrel and butterfly segments, scenery.overcast / tint / precip. The "check" column is filled in after the rewrite
(present / changed: how / dropped: why).

## Values used

| key | values | what reacts |
|---|---|---|
| `time` | morning / day / evening / night | the tint over the whole scene (morning warm .07, evening violet .35, night dark blue .3), overcast colours, no clouds at night, no birds / squirrel / butterfly at night, brightness (day +1, night -1) |
| `season` | winter | snow instead of rain (nothing else: the forest is the same all year) |
| `weather` | 0..5 | the wind light always "windy" at >= 4 (the calm segment is not allowed there), clouds up to 2 at >= 2, the grey overcast tint by day at >= 2, overcast band (2-3 light, >= 4 heavy), rain / snow (2-3 sparse, >= 4 dense), no birds / squirrel / butterfly at >= 2, brightness -1 at >= 4, lightning at >= 5 (not winter) |
| `moon`, `away`, `vacuum`, `heating` | - | not used (no moon in this scene) |

## Elements (static drawing)

| # | element | old | check |
|---|---|---|---|
| S1 | sky | gradient (40,125,255) -> (155,210,255) down to row 9; below row 5.5 it fades into a green-blue haze of the forest behind (40,150,120) | present: layer `sky` (z 0), the old picture at rest on the open-sky pixels (rows < 6, not the trees), pixel for pixel |
| S2 | sun | at (3,1): a warm glow (255,225,130) of radius ~1.8 and a bright core (255,240,160) | present: the core in `sky`; the glow is the breathing sprite (M3) |
| S3 | left fir | centre x 2, top row 3, rows 1-1-3-3-5-5 wide, (90,200,60) -> (60,170,45), the top of each tier lit; (0,6) softened towards blue | present: layer `front` (z 6) = the old picture at rest on every other pixel (the firs, trunks, haze rows 6-8, grass), pixel for pixel; the clouds pass between `sky` and `front` as the old front plane did |
| S4 | middle fir | centre x 6, top row 1, deeper green (15,125,40) -> (5,95,30), tiers lit | present: layer `front`, pixel for pixel |
| S5 | big near fir | centre x 13 (off the edge), top row 0, one px wider per tier, darker (15,95,35) -> (5,65,25) | present: layer `front`, pixel for pixel |
| S6 | gap pixel | (4,5) bluer where the two left firs meet | present: layer `front`, pixel for pixel |
| S7 | trunks | (2,8), (6,8), (12,8) (95,45,15) | present: layer `front`, pixel for pixel |
| S8 | grass | rows 9-10, dark (25,95,15) -> (15,75,10) | present: layer `front`, pixel for pixel |

## Motion and behaviour

| # | element | old | check |
|---|---|---|---|
| M1 | wind light | pale green (190,255,150) running right over the crowns (rows < 8), sin^4 crests ~9 px apart; calm .22 at ~.75 px/s; windy .47 at ~1.75 px/s, eased in / out over 4 s | changed: two layers `wind-calm` / `wind-windy` (z 7), each a wave crest of the old colour over the old crown pixels running right, at the old strength and speed (.22 at .75 px/s, .47 at 1.75 px/s, 4 px wide); one crest at a time instead of the sin^4 pattern; the 4 s ease = the layers' 4 s crossfade |
| M2 | calm / windy | 60 s segments: after a calm minute calm 3 : windy 1; at weather >= 4 always windy | changed: variable `windy` by an event every 60 s with chance .25, held 56 s (about the old calm 3 : windy 1 of one-minute segments); `weather>=4` always shows the windy layer |
| M3 | sun glow | breathes: radius 1.8 +- .35, strength .4 +- .08, every 10 s | present: a Still sprite on `sky` (40 phases of 250 ms = 10 s) with the exact old glow colours of the pixels the breath changes (radius 1.8 +- .35, strength .4 +- .08), under the clouds |
| M4 | clouds | two layers (only over open sky, behind the firs): big (row .3) and mid (1.6), pause 2-12 s; high (0) and small (1), pause 6-20 s; each with a random relative; one at a time, two at >= 2; not at night | changed: `od.clouds(specs=...)` with the four old clouds (row, size, seconds) and a random relative each, Pass objects behind `front`, group max 1 (2 at weather >= 2), 8-40 s pause each; not at night |
| M5 | overcast | scenery.overcast: weather >= 2 band rows 0-2 (light) / 0-4 (heavy), colours by time of day, sliding | changed: `od.overcast` map states (light / heavy x day / evening / night); the sideways slide replaced by a slow lighter crest, as in the other scenes |
| M6 | birds | two layers in front of the firs: bird_mix rows 1-2 (seed 6, pause 8-25 s) and rows 0, 3, 4 (seed 7, pause 12-35 s), one bird set at a time, light and dry only | changed: both old sets (`od.birds`, rows 1-2 seed 6, rows 0, 3, 4 seed 7, the old pauses x 12 per kind) as Pass objects on `birds` (z 9, in front of the trees), sharing one group: one bird at a time; light and dry only |
| M7 | squirrel | on the grass (body row 9, tail bobbing at 200-250 ms), 4 px/s; every 25 +- 15 s one of: none, left -> right, right -> left, left -> right with a 2 s stop in the middle (x 7) flicking its tail; light and dry only | changed: a 2 x 2 squirrel sprite (tail up / down per 250 ms = a step) at 4 px/s on the grass: a Pass object either way (mirrored going left), pause 25-90 s; the stop run (left to right, 2 s at x 7 flicking the tail) is three pieces on one clock: the Pass parent shows only its last leg, an attached child 8 px ahead its first leg, a linked sitter the 2 s between (checked frame by frame: continuous); pause 60-170 s; light and dry only (layer `animals`) |
| M8 | butterfly | 1 px, pale yellow / warm white every 200 ms, fluttering on sines between the left trunks (4, 8) for 8 s or at (8.5, 8) for 6 s, fading .8 s; pause 12 +- 8 s (a : b = 2 : 1); light and dry only | changed: two Hover butterflies (whole pixels, the old two colours at 200 ms) dancing between the old spots (x 3-5 between the left trunks, x 8-9 by the middle trunk, rows 7-9) at 1.5 px/s, shown by variables `bfly_a` (8 s, every 14-42 s) / `bfly_b` (6 s, every 40-90 s) with a .8 s fade; one at a time (each event waits while the other is up); light and dry only |
| M9 | animals cap | the squirrel and the butterfly not at once (counter `animals` 1), at most 3 crossings in all | changed: the squirrel runs share the group `animals` (one at a time), the butterflies exclude each other; a squirrel and a butterfly may now show together (the butterfly is a hovering object that is alive all the time, so no group can hold it); the old `all` (at most 3 crossings at once) is present: the group `all` (min 1, max 3) over the clouds, the squirrel runs and the birds, each of them also in its own group (an object may be in two groups) |
| M10 | tint | scenery.tint: night / evening / morning / overcast veils over the whole scene | present: `od.tints` (z 20): night / evening / morning / overcast veils at the old colours and strengths, 3 s fade |
| M11 | precipitation | rain streaks (light / dense), snow in winter (light / dense), one layer over everything | changed: `od.precip` particles over the whole width at three depths (far behind the trees, middle and near in front); new: the middle snow plane lies on the top of every column (fir tops, the grass) 20-40 s |
| M12 | lightning | weather >= 5, not winter: three strikes (right, left, far) with brightness +6 | changed: `od.lightning` (events `flash_r`, `flash_l`, `flash_far`, bolts behind the trees, linked light over everything, brightness +6 / +3) |
| M13 | brightness | day +1, night -1, weather >= 4 another -1 | present: `od.levels` |

## The new scene (scene v2)

Layers by z: sky 0 (+ the glow sprite) / clouds 1 (objects) / overcast 2 / bolts 4 / rain-far 5 / front 6 / wind-calm,
wind-windy 7 / animals 8 (squirrel, butterflies) / birds 9 / rain 11 / tints 20 / light 22. Variables `windy`,
`bfly_a`, `bfly_b`, `flash_r`, `flash_l`, `flash_far`. Warmup 40 s. Estimated cost ~1.52 ms per frame (budget in
tests/core/test_scenes.py: 3.0 ms). Lint: clean.

Since 2026-12-22 (owner: it snowed over green grass; then all scenes reviewed for the seasons and the time of day):
- the sky is the shared `od.sky` (stars and the moon at (9, 1) at night, sunrise and sunset low between the trees), the
  ground `od.ground` + `dusk` over the wind light; the old whole-scene tints (M10) are gone. By day the sun is the
  breathing sprite; it no longer shines at night or in the rain;
- four seasons: spring (fresh grass, three flowers), summer (the old drawing), autumn (faded grass), winter (snow on the
  ground and on the tips and tier ends of the firs, no wind light); the butterfly in spring and summer only.
Layers now: sky 0 / clouds 1 / overcast 2 / moon 3 / bolts 4 / rain-far 5 / ground 6 / wind 7 / dusk 8 / animals 9 /
birds 10 / rain 20 / light 22.
