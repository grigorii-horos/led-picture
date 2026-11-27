#!/usr/bin/env python3
"""led.py - uploads scenes (.lps, LPS2: docs/format.md, built by tools/scenes.py) to an LED picture's
library over its HTTP API (or over Home Assistant), then plays them; also plays, deletes, lists.
The board: --host HOST, or --profile PROFILE.json (its address and token)."""

import argparse
import json
import os
import struct
import sys
import time
import urllib.request
from pathlib import Path


def lps_size(data):
    """(w, h) from a scene file's LPS2 header (docs/format.md); ValueError if it is not one"""
    if len(data) < 20 or data[:4] != b"LPS2":
        raise ValueError("not an LPS2 scene (build it with tools/scenes.py)")
    version = struct.unpack_from("<H", data, 4)[0]
    if version != 2:
        raise ValueError(f"LPS2 version {version}, the board reads 2")
    return data[6], data[7]


CHUNK_INTS = 4000         # 12 KB per upload_data call

SHORT_HELP = """Usage: led.py [OPTIONS] FILE.lps        upload a scene and play it
       led.py --play NAME | --delete NAME | --list   (with --host / --profile)

Options:
      --host HOST       The picture's address (IP or name[:port])
      --profile FILE    Device profile: the address (network.static_ip, else NAME.local) and token
      --ha [NODE]       Through Home Assistant instead (HOME_ASSISTANT_URL / _KEY; node: led_picture)
  -b, --brightness PCT  Also set the brightness, 1-100 % (--ha only)
  -n, --dry-run         Only check the file (grid size, header), send nothing
      --name NAME       Name in the library (default: the file name)
      --play NAME       Play a scene from the library
      --delete NAME     Delete from the library
      --list            What the library holds
  -H, --help-full       Full help
  -h, --help            This help
"""
FULL_HELP = """
FILE.lps is a scene (LPS2, docs/format.md), built from a generator by tools/scenes.py (built
scenes are in .build/scenes/<grid>/). It is uploaded to the library on the board (name = file
name without the extension) and switched on at once. The library lives on the board; no
computer is needed to show it. A scene made for another grid than the picture's is refused.

To look at a scene before uploading: tools/scenes.py sheet, or the emulator (emulator/index.html).

Needs: python3; HOME_ASSISTANT_URL, HOME_ASSISTANT_KEY (only with --ha).

Examples:
  led.py --profile profiles/devices/picture-13x11-hd107s.json .build/scenes/13x11/forest.lps
  led.py --host picture.local --list
  led.py --host picture.local --play forest
"""


def die(msg, code=1):
    print(f"❌ {msg}", file=sys.stderr)
    sys.exit(code)


# ------------------------------------------------------------------ Home Assistant

HA_NODE = "led_picture"


def ha(path, payload=None):
    url, key = os.environ.get("HOME_ASSISTANT_URL"), os.environ.get("HOME_ASSISTANT_KEY")
    if not url or not key:
        die("no HOME_ASSISTANT_URL / HOME_ASSISTANT_KEY in the environment")
    req = urllib.request.Request(url + path, data=None if payload is None else json.dumps(payload).encode(),
                                 headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                                 method="GET" if payload is None else "POST")
    with urllib.request.urlopen(req, timeout=30) as r:
        body = r.read()
    if not body:
        return None
    try:
        return json.loads(body)
    except ValueError:
        return body.decode()


def call(service, **data):
    try:
        ha(f"/api/services/esphome/{HA_NODE}_{service}", data)
    except Exception as e:
        die(f"HA refused {service}: {e}")


def device_text(name_part):
    try:
        st = ha(f"/api/states/sensor.{HA_NODE}_{name_part}")
    except Exception as e:
        die(f"Home Assistant at {os.environ.get('HOME_ASSISTANT_URL')}: {e}")
    v = st.get("state") if isinstance(st, dict) else None
    return None if v in (None, "unknown", "unavailable", "") else v


def upload_ha(name, blob):
    ints = [int.from_bytes(blob[i:i + 3].ljust(3, b"\0"), "big") for i in range(0, len(blob), 3)]
    call("upload_begin", name=name, size=len(blob))
    for k in range(0, len(ints), CHUNK_INTS):
        call("upload_data", offset=k * 3, data=ints[k:k + CHUNK_INTS])
        print(f"\r🔄 Uploading {min(100, (k + CHUNK_INTS) * 100 // len(ints))} %", end="", flush=True)
    print()
    before = device_text("upload_status") or ""
    call("upload_end")
    # the board reports "<seq> <name>: ok, <free> KB free" or "...: error: ..."
    for _ in range(40):
        time.sleep(0.5)
        st = device_text("upload_status") or ""
        if st and st != before:
            if ": ok" not in st or "play failed" in st:
                die(f"the picture refused {name}: {st.split(' ', 1)[-1]}")
            return st.split(", ", 1)[-1]
    die(f"the picture did not answer the upload of {name} (sensor.{HA_NODE}_upload_status)")


# ------------------------------------------------------------------ main

def board_from(a):
    """the Board for --host / --profile (None with --ha)"""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from board import Board
    if a.host:
        return Board(a.host)
    import profiles
    try:
        d = profiles.load_device(a.profile)
    except profiles.ProfileError as e:
        die(f"profile error: {e}")
    host = (d.get("network") or {}).get("static_ip") or f"{d['name']}.local"
    token = None
    if d.get("http_token_secret"):
        sec = Path(__file__).resolve().parent.parent / "secrets.yaml"
        for line in sec.read_text().splitlines() if sec.is_file() else []:
            k, _, v = line.partition(":")
            if k.strip() == d["http_token_secret"]:
                token = v.strip().strip('"\'')
        if token is None:
            die(f"{d['http_token_secret']} not found in secrets.yaml")
    return Board(host, token)


def main():
    global HA_NODE
    ap = argparse.ArgumentParser(add_help=False)
    ap.add_argument("file", nargs="?")
    ap.add_argument("--host")
    ap.add_argument("--profile")
    ap.add_argument("--ha", nargs="?", const="led_picture")
    ap.add_argument("-b", "--brightness", type=int)
    ap.add_argument("-n", "--dry-run", action="store_true")
    ap.add_argument("--name")
    ap.add_argument("--play")
    ap.add_argument("--delete")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("-H", "--help-full", action="store_true")
    ap.add_argument("-h", "--help", action="store_true")
    a = ap.parse_args()

    if a.help or a.help_full:
        print(SHORT_HELP + (FULL_HELP if a.help_full else ""))
        return
    if a.brightness is not None and not (a.ha and 1 <= a.brightness <= 100):
        die("--brightness: 1-100, with --ha only", 2)
    remote = a.play or a.delete or a.list or (a.file and not a.dry_run)
    if remote and not (a.host or a.profile or a.ha):
        die("which picture? --host HOST, --profile FILE or --ha", 2)
    if a.ha:
        HA_NODE = a.ha
    from board import BoardError  # noqa: E402  (board_from put tools/ on sys.path)
    try:
        bd = None if a.ha or not remote else board_from(a)
        if a.list:
            names = bd.list() if bd else (device_text("library") or "").split(", ")
            print("📚 " + (", ".join(n for n in names if n) or "empty"))
            return
        if a.play:
            bd.play(a.play) if bd else call("play", name=a.play)
            print(f"▶️  {a.play}")
        elif a.delete:
            bd.delete(a.delete) if bd else call("delete", name=a.delete)
            print(f"🗑️  {a.delete}")
            return
        elif a.file:
            p = Path(a.file)
            if not p.is_file():
                die(f"no such file: {p}")
            if p.suffix != ".lps":
                die(f"{p.name}: a .lps scene expected")
            blob = p.read_bytes()
            try:
                w, h = lps_size(blob)
            except ValueError as e:
                die(f"{p.name}: {e}")
            if a.dry_run:
                print(f"🔍 {p.name}: LPS2 {w}x{h}, {len(blob)} bytes; dry-run: nothing sent")
                return
            name = a.name or p.stem
            if len(name.encode()) > 31:
                die("the name is longer than 31 bytes")
            if bd:
                st = bd.status()
                if (st.get("w"), st.get("h")) != (w, h):
                    die(f"{p.name} is made for {w}x{h}, the picture is {st.get('w')}x{st.get('h')}")
                free = f"{bd.upload(name, blob)} KB free"
            else:
                free = upload_ha(name, blob)
            print(f"✅ {name}: in the library and playing ({len(blob) // 1024} KB, {free})")
        else:
            print(SHORT_HELP, file=sys.stderr)
            sys.exit(2)
    except BoardError as e:
        die(str(e))
    if a.brightness:
        try:
            ha("/api/services/light/turn_on", {"entity_id": f"light.{HA_NODE}", "brightness_pct": a.brightness})
        except Exception:
            print("⚠️ the brightness was not set", file=sys.stderr)


if __name__ == "__main__":
    main()
