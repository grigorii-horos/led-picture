# rainbow: inventory of the old scene (generators/13x11/rainbow.py, before scene v2)

Old: one Anim base whose segments form a weather graph (rain -> clearing -> clear -> rainbow in / rainbow / rainbow
out -> clear -> clouding -> rain), every frame rendered whole (100 ms), plus a bird overlay allowed only in the dry
segments. The "check" column is filled in after the rewrite (present / changed: how / dropped: why).

## Values used

| key | values | what reacts |
|---|---|---|
| `time`, `season`, `moon`, `weather`, `away`, `vacuum`, `heating` | - | none: the scene runs its own weather and ignores the values (it uses no scenery.py pieces) |

## Elements (static drawing)

| # | element | old | check |
|---|---|---|---|
| S1 | sky | gradient (35,120,255) -> (160,215,255) over rows 0-8 | present: layer `sky` (z 0), the old clear sky on the sky pixels, pixel for pixel |
| S2 | sun | at (1,1), a small warm spot (255,240,170) (gaussian .8) | present: layer `sun` (z 1): a veil over the sky solved per pixel (alpha = the old sun weight, or more where the saturated colour needs it), so sky + sun is the old pixel (max error < 1 LSB) |
| S3 | rainbow | five bands red / orange / yellow / green / blue (outer to inner) on an arc centred (6, 12.5) below the bottom edge, radii 6.5..10.5, soft edges, .8 strength; the sky inside it lighter (200,230,255) x .25 | present: layer `rainbow` (z 2), solved the same way over the sunny sky: bands and the lighter inside exact (max error < 1 LSB) |
| S4 | meadow | a wavy line about row 8.4, wet green (70,190,50) -> (35,140,40), four flowers (2,9), (5,10), (9,9), (11,10) | present: layer `meadow` (z 5), the old undimmed meadow with its flowers, pixel for pixel |
| S5 | cloud bank | 22 px wide, wavy soft edges, grey (175,180,195) -> (95,100,125) downwards; covers the sky while it rains | present: layers `bank-0..2` (z 3): 22 map states, one per position of the bank's left edge (-5 covering .. 16 gone), each the old cloud laid over the clear sky (alpha = the old cover, so it crossfades cleanly; error < 1 LSB over the plain sky) |
| S6 | shade | the meadow under the bank darker (x .65) | present: layers `shade-0..2` (z 6) with the same 22 positions: the least dark veil per pixel that turns the meadow into the old dimmed one (exact) |

## Motion and behaviour

| # | element | old | check |
|---|---|---|---|
| M1 | rain | 5.6 s loops, repeated (rain 2 : clearing 1, ~17 s on average); drops (200,220,255) x .75 with a short tail, 5 and 7.5 px/s, one or two per column, only under the bank, not over the meadow | changed: particles, one source per column (13), 0.5 drops/s each at 5 and 7.5 px/s (two planes), the old colour at .75 / .45; a column rains only while the bank covers it (its `when` is the bank position at which the old cover of that column drops below .5); the drops fall behind the meadow (layer `rain` z 4 under `meadow`), over the clouds as before; no tail pixel (a particle is one dot). The rain lasts 6-28 s (counted only while it rains: the event's condition is `!clear`) |
| M2 | clearing | 10 s: the bank drifts off to the right (eased), the rain stops column by column as it leaves and fades, the sun comes out in the second half | changed: variable `clear` rises 0 -> 1 over 10 s (the event's rise); the bank state is picked by `clear` along the old eased slide (thresholds from the inverse of the old smoothstep), a pixel a state, 300 ms crossfades between neighbours, the three layers of a part overlap by one position so the handover shows the same picture; the rain stops column by column as the bank leaves; the sun fades in over 6 s from `clear` .4 (the old second half) |
| M3 | clear | 5 +- 3 s, then clear 1 : rainbow 3 : clouding 1 (a dry spell of about two minutes with a few rainbows on average) | changed: the dry spell is the event's hold, 30-80 s |
| M4 | rainbow | fades in 8 s, stays 9 +- 5 s (repeated 1 : 1), fades out 6 s; only while it is clear; not every time | changed: variable `bow` by an event tried every 5-12 s while fully clear and no rainbow is up, chance .25, held 8-24 s; the layer fades in and out over 7 s (old 8 s in, 6 s out) and only while fully clear (it fades out when the clouds start back). Some dry spells have none, some have one or two |
| M5 | clouding | 10 s: the bank comes back from the left (eased), the sun fades, the rain starts in the second half | changed: `clear` falls 1 -> 0 over 10 s: the bank slides back the way it went (it comes back from the right, the old one came round from the left: one variable cannot tell clearing from clouding), the sun fades out below .4, each column rains again as soon as the bank covers it |
| M6 | birds | pair left -> right row 2, pair right -> left row 1, swallow left -> right row 3, flock right -> left row 1, every 8-20 s, only in the dry segments (clear, rainbow) | changed: the four old crossings (`ledlib.birds`, the old kinds, rows and seeds) as Pass objects (`od.birds(specs=...)`, either way, 32-80 s pause each, one at a time) on `birds` (z 7), only while fully clear (`clear>0.99`) |

## The new scene (scene v2)

Layers by z: sky 0 / sun 1 / rainbow 2 / bank-0..2 3 / rain 4 / meadow 5 / shade-0..2 6 / birds 7. Variables `clear`
(the weather), `bow` (the rainbow). 25 condition literals of the 32 allowed (21 bank thresholds). Warmup 20 s (it starts
somewhere in its weather). Estimated cost ~0.30 ms per frame (budget in tests/core/test_scenes.py: 0.6 ms).

Lint: `halfpixel` warnings on `shade-*` are false positives (a shade veil over the opaque meadow, not a line), as on
`dusk` in the other scenes. The scene still ignores the standard values (time, season, weather...), as the old one did.
