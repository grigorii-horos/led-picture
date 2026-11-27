# sea-sunset: inventory of the old scene (generators/13x11/sea-sunset.py, before scene v2)

Old: an Anim with a 12 s base loop (120 frames x 100 ms, 100 ms crossfades: sky, clouds, sun, sea, surf, lighthouse,
beam) and two random layers: the sailboat (a clip either way) and the seagulls (bird_mix crossings). The "check"
column is filled in after the rewrite (present / changed: how / dropped: why).

## Values used

| key | values | what reacts |
|---|---|---|
| `time`, `season`, `moon`, `weather`, `away`, `vacuum`, `heating` | - | none: a fixed sunset, no scenery.py pieces, no `when` anywhere |

## Elements (static drawing)

| # | element | old | check |
|---|---|---|---|
| S1 | sky | rows 0-5: (70,55,160) -> (255,145,75) by (y/6)^1.8 | present: the sky sprite on layer `sky` (z 0), the old pixels (its 40 phases are M1) |
| S2 | sun | gaussian (sigma .8) at (7,5) towards (255,240,170), a glow r 4 (y x 1.3) towards (255,200,110) x .2 | present: in the sky sprite, pixel for pixel (the glow breathes, M1) |
| S3 | sea | rows 6-9: (45,95,205) -> (12,45,150) towards the shore | present: layer `sea` (z 2), the old pixels at a calm sea (wave 0); the waves are M3 |
| S4 | sun path | gaussian band about x 7 (wider towards the shore) towards (255,200,80) x (.6 - .08 row) | present: layer `sea`, the old band at its mean shimmer (.75); the shimmer is M4 |
| S5 | sand | row 10 (230,190,110) | present: layer `sea`, row 10, pixel for pixel |
| S6 | lighthouse | rock (70,60,60) x 0-2 rows 9-10 (a slope), tower x 1 rows 6-8 red / cream / red, lamp (1,5) amber (210,150,60) | present: layer `lighthouse` (z 6), pixel for pixel (the steady halo on the rock included) |
| S7 | lamp halo | gaussian around (1,5) towards (255,235,160) x .25 (not on the tower) | present: the steady halo (flash 0) is in the sky, sea and rock pixels, pixel for pixel; its growth is M7 |

## Motion and behaviour

| # | element | old | check |
|---|---|---|---|
| M1 | sunset warmth | the sky warms towards (255,160,90) by .15 x (y/6) and the glow by .06, a 12 s sine | present: the sky is a Still sprite of 40 phases x 300 ms (12 s, the old period), each phase the old sky at that breath, exact |
| M2 | clouds | three clouds with a dark belly (100,55,105) and a lit rim (255,170,120) at rows 1.3 / 2.5 / .4, drifting right 13 px per 12 s, wrapping over 15 px (always all three, a jump at the wrap) | changed: the three old clouds (rows, sizes, belly and rim as one veil, sampled 8 x 4 per pixel) are Pass objects drifting right at .92-1.25 px/s (the old 1.08 +- 15 %), each waiting 0-6 s before it comes again, so usually two or three are up and their spacing changes; they enter and leave fully outside the canvas (no jump at a wrap) |
| M3 | waves | three sines (4 s, 6 s, 3 s) running towards the shore, denser there: crests towards (130,185,255), troughs towards (5,25,100) | changed: every sea pixel is a colour flicker over five old colours (trough .. crest at the old weights, the sun path's shimmer coupled to it), on its own three-sine rhythm of 2.5-5 s; a swell (wave, +18 %, 3 px wide) runs down to the shore at .7 px/s. The old interference pattern of three sines is gone (the pixels are no longer in step) |
| M4 | sun path shimmer | the band's strength x (.75 + .35 sin(2.4 row - 4a)) and a glint running down the path every 3 s | changed: the shimmer moves with each path pixel's flicker (M3); the glint is a wave crest running down the path's middle column (x 7) at 1.33 px/s (the old 4 rows per 3 s), to the old glint colour |
| M5 | surf | two foam lines (250,248,240) alternating up and down rows 9-10 every 6 s (row 10 foamy most of the time, row 9 at the turns), the wet sand on row 10 darkening towards (170,130,80) x .4 behind them | changed: variable `surf` by two events (a full wave every 5-8 s: up in 1.8 s, held .2-.7 s, back in 2.8 s; a smaller one, .6, every 9-16 s); the foam line (layer `foam`, the old colour at .6-.75, uneven along the shore, fizzing: flicker .3) appears at the water's edge (row 9) and moves with `surf` onto the sand (row 10, layer dy) and back, then dissolves (400 ms); the sand behind it turns wet (layer `wet`, the old wet colour, solved over the sand) once the wave is past .6 and dries over 2.5 s. Row 10 is no longer foamy most of the time: the waves come and go |
| M6 | lighthouse beam | the beam sweeps from the lamp over the sky (x .5) and the sea (x .25), 2 turns per 12 s, hidden while it faces away | present: layer `light` (z 7): a Still sprite of 75 phases x 80 ms (one 6 s turn, the old speed), each phase a veil solved so that over the scene at rest it gives the old frame with the beam exactly; over a moving wave or a cloud it is a veil (lighter by the same amount) |
| M7 | lamp flash | when the beam faces the viewer the lamp flashes soft and long to (255,250,210), the halo grows (sigma .8 -> 1.5, .25 -> .65) | present: in the same sprite (the lamp pixel and the halo at the old flash curve sin^6) |
| M8 | sailboat | 3 x 3 (sail of two rows, dark hull on row 6), whole pixels, 24 s across 13 px (.54 px/s), from fully outside to fully outside; after a pause of 12-48 s: right-to-left 2 : left-to-right 1 : another pause 1; drawn over the lighthouse | changed: two Pass objects (the old right-to-left and left-to-right sprites, whole pixels, .54 px/s, from x -3 / 13 fully outside) in group `ships` (1 at a time), the right-to-left one waiting 20-80 s, the other 50-160 s (twice as often, as the old 2 : 1); the boat now sails behind the lighthouse (the old one was drawn over it) |
| M9 | seagulls | bird_mix rows 0-2 (gull, single, pair, big, flock), dark (20,18,24), seed 8, 12 crossings, one at a time, every 12-35 s | present: `od.birds` with the old kinds, rows, seed and colour (dark), one at a time, the old pause x 12 per crossing (now also with any values: `when` none) |
| M10 | caps | counter `all` (ship and gulls): at least 1, at most 2 on screen | present: group `all` (min 1, max 2) over the two boats and the gulls, each also in its own group (`ships`, `birds`: one at a time); below the minimum a boat or a gull starts without waiting for its pause |

## The new scene (scene v2)

Layers by z: sky 0 (sprite) / clouds 1 / sea 2 (flickers, swell, glint) / wet 3 / foam 4 (dy by `surf`) / ship 5 /
lighthouse 6 / light 7 (beam sprite) / gulls 8. Variable `surf` (2 events). Warmup 40 s. Estimated cost ~515 us per frame
(budget in tests/core/test_scenes.py: 1100 us). Lint: clean. Dropped: nothing.
