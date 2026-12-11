"""Device and strip profiles: schema, defaults, errors that name the bad field."""
import json

import pytest

from conftest import ROOT, load_tool

profiles = load_tool("profiles")
DEMOS = sorted((ROOT / "profiles" / "devices").glob("*.json"))


@pytest.mark.parametrize("path", DEMOS, ids=lambda p: p.stem)
def test_demo_profiles_valid(path):
    d = profiles.load_device(path)
    assert d["strip_profile"]["id"] == d["strip"]
    assert d["grid"]["width"] * d["grid"]["height"] > 0


def test_at_least_three_demos():
    assert len(DEMOS) >= 3


@pytest.mark.parametrize("sid", [p.stem for p in (ROOT / "profiles" / "strips").glob("*.json")])
def test_strip_profiles_valid(sid):
    s = profiles.load_strip(sid)
    assert s["id"] == sid


def broken(tmp_path, change):
    d = json.loads((ROOT / "profiles" / "devices" / "picture-13x11-hd107s.json").read_text())
    change(d)
    p = tmp_path / "bad.json"
    p.write_text(json.dumps(d))
    return p


@pytest.mark.parametrize("change, path", [
    (lambda d: d.update(strip="nope"), "$.strip"),
    (lambda d: d["grid"].update(width=0), "$.grid.width"),
    (lambda d: d["pins"].pop("clock"), "$.pins.clock"),
    (lambda d: d["brightness"].update(virtual_positions=300), "$.brightness.virtual_positions"),
    (lambda d: d["layout"].update(start_corner="middle"), "$.layout.start_corner"),
    (lambda d: d.update(network={"static_ip": "192.0.2.5"}), "$.network.gateway"),
    (lambda d: d["grid"].update(width=200, height=200), "$.grid"),
])
def test_bad_profile_reports_path(tmp_path, change, path):
    with pytest.raises(profiles.ProfileError) as e:
        profiles.load_device(broken(tmp_path, change))
    assert e.value.json_path == path


def test_extends_merges(tmp_path):
    base = ROOT / "profiles" / "devices" / "picture-13x11-hd107s.json"
    p = tmp_path / "mine.json"
    p.write_text(json.dumps({"extends": str(base), "name": "mine", "network": {"static_ip": "10.0.0.5", "gateway": "10.0.0.1"}}))
    d = profiles.load_device(p)
    assert d["name"] == "mine" and d["grid"]["width"] == 13 and d["network"]["static_ip"] == "10.0.0.5"


def test_one_wire_brightness_defaults(tmp_path):
    d = json.loads((ROOT / "profiles" / "devices" / "matrix-16x16-ws2812b.json").read_text())
    d.pop("brightness", None)
    p = tmp_path / "m.json"
    p.write_text(json.dumps(d))
    b = profiles.load_device(p)["brightness"]
    assert (b["virtual_positions"], b["modifier_only_levels"]) == (0, 0)


def test_spi_brightness_defaults_stay(tmp_path):
    d = json.loads((ROOT / "profiles" / "devices" / "picture-13x11-hd107s.json").read_text())
    d.pop("brightness")
    p = tmp_path / "h.json"
    p.write_text(json.dumps(d))
    b = profiles.load_device(p)["brightness"]
    assert (b["virtual_positions"], b["modifier_only_levels"]) == (51, 2)


def test_strip_id_must_be_a_name(tmp_path):
    with pytest.raises(profiles.ProfileError) as e:
        profiles.load_device(broken(tmp_path, lambda d: d.update(strip="../devices/matrix-16x16-ws2812b")))
    assert e.value.json_path == "$.strip"
