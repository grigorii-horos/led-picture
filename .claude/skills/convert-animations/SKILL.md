---
name: convert-animations
description: Make animations for a grid size that has no folder yet (e.g. 16x16) from the 13x11 generators - what scales by formula, what is hand-placed and must be redrawn. Use for "convert the animations to my size".
---

# Converting animations to another grid

Output: `generators/<W>x<H>/<name>.py` and `animations/<W>x<H>/<name>.led` (or `local/` for the
user's own). Never edit `generators/13x11/` for this.

1. Read `docs/drawing.md`. On a bigger grid the rules stay; details that were one pixel can now
   be shapes.
2. A new generator starts with the size, **before** importing anything that draws:
   ```python
   sys.path.insert(0, str(_P(__file__).resolve().parents[2] / "tools" / "lib"))
   import ledlib
   ledlib.set_size(16, 16)
   from ledlib import W, H, ...
   import scenery as sc
   ```
   `ledlib.write` / `Anim.write` then emit `@size 16x16` and write to `animations/16x16/`.
3. **What scales by formula**: scenes sampled as `scene(x, y)` in continuous coordinates
   (skies, hills by sine curves, gradients, the sun/moon as gaussian spots, clouds and
   birds crossing as clips). Scale coordinates by `W / 13` and `H / 11` (or rewrite the curves
   for the new aspect). Keep motion speeds in pixels per second sensible for the new size.
4. **What is hand-placed and must be redrawn** - look for literal pixel tables in each
   generator: dicts/lists of `(x, y)` (flowers, bare branches, snow, windows), row tables
   (`TOP = [7, 7, 8, ...]`), sprite strings / pixel maps (birds, a kite, a train, a balloon),
   and `scenery.py` helpers that assume 13x11 (moon position, overcast band rows). Redraw them
   for the new grid, pixel by pixel - do not scale them (a 1-px flower scaled is a blur).
5. Render, then check in the emulator (`emulator/index.html`, drop the `.led`) and as a GIF:
   `tools/led.py animations/<WxH>/<name>.led -n --gif /tmp/x.gif`. Show the user before
   uploading.
6. Add a test line? Only if the user keeps it public: `tests/test_golden.py` covers 13x11 only.
