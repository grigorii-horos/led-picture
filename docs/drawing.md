# Drawing for a few hundred big pixels

What worked on the 13 x 11 reference picture (a white canvas over the LEDs). Generators in
`generators/<WxH>/` follow these; `tools/lib/ledlib.py` has the colour helpers and
`tools/lib/outdoors.py` the shared outdoor pieces.

- **Think in pixels, not in a picture.** Decide each pixel's colour from a small palette
  first, then write code. Neighbouring areas must differ pixel to pixel (a roof is not the sky
  behind it), or they merge into one blob.
- **Colours are LED currents, linear.** Pick colours as on a screen and convert (`srgb()`,
  gamma 2.2); screen values written as currents look washed out. The canvas mixes neighbours
  and eats saturation: `saturate 1.5` in `render()` compensates; for soft tones (lavender)
  give the LED colour directly (`led()`).
- **Every LED a little lit** (the reference owner's taste): the brightest channel of each pixel
  >= ~50, keeping the hue.
- **Big areas, smooth gradients.** Large fields of colour that change slowly look best; a few
  bright dots on black with hard edges look worst.
- **Thin static details on whole pixels** (a trunk, a horizon, letters): integer coordinates,
  widths in whole pixels. A line between two columns splits 50/50 and fades into the background.
- **Shapes exactly by pixels**: a triangle roof is 1-3-5 wide, a diagonal touching only at
  corners reads as dots - fill it.
- **Small moving objects (~1 px)**: bilinear by pixel centres (weight (1-|dx|)(1-|dy|)), so a
  petal is fully lit when it sits on a pixel. A soft averaged spot looks pale and flashes when
  it stops. Small dark shapes (a bird): whole-pixel steps, `snap` sprites.
- **Round glowing things** (sun, moon, a lamp): a gaussian spot centred on a pixel
  (sigma ~0.9). Keep small things small.
- **Motion = behaviours, not frames.** A cross-fade between two pictures does not move anything.
  Draw the object once as a sprite and let a behaviour move it: `Pass` along a path (a boat, a
  bird, a cloud), `Hover` between spots (a dragonfly, a kite), particles for rain, snow, petals
  and sparks, `sway` for a swinging branch, `flicker` / `blink` / `wave` for lights and water.
  The core spreads a smooth sprite over neighbouring pixels (`motion='smooth'`); small dark
  shapes use `snap`. Nothing is drawn frame by frame, so a scene stays small.
- **Variety comes from random and values.** Pauses and speeds are ranges, objects have groups with
  a min and max count, map states change with `season` / `time` / `weather`. Draw the quiet
  picture first, then add what moves.
- **Pure white is bluish and the brightest thing**: warm tones for light details.
- **Recognisable scenes need landmarks** (a horizon on a pixel row, a lighthouse, a shore),
  and several distinct colours; a scene in one hue (white / blue lake) reads badly.
- **The canvas already blurs**: no extra smoothing of edges; for strong diffusers the firmware
  can subtract the crosstalk (`features.crosstalk`).
