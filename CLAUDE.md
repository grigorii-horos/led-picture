# LED picture - instructions for Claude

Firmware, tools and animations for an LED "picture" (addressable strip behind a canvas,
ESP32-S3 + ESPHome). Users clone this repo and ask you to set up *their* hardware.

## Where things are

- Profiles: `profiles/strips/*.json`, `profiles/devices/*.json` (demos, tracked),
  `profiles/devices/local/` (the user's, gitignored). Schemas: `profiles/schema/`.
  A local profile usually `"extends"` a demo.
- Firmware: `firmware/player.h` (player + library + HTTP API), `firmware/components/`
  (`apa102_like` SPI driver, `ws2812_like` RMT driver, `lp_common/scale.h`),
  `firmware/template.yaml.j2`. Never hand-edit generated files in `.build/`.
- Tools: `tools/build.py`, `tools/led.py` (`-H` = the `.led` format), `tools/flags.py`,
  `tools/board.py`, `tools/lib/` (generator helpers).
- Animations: `generators/<WxH>/*.py` -> `animations/<WxH>/*.led`; the user's own in
  `animations/local/`.
- Docs: `docs/` (hardware, drawing, player, brightness, http-api).

## Skills

`setup` (first setup), `convert-animations` (another grid size), `new-animation`, `flash`
(rebuild after a pull or a profile change). Use them.

## Rules

- **Ask before flashing a board** (USB or OTA) and before deleting animations on it.
- Secrets (Wi-Fi, API keys, OTA passwords, HTTP token) live only in `secrets.yaml`
  (gitignored), never in profiles, docs or commits.
- A profile problem is fixed in the profile, not by editing the generated yaml.
- WS2812/SK6812/WS2815, APA102, SK9822 are untested on hardware: say so when the user picks one,
  and ask them to report what they see.
- Changing the blob format (`ANIM_MAGIC` in `tools/led.py` and `firmware/player.h`, header
  layout) changes both sides at once, the emulator too, and requires re-uploading animations.
- Run `pytest -q` after changes; firmware changes: compile the three demos
  (`tools/build.py profiles/devices/<demo>.json --compile --dummy-secrets`).
- The user's shell may alias `cp`/`mv`/`rm` to interactive versions and set `noclobber`:
  use `command cp -f` and `>|` in commands you run.
