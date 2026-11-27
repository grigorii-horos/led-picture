# HTTP API of the picture

The board serves a small JSON API on port 80. `tools/led.py` and `tools/flags.py` use it
(through `tools/board.py`); anything else on the LAN can too.

If the device profile sets `http_token_secret`, every call needs the header
`X-Token: <that secret>`; without it the API is open to the local network.

| call | what | answer |
|---|---|---|
| `GET /api/status` | what plays, the flags, the grid | `{"playing", "flags", "w", "h", "version": "LPS2", "free_kb", "last_upload"}` |
| `GET /api/list` | the library | `{"names": [...], "free_kb"}` |
| `POST /api/upload?name=NAME` | body = a scene file `.lps` (LPS2, docs/format.md; `Content-Type: application/octet-stream`, `Content-Length` required); stored in the library, played, the picture switched on | `{"ok": true, "free_kb"}` |
| `POST /api/play?name=NAME` | play from the library (switches the picture on) | `{"ok": true}` |
| `POST /api/delete?name=NAME` | delete from the library | `{"ok": true}` |
| `POST /api/flags?set=a=1,b&clear=c` | values for the animations' `when` conditions: `set` = comma list of `key=value` (a bare key = `key=true`), `clear` = keys to forget (`*` = all) | `{"ok": true, "flags"}` |

Every POST needs a `Content-Length` header, also without a body (`curl -d ''`).

Errors: HTTP 4xx/5xx with `{"ok": false, "error": "..."}`. A scene made for another
grid is refused (`made for 13x11, this picture is 16x16`), and so is one the player cannot load
(the core's error, e.g. `zlib body is corrupt`), and one that needs more memory than the
board has free (HTTP 413, `not enough memory: ...`): the old copy stays. A new copy must fit in
the library next to the old one of the same name (`no space in the library: delete an animation first`). A broken upload (connection lost)
leaves the library as it was.

The body of an upload is buffered in PSRAM, so its size is limited by the free PSRAM
(several MB on 8 MB PSRAM); scenes are far smaller.

Home Assistant uses the ESPHome API instead (actions `esphome.<node>_upload_begin/_data/_end`,
`_play`, `_delete`, `_flags`), which `led.py --ha` speaks too.

Example:

```sh
curl -s http://picture.local/api/status
curl -s -X POST --data-binary @sakura.lps -H 'Content-Type: application/octet-stream' \
  'http://picture.local/api/upload?name=sakura'
curl -s -d '' 'http://picture.local/api/flags?set=season=winter,weather=2'
curl -s -d '' 'http://picture.local/api/play?name=sakura'
```
