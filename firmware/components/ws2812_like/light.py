import esphome.codegen as cg
from esphome import pins
from esphome.components import light
import esphome.config_validation as cv
from esphome.const import CONF_NUM_LEDS, CONF_OUTPUT_ID, CONF_PIN

AUTO_LOAD = ["lp_common", "lp_core"]

CONF_CHIPSET = "chipset"
CONF_RGB_ORDER = "rgb_order"
CONF_MAX_BRIGHTNESS = "max_brightness"
CONF_BRIGHTNESS_GAMMA = "brightness_gamma"
CONF_MAX_CURRENT = "max_current"
CONF_LED_CURRENT = "led_current"
CONF_VIRTUAL_POSITIONS = "virtual_positions"
CONF_MODIFIER_ONLY_LEVELS = "modifier_only_levels"
CONF_MOD_RATIO = "mod_ratio"
CONF_FILL_TO_LEVEL = "fill_to_level"

ns = cg.esphome_ns.namespace("ws2812_like")
Ws2812LikeStrip = ns.class_("Ws2812LikeStrip", light.AddressableLight)

# bit timings in 0.1 us ticks (RMT at 10 MHz): T0H, T0L, T1H, T1L
CHIPSETS = {"WS2812B": (4, 8, 8, 4), "WS2812": (4, 8, 8, 4), "WS2815": (3, 10, 10, 3), "SK6812": (3, 9, 6, 6)}
ORDERS = ["RGB", "RBG", "GRB", "GBR", "BRG", "BGR"]

CONFIG_SCHEMA = light.ADDRESSABLE_LIGHT_SCHEMA.extend(
    {
        cv.GenerateID(CONF_OUTPUT_ID): cv.declare_id(Ws2812LikeStrip),
        cv.Required(CONF_PIN): pins.internal_gpio_output_pin_number,
        cv.Required(CONF_NUM_LEDS): cv.positive_not_null_int,
        cv.Optional(CONF_CHIPSET, default="WS2812B"): cv.one_of(*CHIPSETS, upper=True),
        cv.Optional(CONF_RGB_ORDER, default="GRB"): cv.one_of(*ORDERS, upper=True),
        cv.Optional(CONF_MAX_BRIGHTNESS, default="100%"): cv.percentage,
        cv.Optional(CONF_BRIGHTNESS_GAMMA, default=1.0): cv.positive_float,
        cv.Optional(CONF_MAX_CURRENT, default=0): cv.int_range(min=0),
        cv.Optional(CONF_LED_CURRENT, default=12): cv.int_range(min=1, max=100),
        cv.Optional(CONF_VIRTUAL_POSITIONS, default=0): cv.int_range(min=0, max=254),
        cv.Optional(CONF_MODIFIER_ONLY_LEVELS, default=0): cv.int_range(min=0, max=8),
        cv.Optional(CONF_MOD_RATIO, default=1.238): cv.float_range(min=1.001),
        cv.Optional(CONF_FILL_TO_LEVEL, default=4.0): cv.float_range(min=1.0),
    }
)


async def to_code(config):
    var = cg.new_Pvariable(config[CONF_OUTPUT_ID], config[CONF_NUM_LEDS])
    cg.add(var.set_pin(config[CONF_PIN]))
    t = CHIPSETS[config[CONF_CHIPSET]]
    cg.add(var.set_timing(*t))
    cg.add(var.set_order(ORDERS.index(config[CONF_RGB_ORDER])))
    cg.add(var.set_max_brightness(config[CONF_MAX_BRIGHTNESS]))
    cg.add(var.set_brightness_gamma(config[CONF_BRIGHTNESS_GAMMA]))
    cg.add(var.set_max_current(config[CONF_MAX_CURRENT]))
    cg.add(var.set_led_current(config[CONF_LED_CURRENT]))
    cg.add(var.set_scale(config[CONF_VIRTUAL_POSITIONS], config[CONF_MODIFIER_ONLY_LEVELS],
                         config[CONF_MOD_RATIO], config[CONF_FILL_TO_LEVEL]))
    await light.register_light(var, config)
    await cg.register_component(var, config)
