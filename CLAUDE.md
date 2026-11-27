# LED picture - instructions for Claude

Firmware, tools and scenes for an LED "picture" (addressable strip behind a canvas,
ESP32-S3 + ESPHome). Users clone this repo and ask you to set up *their* hardware.

## Where things are

- Profiles: `profiles/strips/*.json`, `profiles/devices/*.json` (demos, tracked),
  `profiles/devices/local/` (the user's, gitignored). Schemas: `profiles/schema/`.
  A local profile usually `"extends"` a demo.
- Firmware: `firmware/player.h` (glue: library + HTTP API + strip output), `firmware/components/`
  (`lp_core` the scene core, `apa102_like` SPI driver, `ws2812_like` RMT driver, `lp_common/scale.h`),
  `firmware/template.yaml.j2`. Never hand-edit generated files in `.build/`.
- Tools: `tools/build.py` (profile to firmware), `tools/scenes.py` (build / watch / serve /
  sheet), `tools/led.py` (upload and play `.lps`), `tools/flags.py`, `tools/board.py`,
  `tools/lpsim/` (host simulator), `tools/lib/` (`scene.py` the writer, `outdoors.py` shared
  outdoor pieces, `ledlib.py` colour helpers).
- Scenes: generators `generators/<WxH>/*.py` (a `scene()` returning a `Scene`) ->
  `.build/scenes/<WxH>/*.lps` by `tools/scenes.py build`; the user's own generators go to
  `generators/local/` (gitignored). Emulator: `emulator/` (the core built to WebAssembly).
  Scene model and file format: `docs/player.md`, `docs/format.md`.
- Docs: `docs/` (hardware, drawing, player, brightness, http-api).

## Skills

`setup` (first setup), `convert-animations` (another grid size), `new-animation` (a new scene), `flash`
(rebuild after a pull or a profile change). Use them.

## Rules

- **Ask before flashing a board** (USB or OTA) and before deleting scenes on it.
- Secrets (Wi-Fi, API keys, OTA passwords, HTTP token) live only in `secrets.yaml`
  (gitignored), never in profiles, docs or commits.
- A profile problem is fixed in the profile, not by editing the generated yaml.
- WS2812/SK6812/WS2815, APA102, SK9822 are untested on hardware: say so when the user picks one,
  and ask them to report what they see.
- Changing the scene format (LPS2, docs/format.md: the writer tools/lib/scene.py, the core
  firmware/components/lp_core used by the firmware, tools/lpsim and the emulator) changes all
  sides at once and requires re-uploading scenes.
- Run `pytest -q` after changes; all scenes must build (`python3 tools/scenes.py build`); firmware changes: compile the three demos
  (`tools/build.py profiles/devices/<demo>.json --compile --dummy-secrets`).
- The user's shell may alias `cp`/`mv`/`rm` to interactive versions and set `noclobber`:
  use `command cp -f` and `>|` in commands you run.
