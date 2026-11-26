"""firmware scale.h (built on the host with g++): the brightness scale from the profile."""
import math
import shutil
import subprocess

import pytest

from conftest import ROOT

GXX = shutil.which("g++")
pytestmark = pytest.mark.skipif(GXX is None, reason="g++ not installed")
OURS = (51, 2, 1.238, 4.0, 32)


@pytest.fixture(scope="module")
def dump(tmp_path_factory):
    exe = tmp_path_factory.mktemp("scale") / "scale_dump"
    subprocess.run([GXX, "-std=c++17", "-O1", "-I", str(ROOT / "firmware" / "components" / "lp_common"),
                    str(ROOT / "tests" / "firmware" / "scale_dump.cpp"), "-o", str(exe)], check=True)

    def run(params):
        out = subprocess.run([str(exe), *map(str, params)], check=True, capture_output=True, text=True).stdout
        s = {int(a): float(b) for t, a, b in (l.split() for l in out.splitlines() if l[0] == "S")}
        p = [(float(b), int(lv), float(f)) for t, b, lv, f in (l.split() for l in out.splitlines() if l[0] == "P")]
        top = float(next(l.split()[1] for l in out.splitlines() if l[0] == "T"))
        return s, p, top
    return run


def old_slider_b(pos):     # apa102_like before the profile (owner 2026-11-23)
    return 32 ** ((pos - 51) / 50) if pos <= 51 else 29 ** ((pos - 51) / 204)


def old_split(b):
    b = max(1 / 40, min(31, b))
    if b < 1:
        return 1, b
    if b <= 4:
        lv = math.ceil(b - 1e-4)
        return lv, b / lv
    return min(31, round(b)), 1.0


def test_current_scale_unchanged(dump):
    s, p, top = dump(OURS)
    for pos in range(1, 256):
        assert s[pos] == pytest.approx(old_slider_b(pos), rel=1e-5), pos
    for b, lv, f in p:
        olv, of = old_split(b)
        if abs(b - 4.5) > 1e-3 and abs(b - round(b) - .5) > 1e-3:   # lround vs round at .5
            assert (lv, f) == (olv, pytest.approx(of, rel=1e-5)), b
    assert top == pytest.approx(29)


def test_virtual_off(dump):
    s, p, top = dump((0, 2, 1.238, 4.0, 32))
    assert s[1] == pytest.approx(1.0)        # the slider starts at level 1, full colour
    assert s[255] == pytest.approx(29)


def test_modifier_only_levels(dump):
    assert dump((51, 0, 1.238, 4.0, 32))[0][255] == pytest.approx(31)
    assert dump((51, 2, 1.238, 4.0, 32))[0][255] == pytest.approx(29)


def test_no_global_monotonic_nonzero(dump):
    s, p, top = dump((0, 0, 1.238, 4.0, 0))
    vals = [s[pos] for pos in range(1, 256)]
    assert all(b > a for a, b in zip(vals, vals[1:]))
    for b, lv, f in p:
        if b > 0:
            assert lv * f > 0                 # never dark while on
    lv, f = next((lv, f) for b, lv, f in p if b >= s[1])
    assert lv * f == pytest.approx(s[1], rel=.05)




def effective(lv, f, b):
    """what reaches the LED, as a share of full colour at level 31, through player.h and the driver:
    base = 1 below B=1 (else lv*f, colours then unscaled), lhw = ceil(base), colours x base/lhw,
    then the hardware level lhw (5-bit field, or the one-wire driver's lhw/31)"""
    if b < 1:
        base, sfac = 1.0, f
    else:
        base, sfac = lv * f, 1.0
    lhw = math.ceil(base - 1e-4)
    return sfac * (base / lhw) * (lhw / 31)


@pytest.mark.parametrize("glob", [32, 0])
def test_whole_chain_follows_b(dump, glob):
    s, p, top = dump((51, 2, 1.238, 4.0, glob))
    for b, lv, f in p:
        if 1 / 40 <= b <= 4:
            assert effective(lv, f, b) == pytest.approx(b / 31, rel=1e-4), (glob, b)
