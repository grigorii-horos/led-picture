"""build.py: device profile -> device_config.h + ESPHome yaml."""
import json
import re

import yaml

from conftest import ROOT, load_tool

build = load_tool("build")
profiles = load_tool("profiles")
DEMO = ROOT / "profiles" / "devices" / "picture-13x11-hd107s.json"


def test_layout_columns_serpentine_bottom_left():
    t = build.layout_table(13, 11, {"start_corner": "bottom-left", "direction": "columns", "serpentine": True})
    assert t[0] == 10 * 13 + 0      # first LED: bottom-left
    assert t[10] == 0 * 13 + 0      # up the first column
    assert t[11] == 0 * 13 + 1      # second column comes down
    assert t[21] == 10 * 13 + 1
    assert sorted(t) == list(range(143))


def test_layout_rows_plain_top_left():
    t = build.layout_table(16, 16, {"start_corner": "top-left", "direction": "rows", "serpentine": False})
    assert t == list(range(256))


def test_layout_rows_serpentine_top_right():
    t = build.layout_table(4, 2, {"start_corner": "top-right", "direction": "rows", "serpentine": True})
    assert t == [3, 2, 1, 0, 4, 5, 6, 7]


def test_device_config_h(tmp_path):
    build.render(profiles.load_device(DEMO), tmp_path)
    h = (tmp_path / "device_config.h").read_text()
    assert "#define LP_W 13" in h and "#define LP_H 11" in h and "#define LP_N 143" in h
    assert "LP_PIX_CAP" not in h   # no frame buffer since scene format v2
    assert "LP_LED_XY[LP_N] = {130, 117," in h


class Loader(yaml.SafeLoader):
    pass


Loader.add_constructor("!secret", lambda l, n: "!secret " + l.construct_scalar(n))

# what legitimately differs from the hand-written reference: file locations
IGNORE = [("esphome", "includes"), ("external_components",), ("esp32", "partitions"), ("wifi", "ap", "ssid")]


def no_comments(v):
    """C++ comment lines inside lambdas are not behaviour"""
    if isinstance(v, dict):
        return {k: no_comments(x) for k, x in v.items()}
    if isinstance(v, list):
        return [no_comments(x) for x in v]
    if isinstance(v, str) and "\n" in v:
        lines = (re.sub(r"\s*//.*$", "", l) for l in v.split("\n"))
        return "\n".join(l for l in lines if l.strip())
    return v


def strip(d):
    d = no_comments(d)
    for path in IGNORE:
        cur = d
        for k in path[:-1]:
            cur = cur.get(k, {})
        cur.pop(path[-1], None)
    return d


def test_render_ours_matches_reference(tmp_path):
    mine = tmp_path / "mine.json"
    mine.write_text(json.dumps({"extends": str(DEMO), "name": "led-picture", "friendly_name": "LED Picture",
                                "network": {"static_ip": "192.0.2.36", "gateway": "192.0.2.1",
                                            "subnet": "255.255.255.0", "dns": "192.0.2.200"}}))
    out = build.render(profiles.load_device(mine), tmp_path / "out")
    got = strip(yaml.load(out.read_text(), Loader))
    # what the HTTP API added (Task 6): the queue poll and remembering what HTTP plays
    assert got.pop("interval")[0]["then"][0]["lambda"] == "led_player::http_poll();"
    boot = got["esphome"]["on_boot"]["then"][0]
    lam = boot["lambda"]
    i, j = lam.index("led_player::on_played"), lam.index("};") + 2
    boot["lambda"] = (lam[:i] + lam[j:]).replace("\n\n", "\n")
    scale = {k: got["light"][0].pop(k) for k in ("virtual_positions", "modifier_only_levels", "mod_ratio", "fill_to_level")}
    assert scale == {"virtual_positions": 51, "modifier_only_levels": 2, "mod_ratio": 1.238, "fill_to_level": 4}
    # what the player on the core added (Task 10): the render time sensor
    rt = [x for x in got["sensor"] if x.get("name") == "Render time"]
    assert len(rt) == 1 and rt[0]["lambda"] == "return led_player::render_us_minute;"
    got["sensor"].remove(rt[0])
    want = strip(yaml.load((ROOT / "tests" / "fixtures" / "reference-led-picture.yaml").read_text(), Loader))
    assert got == want


def test_one_wire_profile_renders_ws2812_driver(tmp_path):
    out = build.render(profiles.load_device(ROOT / "profiles" / "devices" / "matrix-16x16-ws2812b.json"), tmp_path)
    y = yaml.load(out.read_text(), Loader)
    light = y["light"][0]
    assert light["platform"] == "ws2812_like" and light["pin"] == "GPIO5" and light["num_leds"] == 256
    assert light["chipset"] == "WS2812B" and light["rgb_order"] == "GRB"
    assert "spi" not in y and "usb_max_level" not in light
    assert y["time"][0]["platform"] == "sntp"
    assert "#define LP_GLOBAL_LEVELS 0" in (tmp_path / "device_config.h").read_text()


def test_dummy_secrets_key_is_valid(tmp_path):
    import base64
    d = profiles.load_device(DEMO)
    build.write_dummy_secrets(d, tmp_path / "s.yaml")
    key = yaml.safe_load((tmp_path / "s.yaml").read_text())["led_picture_api_key"]
    raw = base64.b64decode(key)
    assert len(raw) == 32 and raw != bytes(32)



def test_friendly_name_with_yaml_specials_and_long_utf8(tmp_path):
    for name in ("Картина: лес", "a" * 40, "Светодиодная картина в спальне", 'He said "hi" # not a comment'):
        mine = tmp_path / "mine.json"
        mine.write_text(json.dumps({"extends": str(DEMO), "name": "led-picture", "friendly_name": name}))
        out = build.render(profiles.load_device(mine), tmp_path / "out")
        y = yaml.load(out.read_text(), Loader)
        assert y["esphome"]["friendly_name"] == name
        ssid = y["wifi"]["ap"]["ssid"]
        assert len(ssid.encode()) <= 32 and ssid.endswith(" Fallback") and name.startswith(ssid[:-len(" Fallback")])
