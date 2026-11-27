"""emulator/lp.js (the core built to wasm by emulator/build.sh, committed) gives the same frames as lpsim, and it
was built from the core sources as they are now (emulator/lp.js.sha, written by build.sh, holds their hash)."""
import hashlib
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from .lpshelper import ROOT
from .parity_scenes import SCENES

LPJS = ROOT / "emulator" / "lp.js"
RUNNER = Path(__file__).with_name("wasm_runner.mjs")
NODE = shutil.which("node")
FRAMES, EVERY = 300, 40

needs_node = pytest.mark.skipif(NODE is None, reason="node is not installed: the wasm parity test needs it")


def run_wasm(path, *args):
    r = subprocess.run([NODE, str(RUNNER), str(LPJS), str(path), *map(str, args)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return [json.loads(l) for l in r.stdout.splitlines()]


@needs_node
@pytest.mark.parametrize("name", sorted(SCENES))
def test_wasm_matches_lpsim(name, tmp_path, lpsim):
    assert LPJS.exists(), "emulator/lp.js missing: run emulator/build.sh"
    build, extra = SCENES[name]
    p = tmp_path / f"{name}.lps"
    build().write(p)
    args = ["--ms", (FRAMES - 1) * EVERY, "--every", EVERY, *extra]
    host = lpsim.trace(p, *args)
    wasm = run_wasm(p, *args)
    assert len(host) == len(wasm) == FRAMES
    for a, b in zip(host, wasm):
        assert a["t"] == b["t"]
        assert a["level"] == b["level"], f"level differs at t={a['t']}"
        assert a["px"] == b["px"], f"frame differs at t={a['t']}"
    # the scene is alive: pixels or scene brightness change over time (a static one does not)
    assert name == "static" or len({(tuple(f["px"]), f["level"]) for f in host}) > 1


@needs_node
def test_wasm_reseed_matches_lpsim(tmp_path, lpsim):
    build, extra = SCENES["particles"]
    p = tmp_path / "p.lps"
    build().write(p)
    args = ["--ms", 4000, "--every", EVERY, "--seed", 99]
    assert [f["px"] for f in lpsim.trace(p, *args)] == [f["px"] for f in run_wasm(p, *args)]


def core_sources_hash():
    """the hash build.sh records: sha256 over the `sha256sum` lines of the core sources, lp_wasm.cpp and build.sh,
    sorted by path"""
    files = sorted([*(ROOT / "firmware" / "components" / "lp_core").glob("*.cpp"),
                    *(ROOT / "firmware" / "components" / "lp_core").glob("*.h"),
                    ROOT / "emulator" / "lp_wasm.cpp", ROOT / "emulator" / "build.sh"],
                   key=lambda f: str(f.relative_to(ROOT)))
    lines = "".join(f"{hashlib.sha256(f.read_bytes()).hexdigest()}  {f.relative_to(ROOT)}\n" for f in files)
    return hashlib.sha256(lines.encode()).hexdigest()


def test_lpjs_is_current():
    sha = ROOT / "emulator" / "lp.js.sha"
    assert sha.exists(), "emulator/lp.js.sha missing: run emulator/build.sh"
    assert sha.read_text().split()[0] == core_sources_hash(), \
        "emulator/lp.js is stale: the core changed since it was built, rerun emulator/build.sh and commit lp.js"
