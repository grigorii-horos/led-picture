# aquarium: inventory of the old scene (generators/13x11/aquarium.py, before scene v2)

Old: an Anim with a 24 s base loop (240 frames x 100 ms: water, light rays, weed, coral, pebbles, sand) and random
layers: three fish layers and two bubble layers (clips). The "check" column is filled in after the rewrite (present /
changed: how / dropped: why).

## Values used

| key | values | what reacts |
|---|---|---|
| `time`, `season`, `moon`, `weather`, `away`, `vacuum`, `heating` | - | none: an aquarium, no scenery.py pieces, no `when` anywhere |

## Elements (static drawing)

| # | element | old | check |
|---|---|---|---|
| S1 | water | teal (40,210,220) -> blue (10,60,190) by y/10 | present: layer `water` (z 0), pixel for pixel |
| S2 | sand | row 10 (230,200,130) | present: layer `water`, pixel for pixel |
| S3 | coral | pink / orange pixels at (8-10, 8-9) | present: layer `decor` (z 3, in front of the rays and the weed as before), pixel for pixel |
| S4 | pebbles | (3,10) white, (5,10) orange, (7,10) violet, (12,10) yellow | present: layer `decor`, pixel for pixel |
| S5 | weed | three stalks: x 1 from row 4, x 2 from row 6 (lighter (90,220,70)), x 11 from row 5, green (40,190,60), down to row 9 | present: three Still sprites on layer `weed` (z 2), the old stalks and colours; at rest (no bend) pixel for pixel |

## Motion and behaviour

| # | element | old | check |
|---|---|---|---|
| M1 | light rays | slanted rays sin((x + .5 y) .8 - a)^8 towards (150,240,255) x .25 (1 - y/10), about 8 px apart, drifting right once per 24 s | changed: the old ray profile (cos^8 across, the old slant and fading strength, sampled 8 x 4 per pixel) as one veil sprite, a Pass object drifting right at .26-.4 px/s (the old .33), up to three at once, each waiting 5-40 s: the rays come at random spacing instead of every 8 px |
| M2 | weed sway | each stalk bends .6 sin(2a + x) x (9.5 - y)/5 (more at the top), 12 s, sampled on whole pixels (the tips step a pixel at the extremes) | changed: each stalk is a sprite of 48 phases with the old bend curve, its own period (11, 12, 13 s instead of one 12 s for all), split between two pixels by where the stalk is (it sways smoothly; the old ones stepped a whole pixel at the extremes, so the short stalk at x 2 now sways too) |
| M3 | fish layer 1 (big) | clownfish left to right (row 2.5, 24 s), clownfish right to left (3.5, 20 s), blue tang left to right (4.0, 22 s); 7-pixel fish (head, white stripe, body, tail), one at a time, pause 1-8 s | present: layer `fish-1` (z 4), the three old crossings (rows, directions, seconds) as Pass objects in group `fish-1` (one at a time), each waiting the old pause x 3; the white stripe is a warm white now (lint: pure white) |
| M4 | fish layer 2 (big) | yellow right to left (5.8, 24 s), yellow left to right (6.5, 26 s), blue tang right to left (5.0, 21 s); one at a time, pause 2-10 s | present: layer `fish-2` (z 5), the three old crossings, group `fish-2` (one at a time), pause x 3 |
| M5 | fish layer 3 (small) | red-blue small left to right (8.0, 12 s) / right to left (7.2, 11 s), pink-violet small left to right (7.6, 10 s) / right to left (1.5, 13 s); 4-pixel fish, one at a time, pause 1-6 s | present: layer `fish-3` (z 6), the four old crossings, group `fish-3` (one at a time), pause x 4 |
| M6 | fish motion | whole pixels, mirrored swimming left, bobbing .35 px over 8 s (each its own phase), entering and leaving fully off-screen | present: whole pixels (snap), flip when swimming left, the bob as a path of points every .5 s on the old .35 px / 8 s sine with the old phases, from fully off-screen to fully off-screen |
| M7 | bubbles at the coral | a column of 3 (x 9.5, 6 s) or 2 (x 9.7, 5 s) bubbles (220,250,255) x .8, every other pixel, rising from row 9 to 1.5 at ~1.8 px/s, swaying .4 px, fading in .4 s and out 1.2 s; pause .5-4 s | changed: particles from the coral (Rect x 9, row 9), .9 a second while variable `bub_c` is up (an event every 6-12 s, held 2.3-3.3 s: 2-3 bubbles, the old columns), rising 1.65-1.95 px/s, swaying .4 px, fading in .4 s, living 3.8-4.6 s (fading out over the last quarter, ~1 s); smooth dots |
| M8 | bubbles on the left | a column of 2 at x 3.5 (6.5 s), pause 6-20 s | changed: particles at x 3, .7 a second while `bub_l` is up (every 20-45 s, held 2.2-3.2 s: 1-2 bubbles), 1.25-1.45 px/s, living 5-6 s |
| M9 | caps | counter `fish`: at least 1, at most 2; `bubbles`: at most 1 column; `all` (fish + bubbles): at least 1, at most 3 | present: group `fish` (min 1, max 2) over the three fish layers, each fish also in its layer group (one per layer); `bubbles` at most 1: the two bubble events exclude each other (a column starts only while the other is not emitting; its bubbles may still be rising); `all` (1-3) follows from the two: fish 1-2 and at most one bubble column, never more than 3, and the fish minimum of 1 keeps it at 1 (particle sources are not in groups, so there is no group `all`) |

## The new scene (scene v2)

Layers by z: water 0 / rays 1 (Pass veils) / weed 2 (3 phased sprites) / decor 3 / fish-1 4 / fish-2 5 / fish-3 6 /
bubbles 7 (particles). Variables `bub_c`, `bub_l`. Warmup 60 s. Estimated cost ~377 us per frame (budget in
tests/core/test_scenes.py: 800 us). Lint: clean. Dropped: nothing.
