# Hardware

A "picture" is an addressable LED strip behind a white canvas: not a screen for video, but a
panel with big soft pixels - gradients, fire, simple silhouettes, scenes with weather.

## Layers, back to front

1. Back panel: 3-4 mm MDF or plywood, matte white paint.
2. The strip in pieces (columns or rows), spaced like the LEDs on the strip, so the pixels
   come out square (33.3 mm for a 30 LED/m strip).
3. Air. The bigger the gap, the softer the picture: ~1 cm without a diffuser = bright dots;
   2-2.5 cm (or 1 cm + tracing paper) = soft spots; about the LED pitch = the spots merge.
4. Optional: a grid of walls (crisp square pixels) and/or tracing paper (softer).
5. A white canvas on a frame.

The reference build (`profiles/devices/picture-13x11-hd107s.json`): a 40 x 40 cm frame,
13 columns x 11 LEDs = 143, vertical pieces in a serpentine, the first LED in the bottom-left
corner going up; HD107S 30 LED/m, 5 V; Seeed XIAO ESP32-S3 (8 MB flash, 8 MB PSRAM) with its
external antenna; 5 V 6 A supply.

## Wiring (SPI strips: HD107S / APA102 / SK9822)

- Data and clock straight from the board to the first piece's DI and CI, wires under 10 cm.
  33-100 ohm in series in each line, close to the board, damp ringing (330 ohm, as advised for
  WS2812, is too much for a fast clock). Glitches (flashes, garbage) -> a level shifter
  (3.3 V -> 5 V) on both lines, or a lower `data_rate_hz` (200 kHz is solid; 1 MHz glitched
  now and then without a level shifter on the reference build).
- Power the strip from the supply, never through the board or its USB (board traces carry
  ~0.5-1 A). Thick wires (~0.75 mm2 / 18 AWG) to two or more points of the strip (any 5V/GND
  pads), not only to its input.
- 1000 uF >= 6.3 V across 5V/GND at the strip input softens the switch-on surge (optional).
- A Schottky diode (1N5819, SS34) from the supply + to the board's 5V pin lets you plug USB in
  while the supply is on. Without it: never USB and the supply at the same time - or set
  `power.usb_guard` in the profile (the firmware caps the level and current while a computer
  is on USB).

## Wiring (one-wire strips: WS2812B / SK6812 / WS2815) - not tested by the project

Data pin -> DIN of the first LED through ~330 ohm, a level shifter recommended for long data
wires; the same power rules. There is no clock line and no global brightness field: the
brightness scale works through the colours (see brightness.md), so very dark scenes are coarser.

## Power budget

`power.limit_ma` is the LEDs' budget: the firmware estimates every frame's current from the
colours (and level) and lowers the level of frames that would draw more. Leave room for the
board (~0.2 A) and the chips' idle draw (~1 mA each): with a 6 A supply and 143 LEDs the
reference uses 5600 mA. Ordinary pictures draw 5-12 W; a full white frame is what the limiter
is for.

## Board

ESP32-S3 with PSRAM (8 MB recommended). The scene that plays, its clip buffer, an upload's body
and a scene being checked all live there; each scene can take up to 1 MiB inflated plus 1 MiB of
clip buffer. The board checks a scene's needs against the free PSRAM before loading it and
refuses one that does not fit ("not enough memory"); with 2 MB only small scenes fit (not
measured). `buffer.pix_cap_mb` is unused since scene format v2. Flash 8 MB: 2 x 3 MB firmware (OTA) + ~1.9 MB animation library
(`firmware/partitions/8mb.csv`; 4 MB and 16 MB tables exist too). Other ESP32 boards with PSRAM
may work; without PSRAM - no.

| board | `board` | `flash_size` | `psram.mode` |
|---|---|---|---|
| Seeed XIAO ESP32-S3 (Sense) | `seeed_xiao_esp32s3` | 8MB | octal |
| ESP32-S3-DevKitC-1 N8R8 | `esp32-s3-devkitc-1` | 8MB | octal |
| ESP32-S3-DevKitC-1 N16R8 | `esp32-s3-devkitc-1` | 16MB | octal |
| ESP32-S3-DevKitC-1 N8R2 | `esp32-s3-devkitc-1` | 8MB | quad (2 MB PSRAM) |
| Lolin S3 (16 MB / 8 MB) | `lolin_s3` | 16MB | octal |

"N8R8" = 8 MB flash, 8 MB PSRAM.
