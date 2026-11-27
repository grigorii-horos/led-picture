"""The imported animations must not change by accident: generators reproduce the committed
.led files byte for byte, and every .led compiles to the recorded blob."""
import hashlib
import os
import subprocess
import sys

import pytest

from conftest import ROOT

def _old_style(py):
    """a generator that writes a .led (new-style ones expose `def scene():` and build an .lps: tests/core/test_scenes.py)"""
    return "\ndef scene():" not in py.read_text()


GEN = sorted(p for p in (ROOT / "generators" / "13x11").glob("*.py") if _old_style(p))
ANIM = ROOT / "animations" / "13x11"
GOLD = ROOT / "tests" / "golden" / "13x11"


@pytest.mark.parametrize("gen", GEN, ids=lambda p: p.stem)
def test_generators_match_golden(gen, tmp_path):
    env = dict(os.environ, LED_OUT_DIR=str(tmp_path))
    r = subprocess.run([sys.executable, str(gen)], env=env, capture_output=True, text=True, cwd=tmp_path)
    assert r.returncode == 0, r.stderr[-2000:]
    out = tmp_path / f"{gen.stem}.led"
    assert out.read_bytes() == (ANIM / f"{gen.stem}.led").read_bytes()


@pytest.mark.parametrize("anim", sorted(ANIM.glob("*.led")), ids=lambda p: p.stem)
def test_blobs_match_golden(anim, led):
    frames, recs, meta = led.parse_led(anim)
    blob = led.compile_blob(frames, recs, meta)
    want = (GOLD / f"{anim.stem}.sha256").read_text().strip()
    assert hashlib.sha256(blob).hexdigest() == want
