# campfire: inventory of the old scene (generators/13x11/campfire.py, before scene v2)

Old: one 60 s loop (600 frames x 100 ms) for the fire, sky and smoke, plus clip layers for sparks. The "check" column
is filled in after the rewrite (present / changed: how / dropped: why).

## Values used

None: the old scene reacts to no value (`time`, `season`, `moon`, `weather`, `away`, `vacuum`, `heating` are all
ignored). It is always dusk.

## Elements (static drawing)

| # | element | old | check |
|---|---|---|---|
| S1 | sky | dark blue dusk gradient (8,22,100) top -> (20,50,135) at row 7.5 | present: layer `land` |
| S2 | field | green, from row 8: (22,85,20) -> (14,65,14) | present: layer `land` |
| S3 | logs | two crossed logs on rows 8-9, columns 3-9, (95,45,20) | present: layer `fire` (flickering, M2) |
| S4 | stars | 5 pixels (1,1), (4,0), (3,3), (12,2), (11,5), half-way to (255,240,200) | present: layer `land` |

## Motion and behaviour

| # | element | old | check |
|---|---|---|---|
| M1 | flame | from row 8 up, Gaussian profile 5.4 high, 2.1 wide around column 6; the top moves with four harmonics; colour white-yellow at the base -> orange -> red -> deep red at the tip, soft tip | changed: every flame pixel flickers on its own (flicker in colour mode) between six colours of its own taken from the old 60 s loop (5..95 % by brightness, transparent at the tip), 0.3-0.75 s; the flame no longer moves as one shape |
| M2 | embers | log pixels glow orange now and then (sin^3), with the fire's glow | changed: the same mechanism on the log pixels, slower (1.5-3.5 s) |
| M3 | fire glow | halo (255,120,30) around (6, 7), radius 5, strength .35, brightness wavers .85 +- .15 | changed: a light sprite (blend light) linked to the fire object, on the ground rows only (added as light, it turned the sky violet), four phases of the old wavering at 180 ms |
| M4 | smoke | a soft column over the fire from row 6 up, widening, leaning right, density waves moving up | changed: particles from the fire object (2.5 px above it), 1.6/s, rising 0.6-1 px/s, drifting right 0.55 px/s with a wobble, life 4.5-7 s (fading out), 1 and 2 px, faint; fading in over 0.8-1.4 s (11b) |
| M5 | star twinkle | each star its own rhythm (11-19 per minute), faint (+-.07) | changed: flicker strength .25, 2.5-5 s per star (they dim a little instead of brightening) |
| M6 | single sparks | two layers, each picks one of five flights after 0.3-2.5 s: rises from inside the flame (row 5.3) to above the top in 3-5 s, drift +-1.2 px, sway .3 px, whole pixels, fades in 0.3 s and out; at most 2 sparks layers at once (counter) | changed: particles attached to the fire object, 0.45/s, rising 1.3-2.1 px/s, small drift and sway, life 2.6-4.2 s (fading out), whole pixels, at most 6; fading in over 0.15-0.35 s (11b; burst sparks 0.1-0.25 s) |
| M7 | spark burst | every 15-40 s a sheaf of 7 sparks (two versions, mirrored) over 4-4.5 s | changed: event `burst` every 15-40 s holds 0.7 s and drives a second source (10/s): about seven sparks |

## Layers (old order)

fire (sky, stars, smoke, field, halo, flame, logs, embers in one 60 s loop) / sparks-1 / sparks-2 / sheaf.

## Events

Spark pauses, the burst pause (random). No brightness levels, no tint, no weather.

## The new scene (scene v2)

Layers by z: land 0 (sky, stars, field) / smoke 1 / glow 2 (light sprite) / fire 3 (flame and logs, per-pixel flicker) /
sparks 4 (the fire object, spark particles). Variable `burst` (event). Warmup 10 s. Estimated cost ~0.27 ms per frame (budget in tests/core/test_scenes.py: 0.55 ms).
