# LED picture

**A living picture for your wall, made of an LED strip behind a white canvas.**

Big, soft pixels instead of a screen: a sakura through the four seasons, a campfire at dusk,
a village in the snow, the sea at sunset. The scenes follow the real time of day, season and
weather, and they never repeat the same way twice: clouds, birds, boats and sparks come and go
at random.

<table>
<tr>
<td><img src="docs/media/sakura.webp" width="260" alt="sakura in spring"></td>
<td><img src="docs/media/village.webp" width="260" alt="village on a winter evening"></td>
<td><img src="docs/media/campfire.webp" width="260" alt="campfire at dusk"></td>
</tr>
<tr>
<td><img src="docs/media/sea-sunset.webp" width="260" alt="sea at sunset with a lighthouse"></td>
<td><img src="docs/media/aquarium.webp" width="260" alt="aquarium"></td>
<td><img src="docs/media/field.webp" width="260" alt="summer field with a windmill"></td>
</tr>
</table>

<sub>Recorded in the browser emulator ("realistic" view) on the 13 x 11 reference picture.
**All 17 scenes with previews: [docs/scenes.md](docs/scenes.md).**</sub>

## Why it is different

- **Living scenes, not loops.** A scene is a stack of layers with objects, particles and
  pixel modifiers, all driven by a seeded random generator. A sailboat crosses the horizon
  only now and then, snow piles up on the roofs and melts, a gust shakes the tree, lights
  flicker, and nothing repeats the same way twice.
- **They know the world.** Values like `time=evening`, `season=winter` and `weather=3` switch
  what is shown: lit windows at night, snow in winter, rain clouds and lightning in a storm.
  The values come from Home Assistant (a blueprint is included) or from a small script that uses
  the free Open-Meteo forecast.
- **Brightness that works at night.** On APA102-type strips the 5-bit per-LED brightness field
  is used together with the 8-bit colours, so the slider has even steps all the way down and
  colours do not wash out when dim.
- **Your hardware, one JSON file.** The grid size, the strip type, the wiring order, the pins,
  the power limit and the brightness scale all go into a profile, and the firmware is
  generated from it.
- **Set up by talking.** Open the repo in [Claude Code](https://claude.com/claude-code) and say
  "set up my picture". It asks about your hardware, writes the profile, builds and flashes the
  firmware, and uploads the scenes.

## What you need

| part | the reference build | notes |
|---|---|---|
| LED strip | HD107S, 30 LED/m, 5 V | APA102, SK9822, WS2812B, SK6812, WS2815 are supported in code, but only HD107S has been tested |
| board | Seeed XIAO ESP32-S3, 8 MB flash, 8 MB PSRAM | any ESP32-S3 with PSRAM |
| power | 5 V 6 A | the firmware limits the current to what you set |
| frame | 40 x 40 cm, 13 x 11 LEDs, a white canvas 1-3 cm in front of the LEDs | the gap sets the softness |

How to build the frame, wire the strip and size the power supply: [docs/hardware.md](docs/hardware.md).

## Quick start

### With Claude Code (recommended)

```sh
git clone https://github.com/grigorii-horos/led-picture
cd led-picture
claude
> set up my picture
```

### By hand

```sh
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt esphome

# 1. your device: start from the demo that is closest to your hardware
echo '{"extends": "../picture-13x11-hd107s.json", "name": "my-picture"}' \
  > profiles/devices/local/my-picture.json      # then override what differs

# 2. secrets: Wi-Fi and keys (key names use the device name with "_")
cp secrets.example.yaml secrets.yaml            # edit it

# 3. firmware: the first flash goes over USB, later ones over Wi-Fi
python3 tools/build.py profiles/devices/local/my-picture.json --upload

# 4. scenes: build them from the generators, then upload
python3 tools/scenes.py build
for f in .build/scenes/13x11/*.lps; do
  python3 tools/led.py "$f" --profile profiles/devices/local/my-picture.json
done
```

All profile fields are described in [profiles/schema/device.schema.json](profiles/schema/device.schema.json).
A wrong field is reported by its path, for example `$.grid.width`.

## The scenes

All of them are for a 13 x 11 grid and are drawn by Python generators in `generators/13x11/`. Animated previews of
every one: [docs/scenes.md](docs/scenes.md).

| scene | what happens |
|---|---|
| `sakura` | four seasons: pink petals pile up and melt one by one in calm weather, a gust blows them away; green leaves in summer, falling leaves in autumn, bare branches in snow in winter |
| `village` | a house, a spruce and a fence; flowers, sunflowers, withered grass or snow and a garland by season; lit windows and a flickering TV in the evening |
| `campfire` | a tall flame at dusk under the first stars, drifting smoke, single sparks and sometimes a burst |
| `sea-sunset` | a lighthouse blinks, the surf runs up the sand, a sailboat sometimes crosses the horizon, seagulls |
| `tropical` | an island at sunset, a swaying palm, pink clouds, a sailboat |
| `aquarium` | three layers of fish at different depths, swaying seaweed, bubbles |
| `pond` | a pond by a wood through the seasons: lilies in flower and a dragonfly in summer, a wood in many colours in autumn, ice in winter |
| `forest` | spruces through the seasons, a calm or windy day, the sun or the moon between the trees, birds, a squirrel, a butterfly |
| `field` | rows towards a windmill: lavender, sunflowers, haystacks or snow by season; the wind waves over it |
| `mountains` | two peaks, a stream, an eagle; flowers, brown slopes or snow by season |
| `kite` | a child flies a kite on a hill, only when it is light and dry |
| `train` | sometimes a passenger or freight train passes; at night its windows are lit |
| `balloon` | a hot-air balloon among clouds and birds, mountains drifting below |
| `rainbow` | rain clears up, the sun comes out, and sometimes a rainbow appears |
| `ufo` | a flying saucer lands on a field; four aliens come out, two walk off and come back; it flies a "П": up past the clouds, right past Saturn, Jupiter and a made-up pink planet, down again |
| `news` | the whole picture is a TV: an anchor talks, then one of eight stories (the real weather, football, a rocket launch, traffic, a whale, fireworks, the stock market, a cat), never one of the last two |
| `pyramid` | a pyramid in Egypt by the real time of day: by day a sandstorm blows the old one away and two teams build it again block by block (about 40 min), in the evening and at night it stands finished with a gilded capstone, at night the workers sit at a campfire in front of it |

Most scenes react to `time`, `season`, `weather` and `moon`: sunrise, sunset and a starry night, the moon by its
phase, clouds and rain by the weather level (snow in winter, rain when it `thaw`s), thunderstorms.

## Other grid sizes

A scene is made for one grid (its size is in the `.lps` header), and the board refuses others.
For a different size, ask Claude to draw the scene again for the new grid with `scene.py`
(`.claude/skills/convert-animations`). Smooth parts (skies, hills, the sun) scale by formula;
hand-placed pixel details (flowers, windows, birds) are redrawn.

## How scenes are made

A scene is a Python generator, `generators/<WxH>/<name>.py`, with a `scene()` function that
returns a `Scene` (`tools/lib/scene.py`). The tool turns it into a compact binary file, `.lps`
(format: [docs/format.md](docs/format.md)):

```sh
python3 tools/scenes.py build                  # all generators -> .build/scenes/<WxH>/<name>.lps
python3 tools/scenes.py build forest --watch   # rebuild on every save
python3 tools/scenes.py sheet forest           # one PNG: the scene under every season / time / weather
```

`build` prints lint warnings and an estimated cost for each scene (so a scene that would be too
heavy for the board shows up before the upload). Your own generators go to `generators/local/`
(gitignored) and are built the same way.


## Preview without hardware

Open `emulator/index.html` in a browser (a plain `file://` page works) and drop `.lps` files on
it. It runs the very same C++ core as the board, compiled to WebAssembly, with the same
randomness. It has a realistic view with the canvas glow, a control for each value, and the HA
brightness slider. `python3 tools/build.py --emulator-index` adds your profiles' brightness
scales to it.

For live editing: `python3 tools/scenes.py build --watch --serve` rebuilds on every save and
the open emulator reloads the scene. Add `--bind 0.0.0.0` to open it from another device on
your LAN at `http://<this computer>:<port>/emulator/`.

`python3 tools/scenes.py sheet NAME` renders a contact sheet (a PNG, one cell per combination
of the scene's values) with the host simulator `tools/lpsim`.

## Control

- **Home Assistant**: the picture is an ESPHome light with an animation picker, power, current
  and energy sensors, and a crosstalk compensation switch. Import
  [ha/blueprints/led_picture_flags.yaml](ha/blueprints/led_picture_flags.yaml) to send the
  time of day, season, moon and weather.
- **Without Home Assistant**: run `tools/flags.py --profile ... --lat .. --lon .. --every 600`
  as a service. It uses the sun position and the Open-Meteo forecast and needs no API key.
- **HTTP API** on the board: upload, play, delete, list, status and values.
  [docs/http-api.md](docs/http-api.md)
- **E1.31 / sACN** input for LedFx, xLights or Jinx!.

## Making your own scenes

- [docs/drawing.md](docs/drawing.md): what works on a few hundred big pixels (think in pixels,
  linear colours, motion, small objects).
- [docs/player.md](docs/player.md): the scene model: layers, objects, particles, modifiers,
  values, events.
- [docs/format.md](docs/format.md): the `.lps` file format, the reference.
- `tools/lib/scene.py`: the writer (`Scene`); `tools/lib/outdoors.py`: shared outdoor pieces
  (sky by time of day, clouds, birds, rain and snow, the moon, lightning); `tools/lib/ledlib.py`:
  colour helpers. The existing generators in `generators/13x11/` are the best examples.
- With Claude Code: "make a scene of ..." (`.claude/skills/new-animation`).

## Repository layout

| path | what |
|---|---|
| `profiles/strips/` | strip chips: protocol, colour order, brightness field, current per channel |
| `profiles/devices/` | demo devices; yours go to `profiles/devices/local/` (gitignored) |
| `firmware/` | the player (`player.h`), strip drivers (`components/`), the ESPHome template, partition tables |
| `tools/` | `build.py` (profile to firmware), `led.py` (upload scenes), `scenes.py` (build, preview), `previews.py` (animated previews for the docs), `lpsim/` (host simulator), `lib/scene.py` (the writer), `flags.py` (values), `board.py` (HTTP client) |
| `firmware/components/lp_core/` | the scene core (portable C++17), shared by the firmware, the simulator and the emulator |
| `generators/` | scene generators, one folder per grid size; `.lps` files are built into `.build/scenes/` |
| `emulator/` | the browser emulator (the core compiled to WebAssembly) |
| `ha/` | the Home Assistant blueprint |
| `docs/` | hardware, drawing, the player, brightness, the HTTP API |

## Development

```sh
pytest -q                                                   # needs g++ (host simulator, scale test)
python3 tools/scenes.py build                               # all scenes must build
python3 tools/build.py profiles/devices/matrix-16x16-ws2812b.json --compile --dummy-secrets
```

## Status

Built and running on one 13 x 11 HD107S picture. The one-wire driver (WS2812 family) and
other grid sizes compile and run in the emulator, but have not been tested on real hardware.
Reports and photos of other builds are welcome.

## License

[MIT](LICENSE)
