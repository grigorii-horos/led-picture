"""Task 3: values, conditions, map states, tint, scene brightness (docs/format.md)."""
import json
import re
from pathlib import Path

import pytest

from scene import Scene, ByValue, parse_when
from .lpshelper import ROOT

FIX = json.loads((ROOT / "tests" / "core" / "fixtures" / "when_cases.json").read_text())


def write(tmp_path, sc, name="s.lps"):
    p = tmp_path / name
    sc.write(p)
    return p


def px0(frame, i=0):
    return frame["px"][i * 3:i * 3 + 3]


def over(s, d, a):
    return (s * 256 * a + d * 256 * (255 - a) + 127) // 255


# --- tint ------------------------------------------------------------------------------------------

def test_tint_acts_only_below(tmp_path, lpsim):
    sc = Scene(2, 1)
    sc.layer("low", z=3).state([(255, 0, 0, 255)] * 2)               # tinted everywhere
    sc.layer("high", z=7).state([(0, 0, 0, 0), (0, 255, 0, 255)])    # right pixel above the tint
    sc.tint((0, 0, 255, 128), z=5)
    f = lpsim.trace(write(tmp_path, sc))[0]
    assert px0(f, 0) == [over(0, 255, 128), 0, over(255, 0, 128)]    # veil over red
    assert px0(f, 1) == [0, 255 * 256, 0]                            # layer 7 untouched


def test_tint_fades_with_condition(tmp_path, lpsim):
    sc = Scene(1, 1)
    sc.layer("l", z=0).state([(200, 200, 200, 255)])
    sc.tint((0, 0, 0, 255), when="time=night", z=1, fade_ms=1000)
    tr = lpsim.trace(write(tmp_path, sc), "--set", "time=day", "--set-at", "200:time=night", "--ms", 1600)
    r = [t["px"][0] for t in tr]
    assert r[0] == 200 * 256 and r[5] == 200 * 256               # day: no veil
    assert all(a >= b for a, b in zip(r, r[1:]))                  # monotone fade-in
    mid = r[5 + 12]                                               # ~480 ms after the change
    assert 200 * 256 * 0.40 < mid < 200 * 256 * 0.65
    assert r[-1] == 0


# --- map states ------------------------------------------------------------------------------------

def seasons(tmp_path, fade=1000):
    sc = Scene(1, 1)
    L = sc.layer("map")
    L.state([(255, 0, 0, 255)], when="season=summer", fade_ms=fade)
    L.state([(0, 0, 255, 255)], when="season=winter", fade_ms=fade)
    L.state([(0, 255, 0, 255)], when="season=autumn", fade_ms=fade)
    return write(tmp_path, sc)


def test_map_state_crossfade(tmp_path, lpsim):
    tr = lpsim.trace(seasons(tmp_path), "--set", "season=summer", "--set-at", "400:season=winter", "--ms", 2000)
    at = {t["t"]: t["px"] for t in tr}
    assert at[0] == [255 * 256, 0, 0] and at[400] == [255 * 256, 0, 0]
    half = at[880]                                                # 480 ms into the 1000 ms fade
    assert abs(half[2] - 0.48 * 255 * 256) < 0.02 * 255 * 256 and abs(half[0] - 0.52 * 255 * 256) < 0.02 * 255 * 256
    assert at[1520] == [0, 0, 255 * 256]


def test_map_state_change_mid_fade_continues(tmp_path, lpsim):
    tr = lpsim.trace(seasons(tmp_path), "--set", "season=summer", "--set-at", "400:season=winter",
                     "--set-at", "700:season=autumn", "--ms", 2400)
    px = [t["px"] for t in tr]
    jump = max(abs(a[c] - b[c]) for a, b in zip(px, px[1:]) for c in range(3))
    assert jump < 0.06 * 255 * 256                                # 40 ms steps of a 1000 ms fade: no jump
    at = {t["t"]: t["px"] for t in tr}
    assert at[640][0] > 0 and at[640][2] > 0                      # red -> blue under way
    assert at[880][1] > 0 and at[880][2] > 0                      # green rising while blue still there
    assert at[2400] == [0, 255 * 256, 0]


def test_no_state_matches_is_transparent(tmp_path, lpsim):
    sc = Scene(1, 1)
    sc.layer("base").state([(10, 10, 10, 255)])
    sc.layer("map").state([(255, 0, 0, 255)], when="season=summer", fade_ms=0)
    p = write(tmp_path, sc)
    assert px0(lpsim.trace(p, "--set", "season=summer")[0]) == [255 * 256, 0, 0]
    assert px0(lpsim.trace(p, "--set", "season=winter")[0]) == [10 * 256] * 3
    assert px0(lpsim.trace(p)[0]) == [10 * 256] * 3               # no value at all


def test_first_matching_state_wins(tmp_path, lpsim):
    sc = Scene(1, 1)
    L = sc.layer("map")
    L.state([(255, 0, 0, 255)], when="weather>=1")
    L.state([(0, 255, 0, 255)], when="weather>=0")
    p = write(tmp_path, sc)
    assert px0(lpsim.trace(p, "--set", "weather=3")[0]) == [255 * 256, 0, 0]
    assert px0(lpsim.trace(p, "--set", "weather=0")[0]) == [0, 255 * 256, 0]


# --- layers with `when` fade -----------------------------------------------------------------------

def test_layer_when_fades_in_and_out(tmp_path, lpsim):
    sc = Scene(1, 1)
    sc.layer("base").state([(0, 0, 0, 255)])
    sc.layer("tv", when="time=night", fade_ms=500).state([(200, 200, 200, 255)])
    p = write(tmp_path, sc)
    tr = lpsim.trace(p, "--set", "time=day", "--set-at", "200:time=night", "--set-at", "1000:time=day", "--ms", 1800)
    v = {t["t"]: t["px"][0] for t in tr}
    assert v[0] == 0 and v[200] == 0
    assert 0 < v[360] < 200 * 256 and v[760] == 200 * 256          # no pop: ramp up in ~500 ms
    assert 0 < v[1240] < 200 * 256 and v[1760] == 0                # and ramp down
    ramp = [t["px"][0] for t in tr if 200 <= t["t"] <= 760]
    assert ramp == sorted(ramp) and len(set(ramp)) > 6


# --- values driving a position continuously --------------------------------------------------------

def sun_scene(tmp_path):
    sc = Scene(1, 5)
    sc.layer("sun", dy=ByValue("sun", {0: 0, 1000: 2})).state([(255, 255, 255, 255) if y == 1 else (0, 0, 0, 0)
                                                             for y in range(5)])
    return write(tmp_path, sc)


def col(frame):
    return [frame["px"][y * 3] for y in range(5)]


def test_numeric_value_moves_layer_continuously(tmp_path, lpsim):
    p = sun_scene(tmp_path)
    full = 255 * 256
    assert col(lpsim.trace(p, "--set", "sun=0")[0]) == [0, full, 0, 0, 0]
    assert col(lpsim.trace(p, "--set", "sun=500")[0]) == [0, 0, full, 0, 0]
    assert col(lpsim.trace(p, "--set", "sun=1000")[0]) == [0, 0, 0, full, 0]
    q = col(lpsim.trace(p, "--set", "sun=250")[0])                 # half a pixel: two rows share it
    assert q[0] == 0 and q[3] == 0 and abs(q[1] - full / 2) < 300 and abs(q[2] - full / 2) < 300
    # clamped outside the range; missing value = first point
    assert col(lpsim.trace(p, "--set", "sun=5000")[0]) == [0, 0, 0, full, 0]
    assert col(lpsim.trace(p)[0]) == [0, full, 0, 0, 0]
    ramp = [col(t)[1] for t in lpsim.trace(p, "--set", "sun=0", "--set-at", "100:sun=500", "--ms", 120)]
    assert ramp[0] == full and ramp[-1] == 0


def test_numeric_value_changes_at_runtime(tmp_path, lpsim):
    p = sun_scene(tmp_path)
    tr = lpsim.trace(p, "--set", "sun=0", "--set-at", "80:sun=500", "--ms", 120)
    assert col(tr[1]) == [0, 255 * 256, 0, 0, 0] and col(tr[2]) == [0, 0, 255 * 256, 0, 0]


# --- scene brightness ------------------------------------------------------------------------------

def test_brightness_by_value(tmp_path, lpsim):
    sc = Scene(1, 1)
    sc.layer("l").state([(1, 1, 1, 255)])
    sc.brightness(ByValue("time", {"day": 1, "night": -1}))
    p = write(tmp_path, sc)
    assert lpsim.trace(p, "--set", "time=day")[0]["level"] == 256
    assert lpsim.trace(p, "--set", "time=night")[0]["level"] == -256
    assert lpsim.trace(p, "--set", "time=evening")[0]["level"] == 0
    assert lpsim.trace(p)[0]["level"] == 0


def test_brightness_constant_numeric_and_sum(tmp_path, lpsim):
    sc = Scene(1, 1)
    sc.layer("l").state([(1, 1, 1, 255)])
    sc.brightness(2)
    sc.brightness(ByValue("lux", {0: -2, 100: 2}))
    p = write(tmp_path, sc)
    assert lpsim.trace(p, "--set", "lux=50")[0]["level"] == 512
    assert lpsim.trace(p, "--set", "lux=0")[0]["level"] == 0
    assert lpsim.trace(p, "--set", "lux=100")[0]["level"] == 1024


# --- values table ----------------------------------------------------------------------------------

def test_unknown_keys_ignored_and_counted(tmp_path, lpsim):
    sc = Scene(1, 1)
    sc.layer("l", when="season=winter", fade_ms=0).state([(9, 9, 9, 255)])
    p = write(tmp_path, sc)
    tr = lpsim.trace(p, "--set", "nonsense=1", "--set", "x=y", "--set", "season=winter", "--ms", 80)
    assert tr[0]["ignored"] == 2 and px0(tr[0]) == [9 * 256] * 3
    assert {t["rebuilds"] for t in tr} == {1}                    # unknown keys do not rebuild


def test_cache_equivalent_with_fades(tmp_path, lpsim):
    sc = Scene(3, 3)
    sc.layer("base").state([(30, 40, 50, 255)] * 9)
    L = sc.layer("map")
    L.state([(255, 0, 0, 200)] * 9, when="season=summer", fade_ms=400)
    L.state([(0, 0, 255, 100)] * 9, when="season=winter", fade_ms=400)
    sc.layer("sun", dy=ByValue("sun", {0: 0, 100: 2})).state([(250, 250, 0, 255)] * 3 + [(0, 0, 0, 0)] * 6)
    sc.tint((10, 20, 90, 140), when="time=night", z=1, fade_ms=300)
    p = write(tmp_path, sc)
    args = ["--set", "season=summer", "--set-at", "200:season=winter", "--set-at", "300:sun=60",
            "--set-at", "500:time=night", "--ms", 1800]
    on, off = lpsim.trace(p, *args), lpsim.trace(p, *args, "--no-cache")
    assert [t["px"] for t in on] == [t["px"] for t in off]
    assert on[-1]["rebuilds"] < off[-1]["rebuilds"]
    assert on[-1]["rebuilds"] == on[-5]["rebuilds"]              # settled: nothing is rebuilt any more


# --- condition syntax parity -----------------------------------------------------------------------

@pytest.mark.parametrize("case", FIX, ids=[c["when"] for c in FIX])
def test_parse_when_matches_frozen_led_py(case):
    assert [[st, cl] for st, cl in parse_when(case["when"])] == case["alts"]


def test_parse_when_errors():
    for bad in ("", "a b", "x=", "a,b,c,d,e", "!!a", "k>x", "n" * 40):
        with pytest.raises(ValueError):
            parse_when(bad)


def q8(text):
    """the core's locale-free q8 parse (round half away from zero); None if not a plain decimal"""
    from fractions import Fraction
    if not re.fullmatch(r"[-+]?\d{1,9}(\.\d+)?", text):
        return None
    f = abs(Fraction(text)) * 256
    q = int(f + Fraction(1, 2))
    return -q if text.startswith("-") else q


def ref_lit(vals, lit):
    """the old player's lit_true (firmware/player.h)"""
    m = re.fullmatch(r"([^<>=]+)(<=|>=|<|>|=)?(.*)", lit)
    k, op, rhs = m.groups()
    if op is None:
        return vals.get(k) == "true"
    if k not in vals:
        return False
    if op == "=":
        return vals[k] in rhs.split("|")
    v, r = q8(vals[k]), q8(rhs)      # comparisons are in q8 (1/256) since the integer-math ruling
    if v is None:
        return False
    return {"<": v < r, ">": v > r, "<=": v <= r, ">=": v >= r}[op]


def ref_cond(vals, alts):
    return any(all(ref_lit(vals, l) for l in st) and not any(ref_lit(vals, l) for l in cl) for st, cl in alts)


ASSIGN = [
    {}, {"time": "night"}, {"time": "day", "weather": "0", "season": "summer"},
    {"time": "evening", "weather": "2", "season": "winter", "wash": "true"},
    {"time": "morning", "weather": "5", "season": "spring", "sun": "300", "wind": "9"},
    {"weather": "abc", "season": "autumn", "wash": "false", "key": "-2", "sun": "500"},
    {"weather": "1", "time": "night", "wind": "8", "key": "-1.5", "a": "true", "d": "true"},
]


@pytest.mark.parametrize("case", FIX, ids=[c["when"] for c in FIX])
def test_conditions_behave_like_old_player(tmp_path, lpsim, case):
    sc = Scene(1, 1)
    sc.layer("l", when=case["when"], fade_ms=0).state([(200, 100, 50, 255)])
    p = write(tmp_path, sc)
    for vals in ASSIGN:
        args = [a for k, v in vals.items() for a in ("--set", f"{k}={v}")]
        got = px0(lpsim.trace(p, *args)[0]) == [200 * 256, 100 * 256, 50 * 256]
        assert got == ref_cond(vals, case["alts"]), (case["when"], vals)


def test_q8_comparison_resolution(tmp_path, lpsim):
    sc = Scene(1, 1)
    sc.layer("l", when="x>=0.5", fade_ms=0).state([(200, 100, 50, 255)])
    p = write(tmp_path, sc)
    on = [200 * 256, 100 * 256, 50 * 256]
    assert px0(lpsim.trace(p, "--set", "x=0.5")[0]) == on
    assert px0(lpsim.trace(p, "--set", "x=0.4999")[0]) == on          # within 1/256 of 0.5: equal in q8
    assert px0(lpsim.trace(p, "--set", "x=0.49")[0]) != on
    assert px0(lpsim.trace(p, "--set", "x=1e0")[0]) != on             # not a plain decimal: non-numeric


def test_fade_ms_range_and_z_untouched(tmp_path):
    sc = Scene(1, 1)
    with pytest.raises(ValueError, match="fade_ms"):
        sc.layer("a", fade_ms=70000)
    with pytest.raises(ValueError, match="when"):
        sc.layer("b", when="bad bad")
    assert sc.layer("c").z == 0                                        # failed calls did not consume z
    with pytest.raises(ValueError, match="fade_ms"):
        sc.tint((0, 0, 0, 1), fade_ms=-1)
    with pytest.raises(ValueError, match="fade_ms"):
        sc.layer("d").state([(0, 0, 0, 255)], fade_ms=1 << 16)
