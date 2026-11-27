---
name: setup
description: First setup of a user's LED picture from this repo - ask about their hardware, write their device profile, secrets, build and flash the firmware over USB, upload scenes over the network. Use for "set it up", "I have a strip and an ESP32", first run in this repo.
---

# Setting up a picture

Goal: from "I have a strip and an ESP32-S3" to "the picture plays scenes". Read
`CLAUDE.md`, `docs/hardware.md` and `profiles/schema/device.schema.json` first.

0. **Tools**: one venv for everything: `python3 -m venv .venv && . .venv/bin/activate && pip
   install -r requirements.txt esphome` (ask before installing). Use that venv's `python` below.
1. **Ask only what the files cannot tell** (one question at a time, show the default):
   - the strip: chip (HD107S/APA102/SK9822 = data + clock; WS2812B/SK6812/WS2815 = data only),
     LEDs per metre; pick the id from `profiles/strips/`. A chip that is not there: add a strip
     profile (copy the closest one), mark `"tested": false`.
   - the grid: width x height in LEDs; how the strip runs: which corner the first LED is in,
     along columns or rows, serpentine or not. Draw a tiny ASCII sketch back to confirm.
   - the board (ESPHome board id, flash size, PSRAM octal/quad: table in docs/hardware.md) and
     the pins (data, clock).
   - the power supply (A) -> `power.supply_ma`; `limit_ma` = about 80-90 % of it (the board and
     the chips' idle draw come on top; the demos use 8000 for 10 A, 5600 for 6 A);
     `usb_guard` if USB and the supply may be on together (SPI strips only).
   - Wi-Fi (goes to `secrets.yaml`, never into the profile); a static IP if they want one.
   - Home Assistant: yes/no (time source `homeassistant`, or `sntp` + `timezone` as an IANA
     name like `Europe/London`); without HA also the location (lat/lon) for `tools/flags.py`.
   - E1.31 (`features.e131`): realtime input from LedFx / xLights; on in the demos - ask.
2. **Write** `profiles/devices/local/<name>.json` (gitignored). Start from the closest demo with
   `"extends": "../<demo>.json"` and override what differs - always `name`, `friendly_name` and
   (with sntp) `timezone`, which the demo would otherwise give silently. The demo may already
   match the hardware exactly; that is fine. Validate:
   `python3 tools/build.py profiles/devices/local/<name>.json` (it only generates; errors name
   the field as `$.path`).
3. **Secrets**: copy `secrets.example.yaml` to `secrets.yaml`, fill Wi-Fi, rename the keys to
   the device name with `-` -> `_` (`my-matrix` -> `my_matrix_api_key`), generate the API key
   with `openssl rand -base64 32` and the OTA password with `openssl rand -hex 16`.
4. (ESPHome is installed in step 0.)
5. **Show the plan and ask before flashing** (it erases the board). First flash over USB:
   `python3 tools/build.py profiles/devices/local/<name>.json --upload` (ESPHome asks for the
   port). Later builds go over the network (`--device <ip>`). No static IP in the profile: the
   board is `<name>.local` (mDNS), or look it up in the router's DHCP list.
6. **Scenes**: build them, `python3 tools/scenes.py build` (generators in `generators/<W>x<H>/`
   -> `.build/scenes/<W>x<H>/*.lps`). No generators for the user's grid: the picture stays dark
   (an empty library plays nothing); offer `/convert-animations`. Upload each scene:
   `python3 tools/led.py .build/scenes/<WxH>/<name>.lps --profile profiles/devices/local/<name>.json`
   (or `tools/scenes.py build --upload <profile>`). `tools/led.py --list --profile ...`.
7. **Values**: with HA - import `ha/blueprints/led_picture_flags.yaml` (Settings > Automations
   > Blueprints > Import) and create an automation from it. Without HA - `tools/flags.py
   --profile ... --lat .. --lon .. --every 600` as a service, e.g. a systemd user unit
   `~/.config/systemd/user/led-flags.service`:
   ```ini
   [Service]
   ExecStart=%h/led-picture/.venv/bin/python %h/led-picture/tools/flags.py --profile %h/led-picture/profiles/devices/local/NAME.json --lat LAT --lon LON --every 600
   Restart=always
   [Install]
   WantedBy=default.target
   ```
   then `systemctl --user enable --now led-flags`.
8. **Preview without hardware**: `python3 tools/build.py --emulator-index`, open
   `emulator/index.html`, drop `.lps` files on it (or `tools/scenes.py build --watch --serve`
   for live reload). The profile menu sets only the brightness scale; the grid comes from the
   file, so the user's own grid shows only with scenes made for it.

Check at the end: `curl http://<ip>/api/status` shows the grid and `version: LPS2`; with
scenes uploaded, `tools/led.py --list --profile ...` lists them and one plays.
