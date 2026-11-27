# APA102-family strips (HD107S, APA102, SK9822): data + clock, brightness through the 5-bit
# per-LED global field instead of scaling the 8-bit colours (stock spi_led_strip keeps that
# field at 31). The brightness scale: lp_common/scale.h.
DEPENDENCIES = ["spi"]
AUTO_LOAD = ["lp_common", "lp_core"]
