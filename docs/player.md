# The player

A scene (`.lps`, [format.md](format.md)) is played by the core, `firmware/components/lp_core/`
(portable C++17: the firmware, the host simulator `tools/lpsim` and the browser emulator
`emulator/` are the same code). `firmware/player.h` is the glue on the board: the library in
flash, the HTTP API, the strip output. Scenes are drawn with `tools/lib/scene.py`
(generators in `generators/<WxH>/`). A scene is not a fixed loop: it is a small world that runs
on its own from a seed.

## The picture is a stack

- **Layers**: the picture is composed bottom to top by `z`. A layer is a map of RGBA pixels
  with a condition (`when`) and a fade time. A layer is a **sheet**: by default the size of the
  canvas, but it may be any size (a strip of space wider than the picture) placed anywhere, and it
  can be shifted on both axes (`dx`, `dy`, a number or a value- or variable-driven parameter, with
  sub-pixel resampling). Everything on a layer (its modifiers, objects, lines, particles, surfaces,
  clips) lives on its sheet and moves with it.
- **Map states**: a layer holds up to 8 pixel maps, each with its own condition. The first whose
  condition holds is shown; a change crossfades (a second change in the middle continues from the
  current mix). This is how a roof is bare in winter and green in summer.
- **Tints**: a translucent veil at some `z` that acts only on what is below it (evening, night).
- **Scene brightness**: a parameter in steps (see [brightness.md](brightness.md)); the sum of all
  of them shifts the whole picture, by time of day, weather or a lightning event.
- **Margin**: the core composes on a canvas `m` pixels wider on every side (default 2) and shows
  the middle. Things enter and leave through the margin, so nothing pops at the edge.

## Values, parameters, conditions

- **Values** are key=value strings set from outside (`time=night`, `season=winter`, `weather=3`;
  HTTP, Home Assistant or `tools/flags.py`). Conditions read them: `key`, `key=a|b`, `key>=2`,
  `!`, `+` (and), `,` (or).
- **Parameters** (speeds, pauses, strengths, counts) can be a number, a **range** (a random
  value drawn once per pixel or per crossing; pauses, directions and variants are drawn from a
  shuffled bag, so there are no ten crossings the same way in a row), a **by-value** curve (`weather` 0..5 gives the
  rain density, with an optional fade) or **by-variable**.
- **Variables and events**: a variable has a rest value; an event raises it now and then
  (every N seconds, with a chance, rising, holding, falling). A lightning flash is an event that
  drives a variable that conditions and brightness read (`flash>3`).

## Pixel modifiers

Each targeted pixel of a layer runs on its own random stream, so pixels are never in step:
**flicker** (windows, flames), **blink** (a lighthouse), **wave** (a crest running along a
sea or a field), **sway** (a branch swinging sideways, or up and down), **glow** (light spreading to
the neighbours).

## Objects and behaviours

An **object** is a sprite (several phases, played in a loop) with a behaviour:

- **Still**: stands at a point.
- **Pass**: crosses the picture (or its layer's sheet) along a path, then waits a random pause (a
  boat, a bird, a train, a cloud); can go either way and mirror itself (sideways, and upside down
  when it climbs); its speed may follow a value, and a slow one is kept as slow as given.
- **Hover**: dwells at a spot, flies to another, sometimes leaves through an edge and
  comes back (a dragonfly, a kite).

Options: variants (each instance picks a sprite or a tint at random), blend (`normal`, `light`
adds, `shade` darkens), motion (`smooth` spreads the sprite over pixels, `snap` keeps whole
pixels, `trail` leaves a fading trace), a condition with a fade, and `max_alive` instances.

- **Groups** count live instances: a group has a `max` (the objects do not spawn above it) and a
  `min` (a member whose condition holds spawns without waiting while the group is below it:
  "always at least one cloud"). An object may be in two groups.
- **attach** ties a child to a parent (smoke on a train's chimney; it follows and mirrors with the
  parent and goes when the parent goes); **link** gives another layer a sprite with the same
  lifetime and clock (a bolt behind the trees plus a flash over everything).
- **Lines** join two anchors (a kite string from the kid's hand to the kite).

## Particles

A source makes rain, snow, petals, leaves, sparks, bubbles or smoke from one mechanism:
a rate (by weather), a velocity, a drift (by wind, read every step, so wind bends flying
particles), a wobble, a life, a colour list. A source draws on several **planes** (layers):
each plane has its own size, speed and brightness (near drops large and fast, far ones small),
so rain has depth. Particles fall vertically or fly horizontally (a source's axis: wind streaks,
a stream of stars). A **surface** is a mask where particles land: snow lies on a roof for a few
seconds and melts one by one, at most `max_lying` at once. Relaunch lifts the lying particles
again in a gust. Sources can start from the canvas, a rectangle or a point attached to an
object.

## Warmup, clips, cost

- **Warmup**: after load the core can run the scene for a few seconds in coarse steps, so the
  first frame already has snow on the roofs and a cloud on its way.
- **Clips**: whole RGBA frames over a layer, for what the rest cannot express. A fallback, not
  the normal way.
- **Cost**: the board has a time budget per frame. `tools/scenes.py build` prints an estimate
  (calibrated on the reference board) and lint warnings; keep scenes under the budget.

## Switching and values

Switching between scenes cross-fades the last frame of the old one into the new one, never
through black. Values the reference scenes use (`tools/flags.py`,
`ha/blueprints/led_picture_flags.yaml`): `time` morning/day/evening/night, `season`, `moon`
new/first/full/last, `weather` 0..5 (0 calm, 1 windy, 2 rain/snow, 3 rain with wind, 4
pouring/hail, 5 thunderstorm), `thaw` true/false (winter, but it rains instead of snowing; the snow on the ground
stays); optional `away`, `vacuum`, `heating` (true/false).
