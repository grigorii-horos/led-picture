"""tools/lib/outdoors.py and the scenes built with it: the values mean the same thing in every scene."""
import sys

import numpy as np
import pytest
from PIL import Image

from .lpshelper import ROOT
from .test_scenes import NEW, built   # noqa: F401 (a fixture)

sys.path.insert(0, str(ROOT / "tools" / "lib"))
import outdoors as od                  # noqa: E402
from scene import Scene                # noqa: E402

OUTDOOR = [py for py in NEW if "od.precip(" in py.read_text() or "od.weather_front(" in py.read_text()]


def frame(lpsim, path, out, ms=20000, **values):
    """the picture (11 x 13 x 3, linear) after ms"""
    out.mkdir(parents=True, exist_ok=True)
    args = ["--ms", ms, "--every", ms, "--step", 40, "--out", out]
    for k, v in values.items():
        args += ["--set", f"{k}={v}"]
    lpsim(path, *args)
    return np.asarray(Image.open(sorted(out.glob("frame_*.ppm"))[-1]).convert("RGB"), dtype=float)


def test_a_thaw_rains_like_summer(tmp_path, lpsim):
    sc = Scene(13, 11, seed=1)
    sc.layer("bg", z=0).state([(40, 40, 40, 255)] * 143)
    od.precip(sc, sc.layer("far", z=1), sc.layer("near", z=2))
    p = tmp_path / "rain.lps"
    sc.write(p)
    rain = frame(lpsim, p, tmp_path / "a", season="summer", weather=2)
    snow = frame(lpsim, p, tmp_path / "b", season="winter", weather=2)
    thaw = frame(lpsim, p, tmp_path / "c", season="winter", weather=2, thaw="true")
    assert (rain == thaw).all() and (rain != snow).any()


@pytest.mark.parametrize("py", OUTDOOR, ids=lambda p: p.stem)
def test_where_it_snows_snow_lies(py, built, tmp_path, lpsim):   # noqa: F811
    """owner 2026-12-22: it snowed over green grass. The bottom row is pale in winter, dry or not, and not in summer."""
    def pale(px):
        return np.mean(px[-1].min(axis=1) / px[-1].max(axis=1) > .4)
    for k, extra in enumerate(({"weather": 0}, {"weather": 2}, {"weather": 2, "thaw": "true"})):
        assert pale(frame(lpsim, built[py.stem].path, tmp_path / f"w{k}", season="winter", time="day", **extra)) > .7
    assert pale(frame(lpsim, built[py.stem].path, tmp_path / "s", season="summer", time="day", weather=0)) < .3


@pytest.mark.parametrize("py", OUTDOOR, ids=lambda p: p.stem)
def test_the_night_sky_is_dark(py, built, tmp_path, lpsim):   # noqa: F811
    """owner 2026-12-22, the review of all scenes: the sun shone at night in forest, the sky stayed blue in pond and sakura"""
    top = {t: frame(lpsim, built[py.stem].path, tmp_path / t, time=t, season="summer", weather=0, moon="new")[0].max(axis=1).mean()
           for t in ("day", "night")}
    assert top["night"] < .5 * top["day"]
