# sakura: inventory of the old scene (generators/13x11/sakura.py + tools/lib/scenery.py, before scene v2)

Read from the old generator (400 frames x 100 ms, a 40 s loop, segments by values) and the scenery helpers it calls
(`moon`, `overcast`, `tint`, `precip` -> `thunder`, `levels`). The "check" column is filled in after the rewrite
(present / changed: how / dropped: why).

## Values used

| key | values | what reacts |
|---|---|---|
| `season` | spring (default: no value or anything else) / summer / autumn / winter | crown colours, grass colours, flowers (spring, summer), what falls (petals, leaves, nothing), winter branches with snow, snow instead of rain |
| `weather` | 0..5 | 0 calm: petals melt one by one, autumn leaves lie; >=1: spring gust story, crown ripple (breeze), autumn leaves torn off sideways; >=2: rain / snow, overcast band (light), 2 clouds at once, no birds, grey day tint; >=4: dense rain / snow, dark overcast band, strong crown ripple, no autumn leaves fall, moon hidden, brightness -1; >=5 (not in winter): lightning |
| `time` | morning / day / evening / night | tint (night dark blue, morning warm hint), brightness (day +1, night -1), moon (night), no clouds and no birds at night, overcast colours (day / evening / night) |
| `moon` | new / first / full (default) / last | the moon's shape at night |
| `away`, `vacuum`, `heating` | - | not used by this scene |

## Elements (static drawing)

| # | element | old | check |
|---|---|---|---|
| S1 | sky | gradient (70,140,255) top -> (190,225,255) at row 8 (screen colours), the same for every time of day (the tint does time) | present: one map state of layer `sky`; the time of day comes from the tints as before |
| S2 | ground | level grass from row 8, a small hill on columns 0-2 from row 7 (`TOP`), grass gradient per season over 2.5 rows | present: layer `ground`, one map state per season |
| S3 | trunk | column 6 rows 5-8 + (5,5), (7,5), (8,4), brown (70,38,28) | present (in `ground`) |
| S4 | crown | ellipse centre (6, 3.3), radii 4.4 x 2.9, three colours per season mixed by a fixed pattern + a fixed ripple tint; outline never moves; none in winter | present: layer `crown`, a map state per season (none in winter), the fixed pattern + ripple at rest; the outline never moves |
| S5 | flowers | 7 whole pixels on the grass, spring and summer only | present (spring and summer states of `ground`) |
| S6 | winter tree | bare branches `BARE` (brown) with snow `SNOW_ON` lying on them | present (winter state of `ground`) |
| S7 | far hill | `far_hill == hill`: its colour never shows | dropped: it never showed |

## Motion and behaviour

| # | element | old | check |
|---|---|---|---|
| M1 | spring petals | 10 per 40 s, from the crown 1-3 px aside, fall 6 s with a small sway, whole pixels, land on grass cells x 2..10 (not flowers, trunk, next to the crown), never touching; two versions of the story (other cells / order), picked at random | changed: a particle source over the crown (rows 2-5, x 2..10), 0.3/s (the old 10 per 40 s), falls 0.75-1.2 px/s with a 0.3 px wobble, whole pixels; lands `scatter` on the same field cells (a surface, at most 10 lying). Petals may now touch; the two fixed versions are gone (every run is random). Each petal takes one of the two old colours (air / grass) at spawn instead of changing colour as it lands |
| M2 | crown darkens before a petal / leaf comes off | 0.8 s | changed (11b): the petal or leaf itself fades in over 0.6-1 s where it comes off the crown (`fade_in_ms`; torn-off ones 0.2-0.4 s, autumn wind leaves 0.3-0.5 s) instead of the crown pixel darkening |
| M3 | spring in calm (weather 0) | petals lie 22 s, then each fades 3 s on its own (one by one) | present: each petal lies 16-26 s, then melts over 3 s on its own |
| M4 | spring in wind (weather >= 1): gust | petals pile up, at 33 s a 5 s gust blows them all away (up and right), 6 more petals torn off the crown, crown ripple shifts, light grass waves, 5 thin wind streaks race left -> right | changed: event `gust` every 25-45 s while weather >= 1 (not in autumn): rises over 1.5 s to 8, holds 1.5-2.5 s, falls over 2 s. Lying petals take off (relaunch above 1), up (relaunch velocity -1..-2.5 px/s) and right (drift 2 x gust px/s), as before; a second source tears petals off the crown (rate 0.25 x gust); a wave runs over the crown and the grass (strength by gust); the streaks are back (11b): five Pass objects on rows 1, 2, 3, 6, 9, a 4-px light line fading to the tail (alpha .45 at the head), entering one after another while gust > 5, each keeping the speed it was born with (gust + 1.6..3 px/s, `speed_at='spawn'`), so they leave after the gust instead of crawling |
| M5 | autumn leaves, calm (weather 0) | fall straight down from the crown's lowest pixel over their cell, lie 22 s, fade 3 s one by one; the picture starts with leaves already lying | changed: a source on the crown's bottom row falls straight down (no wobble), 0.28/s, lies 16-26 s, melts 3 s; the warmup (40 s) starts the picture with leaves lying |
| M6 | autumn leaves, light wind (1..3) | torn off the crown and carried sideways across in 3.2 s, none lie | changed: a second source in light wind: from the crown, carried right at 4-5.5 px/s by the weather, out of the picture; new: leaves already lying when the wind rises are torn off sideways too (relaunch by weather) |
| M7 | autumn leaves, strong wind (>= 4) | none fall | present: no source at weather >= 4; leaves lying from the calm are torn away |
| M8 | summer, winter | nothing falls (the spring gust story still ran in summer / winter, with no petals: crown ripple shift, grass waves, streaks) | present: summer and winter get the gust (waves, streaks) with nothing falling |
| M9 | wind in the crown | layer `leaves` (not winter): weather 0 none; 1..3 a brightness ripple (amp .16, 4 s); >= 4 stronger and faster (amp .28, 2 s) | changed: a wave crest running right over the crown (strength 0 / .16 / .2 / .28 by weather, speed 2.5-5 px/s) plus a per-pixel flicker by weather (.1-.22): one crest at a time instead of a sine pattern (gap 3) |
| M10 | clouds | two layers: big (row 1.3, 40 s) / small (row 2.6, 26 s) every 3-14 s, high (row 0.4, 45 s) every 8-25 s, each also a random relative; at most 1 at once, 2 when weather >= 2; not at night; behind the tree | changed: six Pass objects (the three clouds and three random relatives), group `clouds` max 1 (2 when weather >= 2), each waits 20-90 s, speed +-15 %, either direction; not at night; on a layer behind the tree |
| M11 | moon | 2x2 at (11, 0), night and weather < 4; full / first (left dim) / last (right dim) / new (none); the night tint leaves it bright | changed: the moon is its own layer below the rain (11b: the drops pass in front of it) and so under the night tint; a light sprite per phase on the top `light` layer adds back what the tint takes (the old `lit` exception), so it stays as bright as before; under the light overcast (weather 2-3) it is dimmed (.35); hidden at >= 4 |
| M12 | overcast band | weather >= 2: light (2-3) rows 0-2 alpha .75, heavy (>= 4) darker rows 0-4 alpha .95; colours for day / evening / night; drifts sideways (a screen per 80 s); behind the tree, over the moon | changed: six map states (light / heavy x day / evening / night) of the old band; the sideways slide is replaced by a slow lighter crest (wave 0.6 px/s) |
| M13 | birds | 12 crossings of mixed kinds (single, pair, flock, swallow, big, crow, sparrows, geese, gull, plane) on rows 0-2, every 10-30 s, only `!time=night+!weather>=2`; whole pixels, own wing beats | changed: the same 12 kinds as Pass objects (sprites with their wing-beat phases, whole pixels, the plane with a trail), group `birds` max 1, each waits 120-360 s so that together one crosses about every 10-30 s; mirrored when flying left |
| M14 | tint | night (5,10,40) .3, morning (255,220,170) .07, grey day (130,140,160) .35 when weather >= 2 (not night / evening / morning); the evening entry (70,30,80) .35 is commented out by accident in `scenery.TINTS`, so the old scene had no evening tint | present; the evening tint is back (a slip in the old table, see the report) |
| M15 | precipitation | weather >= 2: rain (2-px streaks) light 11 streaks / 125 ms per row, heavy (>= 4) 20 / 85 ms; winter: snow, light 10 flakes 0.5 px/s, heavy 20 flakes 1 px/s, sway .35; one layer in front of everything; owner: the light rain looked to fall only in the middle | changed: particles over the whole width at three depths: far (behind the tree, dim, 0.7x speed), middle, near (1.3x); rain 9 / 12 / 22 / 25 per s at weather 2 / 3 / 4 / 5, 8-11 px/s, slanting with the weather; snow 1.3 / 1.6 / 2.8 per s, 0.5-0.9 px/s, sway .35; drops are moving dots, not 2-px streaks |
| M16 | lightning | weather >= 5, not winter: every 3-12 s one of three strikes (bolt right, bolt left, far: glow only), four steps (flash 70 ms, fade 180 ms, second flash 60 ms, fade 400 ms) with brightness +6 / +1 / +4 steps; on top of everything | changed (11b): three events, one variable each (`flash_r`, `flash_l`, `flash_far`, every 9-36 s while weather >= 5, not in winter): up to 6 at once, held 70 ms, back over 650 ms. While > 3 the bolt (a Still object on the `bolts` layer, behind the tree, in front of the overcast) shows; linked full-picture glow sprites (the old glow, blend light, on the top `light` layer) add light over everything in two levels (> 4, > 0.5); the scene brightness follows the variable (+6 steps at the peak, +3 for the far glow). The double flash is one flash with a decay (events cannot be sequenced) |
| M17 | brightness | day +1, night -1, weather >= 4 another -1 | present: brightness ByValue time and weather |

## Layers (old order, bottom to top)

base (sky + ground + tree + petals, the 40 s story) / clouds-a / clouds-b / moon / overcast / front plane (tree, hills: in
front of clouds, moon, overcast) / leaves (ripple) / birds / tint (z 90) / precip / lightning overlay.

## Events

The gust (spring, weather >= 1, every 40 s of the loop), petals / leaves on a schedule, cloud and bird crossings at random
pauses, lightning at random pauses.

## The new scene (scene v2)

Layers by z: sky 0 / clouds 1 (objects) / overcast 2 / moon 3 / bolts 4 (lightning bolts) / rain-far 5 (far
precipitation plane) / ground 6 / crown 7 / wind 8 (gust streaks) / parts 9 (petals, leaves) / birds 10 / rain 11 / tints
at 20 / light 22 (the moon's lift, the lightning glow). Variables `gust`, `flash_r`, `flash_l`, `flash_far` (events).
Warmup 40 s. Estimated cost ~1.55 ms per frame (budget in tests/core/test_scenes.py: 3.1 ms).

Gaps in the scene model (details and proposals: the Task 11 report):
1. (closed in 11b: conditions read variables; the lightning is events + objects.)
2. (closed in 11b: `Pass(speed_at='spawn')`.)
3. A wave is one crest at a time (no repeating crests / phase): the crown ripple is thinner than the old sine pattern.
4. (closed in 11b: `particles(fade_in_ms=...)`.)

Since 2026-12-22 (the review of all scenes for the time of day: the night sky stayed blue): the sky is the shared
`od.sky` (sun, sunrise and sunset, stars), `od.dusk` (z 10) shades the tree, the grass and the petals in the evening and
at night; the whole-scene tints and the moon's lift are gone. Birds 11 / rain 20.
