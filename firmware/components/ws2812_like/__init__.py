# One-wire strips (WS2812B, SK6812, WS2815) on the ESP32 RMT peripheral. They have no global
# brightness field: the brightness scale (lp_common/scale.h) runs entirely through the colours.
# NOT TESTED ON HARDWARE (compiles; the project has no such strip).
AUTO_LOAD = ["lp_common", "lp_core"]
