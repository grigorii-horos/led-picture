# The portable scene core (lp::Player, docs/format.md): the same C++ as tools/lpsim and the emulator.
# Loaded by the strip drivers (AUTO_LOAD), no config; firmware/player.h is the glue around it.
from esphome.components.esp32 import add_idf_sdkconfig_option
from esphome.coroutine import CoroPriority, coroutine_with_priority

CODEOWNERS = []


# The core allocates with plain new (std::vector): a scene's inflated body and its clip buffer can
# be up to 1 MiB each, more than the internal RAM. Let malloc take PSRAM too (blocks over
# CONFIG_SPIRAM_MALLOC_ALWAYSINTERNAL, 16 KB by default, go there; smaller ones stay internal).
# The psram component picks CAPS_ALLOC (one choice of three), so this runs last and replaces it.
@coroutine_with_priority(CoroPriority.FINAL)
async def to_code(config):
    add_idf_sdkconfig_option("CONFIG_SPIRAM_USE_CAPS_ALLOC", False)
    add_idf_sdkconfig_option("CONFIG_SPIRAM_USE_MALLOC", True)
