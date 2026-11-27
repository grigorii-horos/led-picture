#!/bin/sh
# Builds emulator/lp.js (the wasm is embedded in it) from the firmware core (firmware/components/lp_core) with emscripten.
# The result (one file, the wasm is embedded: no fetch, so index.html works from file://) is committed.
#   source ~/.cache/claude-work/emsdk/emsdk_env.sh && emulator/build.sh
set -eu
here=$(cd "$(dirname "$0")" && pwd)
core="$here/../firmware/components/lp_core"
em++ -Os -std=c++17 -I"$core" -o "$here/lp.js" "$here/lp_wasm.cpp" "$core"/*.cpp \
  -sUSE_ZLIB=1 -sFILESYSTEM=0 -sSINGLE_FILE=1 -sMODULARIZE=1 -sEXPORT_NAME=createLP -sALLOW_MEMORY_GROWTH=1 \
  -sENVIRONMENT=web,node -sEXPORTED_FUNCTIONS=_malloc,_free,_lp_new,_lp_load,_lp_error,_lp_value_keys,_lp_set,_lp_clear,_lp_step,_lp_reseed,_lp_set_crosstalk,_lp_render,_lp_level_q8,_lp_w,_lp_h,_lp_time_ms \
  -sEXPORTED_RUNTIME_METHODS=cwrap,UTF8ToString,HEAPU8,HEAPU16 -sNO_EXIT_RUNTIME=1
ls -l "$here/lp.js"
