---
name: new-animation
description: Make a new animation - a generator in generators/<WxH>/, render to .led, preview (emulator / GIF), upload to the picture. Use for "make an animation".
---

# A new animation

1. Read `docs/drawing.md` and `docs/player.md`; `tools/led.py -H` for the `.led` format.
   Look at the closest existing generator in `generators/<WxH>/` and reuse its helpers
   (`tools/lib/ledlib.py`: `Anim`, `render`, clips, `random_crossings`, birds, clouds;
   `tools/lib/scenery.py`: time-of-day tint, moon, overcast, rain/snow by the values).
2. Plan in pixels first: a palette and a map of the grid; what moves (frames vs sprites on
   clips), what depends on values (`time`, `season`, `weather`, ...), what layers there are.
3. Write `generators/<WxH>/<name>.py` (the user's own: keep it under `animations/local/` /
   a local generator). Run it; it writes `animations/<WxH>/<name>.led`.
4. Preview: `tools/led.py animations/<WxH>/<name>.led -n --gif <tmp>/<name>.gif` and/or the
   emulator. Show the user; iterate.
5. Upload when the user says so: `tools/led.py animations/<WxH>/<name>.led --profile <profile>`.
6. Public and approved: commit the generator and the `.led`; for 13x11 record its blob hash
   in `tests/golden/13x11/` (see `tests/test_golden.py`).
