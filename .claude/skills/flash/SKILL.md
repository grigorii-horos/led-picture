---
name: flash
description: Rebuild and flash a picture after a git pull or a profile change, then check it. Use for "update the firmware", "after a pull".
---

# Rebuild and flash

1. `git pull` (if asked), `pytest -q` - stop on failures.
2. Generate and compile: `python3 tools/build.py <profile> --compile`. Read errors: profile
   errors name the field (`$.path`); compile errors point into `firmware/`.
3. **Ask before flashing**, then over the network: `python3 tools/build.py <profile> --upload
   --device <ip>` (USB only if the board is not on the network).
4. If the blob format changed (`tools/led.py` ANIM_MAGIC / firmware ANIM_MAGIC, e.g. LD15 ->
   LD16): re-upload every animation (`tools/led.py <file> --profile <profile>`); old ones are
   refused with "not an LD16 animation".
5. Check: `curl http://<ip>/api/status` (grid, version, playing), `tools/led.py --list
   --profile <profile>`, the picture plays; with HA the flags sensor updates.
