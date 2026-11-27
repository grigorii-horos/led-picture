---
name: new-animation
description: Make a new scene - a generator in generators/<WxH>/ built with scene.py into .lps, review in the emulator and on a sheet, check the cost, upload to the picture. Use for "make an animation", "make a scene".
---

# A new scene

1. Read `docs/drawing.md` (pixel rules, behaviours instead of frames) and `docs/player.md`
   (the scene model); `docs/format.md` is the reference. Look at the closest generator in
   `generators/<WxH>/` and reuse its pieces: `tools/lib/scene.py` (`Scene`, `Layer.state`,
   modifiers, `obj` with `Still` / `Pass` / `Hover`, groups, `particles`, `event`, `warmup`),
   `tools/lib/outdoors.py` (sky by time of day, clouds, birds, the moon, rain and snow,
   lightning, brightness), `tools/lib/ledlib.py` (colour helpers).
2. Plan in pixels first: a palette and a map of the grid; what moves (objects with behaviours,
   particles, modifiers; not frames), what depends on values (`time`, `season`, `weather`,
   ...: map states, tints, parameters by value), which layers there are and in what order.
3. Write `generators/<WxH>/<name>.py` with a `scene()` function that returns a `Scene`. Your
   own, private ones go to `generators/local/` (gitignored). No inventory file is needed.
4. Build and review: `python3 tools/scenes.py build <name> --watch --serve` and open
   `emulator/index.html` (it reloads on every save; `--bind 0.0.0.0` to look from another
   device on the LAN). Check every season / time / weather: `python3 tools/scenes.py sheet
   <name>`. Show the user; iterate.
5. Read the lint warnings and the estimated cost that `build` prints; fix what it flags (too
   many instances, a scene over the frame budget).
6. Upload when the user says so: `python3 tools/led.py .build/scenes/<WxH>/<name>.lps
   --profile <profile>` (or `build --upload <profile>`).
7. Public and approved: commit the generator and add a test line only if it fits
   `tests/core/test_scenes.py`; the `.lps` is build output and is not committed.
