---
name: convert-animations
description: Make scenes for a grid size that has no folder yet (e.g. 16x16) from the 13x11 generators - draw the scene again for the other grid with scene.py - what scales by formula, what is hand-placed and must be redrawn. Use for "convert the animations to my size".
---

# Drawing the scenes again for another grid

Output: `generators/<W>x<H>/<name>.py` (or `generators/local/` for the user's own), built into
`.build/scenes/<W>x<H>/<name>.lps`. Never edit `generators/13x11/` for this. A scene is made
for one grid; there is no automatic conversion: you draw it again with `scene.py`.

1. Read `docs/drawing.md`. On a bigger grid the rules stay; details that were one pixel can now
   be shapes.
2. Copy the 13x11 generator and change its size: `Scene(W, H)` and the module's `W, H`;
   for helpers that draw (`ledlib`), call `ledlib.set_size(W, H)` **before** importing anything
   that draws, then `from ledlib import W, H`.
3. **What scales by formula**: pictures sampled as functions of `(x, y)` (skies, hills by sine
   curves, gradients, the sun and moon as gaussian spots, clouds). Scale coordinates by `W / 13`
   and `H / 11` (or rewrite the curves for the new aspect). Keep speeds in pixels per second
   sensible for the new size; paths of `Pass` / `Hover` objects must start and end outside the
   visible picture.
4. **What is hand-placed and must be redrawn**: literal pixel tables in each generator (flowers,
   bare branches, windows), row tables, sprites (a bird, a kite, a train, a balloon), and
   anything in `outdoors.py` that assumes 13x11 (moon position, rain-cloud band rows, the sky
   horizon). Redraw them pixel by pixel; do not scale them (a 1-px flower scaled is a blur).
   Re-check particle surfaces (masks of roofs) and group counts too.
5. Build (`python3 tools/scenes.py build <name>`), read the lint and cost, review in the
   emulator (`emulator/index.html`) and on a sheet (`tools/scenes.py sheet <name>`). Show the
   user before uploading.
