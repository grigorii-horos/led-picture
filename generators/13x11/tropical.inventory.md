# tropical: inventory of the old scene (generators/13x11/tropical.py, before scene v2)

Old: an Anim with a 60 s base loop (600 frames x 100 ms: sky, sun, sea with the sun's path, beach with the wash, the
palm swaying), a front plane (the palm in front of the clouds and the sail), and random layers: two pink cloud layers,
a sailboat on the horizon, seagulls. The "check" column is filled in after the rewrite (present / changed: how /
dropped: why).

## Values used

| key | values | what reacts |
|---|---|---|
| `time`, `season`, `moon`, `weather`, `away`, `vacuum`, `heating` | - | none: a fixed sunset, no scenery.py pieces, no `when` anywhere |

## Elements (static drawing)

| # | element | old | check |
|---|---|---|---|
| S1 | sky | rows 0-4: purple (120,40,210) -> pink (255,70,190) -> orange (255,140,20) | present: layer `sky` (z 0), pixel for pixel |
| S2 | sun | gaussian (sigma .9) at (9,3) towards (255,240,150) | present: layer `sky`, pixel for pixel |
| S3 | sea | from row 5: turquoise (0,170,175) -> (40,225,200) | present: layer `sea` (z 2), pixel for pixel |
| S4 | sun path | gaussian about x 9 (wider towards the viewer) towards (255,170,60) x (.35 + .3 ripple) | present: layer `sea` at the mean ripple (.5); the ripples are M1 |
| S5 | beach | below the diagonal shore 7.3 + .17 x (rows 8-10 at x 0, row 10 at x 12), sand (255,225,90) -> (250,205,80) | present: layer `sea`, pixel for pixel (dry sand at rest) |
| S6 | palm | trunk (70,35,10) of 10 pixels from (1,10) to (4,4), crown (4,3), five fronds of pixel chains (15,60,20), a dark silhouette | present: layer `palm` (z 6), its middle state pixel for pixel (the tips are M4) |

## Motion and behaviour

| # | element | old | check |
|---|---|---|---|
| M1 | sun path ripples | ripples sin(2.3 row - a + .7 x) drifting towards the viewer, 3 s period | changed: every sun-path pixel is a colour flicker over three old colours (ripple .1 / .5 / .9) on its own rhythm (1.5-3 s), and two brighter crests (+25 %, +20 %, 2 px wide) run down the path at .9 and 1.15 px/s (the old ripples drifted towards the viewer at about .9 px/s): no longer one regular sine pattern |
| M2 | wash | every 6 s a wave runs up the sand (quick in, 1.8 s, slow out, 4.2 s) by .55-1.25 px (each wave different): water (40,225,200) -> (150,240,220) up the sand with a foam edge (255,235,200) x .7 | changed: variable `wash` by two events: a wave every 5.6-6.6 s up to .85 px and one every 9-21 s up to 1.25 px (rise 1.8 s, fall 4.2 s, the old shape but linear); when they meet the bigger one wins, so the reach varies (.85-1.25, the old .55-1.25: no really small ones). Layer `wash` (z 4) shows the old wash picture (water gradient + foam edge) for 1.2 / 1.0 / .8 / .6 / .4 / .2 px, picked by `wash`, crossfading 250 ms |
| M3 | wet sand | where the wash reached within the last 4 s (receding as it dries) the sand is darker (190,120,40) x .55 | changed: layer `wet` (z 3): the old wet sand for the same six reaches, picked by `wash` but crossfading over 2.5 s, so the wet patch follows the wash up and lags behind it as the wave goes back, then dries (the old: a 4 s linear drying of the reach) |
| M4 | palm sway | the last two pixels of each frond shift by whole pixels: right when .35 sin(4 s) + .15 sin(1.6 s) > .25, left below -.3 (crisp) | changed: variables `lean_r` / `lean_l` by events (each every 2-5 s while the other is not up, held .5-1.6 s / .5-1.4 s): the palm layer shows its right / left / middle state (the old tip positions, whole pixels, 100 ms crossfade, as the old frame fades), at random instead of the two-sine rhythm; about a quarter of the time each way, as before |
| M5 | pink clouds | layer a: long (row 1.2, 40 s) and short (2.3, 28 s) pink (255,160,215), each with a relative, pause 2-10 s; layer b: high (.6, 50 s) (255,180,225) with a relative, pause 8-25 s; left to right; over the sky only, behind the palm | present: `od.crossings` + `od.relatives`: the old clouds and their relatives (same seeds), Pass objects left to right on layer `clouds` (z 1, behind the palm), one of layer a and one of layer b at a time (groups `clouds-a`, `clouds-b`), each waiting the old pause x its layer's number of clouds |
| M6 | sailboat | 2 x 2 (sail (255,230,200) on row 4, hull (60,30,40) on row 5) on the horizon, whole pixels, 45 s left to right or 55 s right to left, pause 20-60 s, behind the palm | present: `od.crossings`: the two old crossings (45 s left to right, 55 s right to left), whole pixels, on layer `sail` (z 5, behind the palm), one at a time, each waiting 40-120 s (the old pause x 2) |
| M7 | seagulls | bird_mix rows 0-2 (gull, single, pair, big, flock), dark (20,18,24), seed 17, one at a time every 10-30 s, in front of the palm | present: `od.birds` with the old kinds, rows, seed, dark colour, one at a time, the old pause x 12 per crossing, on layer `gulls` (z 7, in front of the palm) |
| M8 | caps | counter `clouds`: at least 1, at most 2; counter `all` (clouds, sail, gulls): at least 1, at most 3 | present: group `clouds` (min 1, max 2) and group `all` (min 1, max 3, over clouds, sail and gulls); the clouds are in `clouds` and `all`, the sail in `sail` and `all`, the gulls in `birds` and `all` (an object is in at most two groups), so the old one-of-each-cloud-layer cap is gone (two clouds of one layer may show together); below a minimum something starts without waiting for its pause |

## The new scene (scene v2)

Layers by z: sky 0 / clouds 1 / sea 2 (path flickers, two ripple crests) / wet 3 (6 states) / wash 4 (6 states) /
sail 5 / palm 6 (3 states) / gulls 7. Variables `wash`, `lean_r`, `lean_l` (4 events). Warmup 40 s. Estimated cost
~369 us per frame (budget in tests/core/test_scenes.py: 800 us). Lint: clean. Dropped: nothing (the old front plane's
artefact, where a palm pixel left empty by the sway hid the clouds, is gone: the palm layer holds only the palm).
