import esphome.codegen as cg
from esphome.components import light, spi
import esphome.config_validation as cv
from esphome.const import CONF_NUM_LEDS, CONF_OUTPUT_ID

AUTO_LOAD = ["lp_common", "lp_core"]

CONF_MAX_BRIGHTNESS = "max_brightness"
CONF_BRIGHTNESS_GAMMA = "brightness_gamma"
CONF_MAX_CURRENT = "max_current"
CONF_LED_CURRENT = "led_current"
CONF_USB_MAX_LEVEL = "usb_max_level"
CONF_USB_MAX_CURRENT = "usb_max_current"
CONF_VIRTUAL_POSITIONS = "virtual_positions"
CONF_MODIFIER_ONLY_LEVELS = "modifier_only_levels"
CONF_MOD_RATIO = "mod_ratio"
CONF_FILL_TO_LEVEL = "fill_to_level"

ns = cg.esphome_ns.namespace("apa102_like")
Apa102LikeStrip = ns.class_("Apa102LikeStrip", light.AddressableLight, spi.SPIDevice)

CONFIG_SCHEMA = light.ADDRESSABLE_LIGHT_SCHEMA.extend(
    {
        cv.GenerateID(CONF_OUTPUT_ID): cv.declare_id(Apa102LikeStrip),
        cv.Optional(CONF_NUM_LEDS, default=1): cv.positive_not_null_int,
        # hard cap of the light output (0..100 %), applied in the 5-bit field
        cv.Optional(CONF_MAX_BRIGHTNESS, default="100%"): cv.percentage,
        # perceptual curve for the HA brightness slider
        cv.Optional(CONF_BRIGHTNESS_GAMMA, default=2.8): cv.positive_float,
        # current limiter: estimate the frame's draw and lower the 5-bit level
        # until it fits; 0 = off. led_current = one colour channel at full level.
        cv.Optional(CONF_MAX_CURRENT, default=0): cv.int_range(min=0),
        cv.Optional(CONF_LED_CURRENT, default=20): cv.int_range(min=1, max=100),
        # USB guard: while a computer is on the chip's USB (USB-Serial-JTAG sees
        # host frames), cap the 5-bit level and the current; 0 = guard off
        cv.Optional(CONF_USB_MAX_LEVEL, default=0): cv.int_range(min=0, max=31),
        cv.Optional(CONF_USB_MAX_CURRENT, default=0): cv.int_range(min=0),
        # the brightness scale (lp_common/scale.h, profile "brightness")
        cv.Optional(CONF_VIRTUAL_POSITIONS, default=51): cv.int_range(min=0, max=254),
        cv.Optional(CONF_MODIFIER_ONLY_LEVELS, default=2): cv.int_range(min=0, max=8),
        cv.Optional(CONF_MOD_RATIO, default=1.238): cv.float_range(min=1.001),
        cv.Optional(CONF_FILL_TO_LEVEL, default=4.0): cv.float_range(min=1.0),
    }
).extend(spi.spi_device_schema(False, "1MHz"))


async def to_code(config):
    var = cg.new_Pvariable(config[CONF_OUTPUT_ID], config[CONF_NUM_LEDS])
    cg.add(var.set_max_brightness(config[CONF_MAX_BRIGHTNESS]))
    cg.add(var.set_brightness_gamma(config[CONF_BRIGHTNESS_GAMMA]))
    cg.add(var.set_max_current(config[CONF_MAX_CURRENT]))
    cg.add(var.set_led_current(config[CONF_LED_CURRENT]))
    cg.add(var.set_usb_guard(config[CONF_USB_MAX_LEVEL], config[CONF_USB_MAX_CURRENT]))
    cg.add(var.set_scale(config[CONF_VIRTUAL_POSITIONS], config[CONF_MODIFIER_ONLY_LEVELS],
                         config[CONF_MOD_RATIO], config[CONF_FILL_TO_LEVEL]))
    await light.register_light(var, config)
    await spi.register_spi_device(var, config)
    await cg.register_component(var, config)
