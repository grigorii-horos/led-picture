# Drawing for a few hundred big pixels

What worked on the 13 x 11 reference picture (a white canvas over the LEDs). Generators in
`generators/<WxH>/` follow these; `tools/lib/ledlib.py` has the helpers.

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
- **Motion = many frames.** A transition mixes two pictures, it does not move them: steps of
  <= ~0.3 px between frames, ~100 ms fades, `@hold 0`. Or use sprites on clips (`@clip`).
- **Pure white is bluish and the brightest thing**: warm tones for light details.
- **Recognisable scenes need landmarks** (a horizon on a pixel row, a lighthouse, a shore),
  and several distinct colours; a scene in one hue (white / blue lake) reads badly.
- **The canvas already blurs**: no extra smoothing of edges; for strong diffusers the firmware
  can subtract the crosstalk (`features.crosstalk`).
