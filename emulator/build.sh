#!/bin/sh
# Builds emulator/lp.js from the firmware core (firmware/components/lp_core) with emscripten: one file with the
# wasm embedded (no fetch, so index.html works from file://). lp.js is committed; rerun this after any change to
# the core and commit lp.js with lp.js.sha (the hash of the sources it was built from: test_wasm_parity.py
# test_lpjs_is_current fails while it does not match them).
#   source ~/.cache/claude-work/emsdk/emsdk_env.sh && emulator/build.sh
set -eu
here=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$here/.." && pwd)
core="$root/firmware/components/lp_core"
em++ -Os -std=c++17 -I"$core" -o "$here/lp.js" "$here/lp_wasm.cpp" "$core"/*.cpp \
  -sUSE_ZLIB=1 -sFILESYSTEM=0 -sSINGLE_FILE=1 -sMODULARIZE=1 -sEXPORT_NAME=createLP -sALLOW_MEMORY_GROWTH=1 \
  -sENVIRONMENT=web,node -sEXPORTED_FUNCTIONS=_malloc,_free,_lp_new,_lp_load,_lp_error,_lp_value_keys,_lp_set,_lp_clear,_lp_step,_lp_reseed,_lp_set_crosstalk,_lp_render,_lp_level_q8,_lp_w,_lp_h,_lp_time_ms \
  -sEXPORTED_RUNTIME_METHODS=cwrap,UTF8ToString,HEAPU8,HEAPU16 -sNO_EXIT_RUNTIME=1
# sources hash: sha256 over the sha256sum lines (sorted by path) of the core, lp_wasm.cpp and this script
(cd "$root" && sha256sum firmware/components/lp_core/*.cpp firmware/components/lp_core/*.h emulator/lp_wasm.cpp \
  emulator/build.sh | LC_ALL=C sort -k2 | sha256sum | cut -d' ' -f1) >| "$here/lp.js.sha"
ls -l "$here/lp.js"
