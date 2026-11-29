"""Every new-style generator (generators/<WxH>/<name>.py with scene()) builds, runs 60 s in lpsim at every combination of
its string values (and at every threshold of its numeric ones) without warnings, and its cost estimate stays under
its own budget (about twice its estimate when it was approved, so a costly change shows up)."""
import itertools
import json

import pytest

from .lpshelper import ROOT
from .test_tooling import load_tool

scenes = load_tool("scenes")
NEW = [py for py in scenes.generators(scenes.DEFAULT_GEN) if scenes.is_new_style(py)]
COST_LIMIT_US = {"sakura": 17000, "campfire": 9000,     # us/frame; estimates 2026-11-27 (calibrated on the board): 8458, 4495
                 "village": 16500, "field": 15500, "kite": 14500, "train": 15500,   # 8184, 7757, 7279, 7838
                 "forest": 15000, "mountains": 14500, "pond": 14500, "rainbow": 9600,   # 7467, 7220, 7246, 4793
                 "sea-sunset": 8000, "tropical": 7400, "aquarium": 8300, "balloon": 8800,   # 3951, 3666, 4116, 4409
                 "ufo": 9600,   # 4812 (2026-11-28)
                 "news": 19500,   # 9588 (2026-11-29)
                 "pyramid": 11000}   # 5512 (2026-11-29)
HARD_LIMIT_US = 25000      # the whole frame budget on the board: no scene may be estimated near it


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    out = tmp_path_factory.mktemp("scenes")
    return {py.stem: scenes.build_one(py, out) for py in NEW}


def combos(path):
    """[(k, v) ...] runs: every combination of the string values (each also unset), then each numeric threshold n and
    the value just below it, with the strings unset"""
    axes = scenes.sheet_axes(path)["strings"]
    pools = [[None] + vals for vals in axes.values()]
    out = [[(k, v) for k, v in zip(axes, c) if v is not None] for c in itertools.product(*pools)]
    nums = {}
    for key, op, rhs in scenes.scene_literals(path):
        if op in ("<", ">", "<=", ">="):
            n = float(rhs)
            nums.setdefault(key, set()).update({n - 1, n, n + 1})
    for key, vals in nums.items():
        out += [[(key, f"{v:g}")] for v in sorted(vals)]
    return out


def test_new_style_generators_exist():
    assert {"sakura", "campfire"} <= {py.stem for py in NEW}


@pytest.mark.parametrize("py", NEW, ids=lambda p: f"{p.parent.name}/{p.stem}")
def test_builds_clean_and_cheap(py, built):
    r = built[py.stem]
    assert not r.error, r.error
    assert r.path and r.path.stat().st_size > 20
    assert py.stem in COST_LIMIT_US, f"{py.stem}: give it a budget in COST_LIMIT_US (about 2x its estimate {r.cost:.0f} us)"
    assert r.cost < COST_LIMIT_US[py.stem], f"{r.name}: ~{r.cost:.0f} us/frame"
    assert r.cost < HARD_LIMIT_US, f"{r.name}: ~{r.cost:.0f} us/frame, over the hard limit"


@pytest.mark.parametrize("py", NEW, ids=lambda p: f"{p.parent.name}/{p.stem}")
def test_runs_60s_at_every_value_combination(py, built, lpsim):
    r = built[py.stem]
    runs = combos(r.path)
    assert runs
    for sets in runs:
        args = ["--ms", 60000, "--every", 20000, "--step", 40, "--trace"]
        for k, v in sets:
            args += ["--set", f"{k}={v}"]
        res = lpsim(r.path, *args)
        last = json.loads(res.stdout.splitlines()[-1])
        assert last["t"] == 60000
        assert last["warnings"] == 0 and last["ignored"] == 0, (sets, last["warnings"], last["ignored"])


def test_village_laundry_shows_with_wash(built, lpsim, tmp_path):
    """bare flags are not in the value combinations: wash=true must draw the laundry (the line and the cloth by the
    house, rows 7-8, x 1-3), and nothing there without it"""
    from PIL import Image
    if "village" not in built:
        pytest.skip("no village generator")
    frames = {}
    for tag, sets in (("off", []), ("on", ["--set", "wash=true"])):
        out = tmp_path / tag
        out.mkdir()
        lpsim(built["village"].path, "--ms", 3000, "--every", 3000, "--step", 40, "--seed", 1, "--out", out, *sets)
        frames[tag] = Image.open(sorted(out.glob("frame_*.ppm"))[-1]).convert("RGB")
    cells = [(1, 7), (2, 7), (3, 7), (2, 8), (3, 8)]
    changed = [p for p in cells if frames["on"].getpixel(p) != frames["off"].getpixel(p)]
    assert len(changed) == len(cells), changed
    rest = [(x, y) for x in range(13) for y in range(11) if (x, y) not in cells and y >= 9]
    assert all(frames["on"].getpixel(p) == frames["off"].getpixel(p) for p in rest)
