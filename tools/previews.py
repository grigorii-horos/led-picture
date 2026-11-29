#!/usr/bin/env python3
"""Animated previews of the scenes for the docs (docs/media/<name>.webp, the gallery docs/scenes.md).

  previews.py [NAME ...] [--all] [--out docs/media]

Each scene runs in the host simulator tools/lpsim with the values from PLAN below; the most lively stretch of the run
(the largest change between frames) becomes the clip, drawn the way the emulator's "realistic" view draws the
picture (every LED a soft spot with a halo behind the canvas, a little light bounced inside the frame, gamma 2.2).
Long stories run faster than life (`speed`). Without names: the scenes that have no preview yet; --all redoes every
one. Needs numpy and Pillow; build the scenes first (tools/scenes.py build)."""
import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
SCENES = ROOT / ".build" / "scenes" / "13x11"
OUT = ROOT / "docs" / "media"

# name: values, clip length s, simulated ms per frame shown at 10 fps (100 = real time), how long to search (s of
# the simulation), seed, and optionally focus = (variable index, lead s): the clip starts `lead` simulated seconds
# before that variable first rises (rainbow: the bow; otherwise the liveliest stretch). The six older previews (sakura, village, campfire, sea-sunset, aquarium, field) were recorded
# in the emulator; --all redoes them with these values.
PLAN = {
    "sakura": (["season=spring"], 12, 100, 120, 1),
    "village": (["season=winter", "time=evening"], 12, 100, 120, 1),
    "campfire": ([], 12, 100, 120, 1),
    "sea-sunset": ([], 12, 100, 120, 1),
    "aquarium": ([], 12, 100, 120, 1),
    "field": (["season=summer", "weather=1"], 12, 100, 120, 1),
    "tropical": (["time=evening"], 12, 100, 180, 1),
    "pond": (["season=summer"], 12, 100, 180, 1),
    "forest": (["weather=1"], 12, 100, 180, 1),
    "mountains": (["season=autumn"], 12, 100, 180, 1),
    "kite": (["weather=1"], 12, 100, 120, 1),
    "train": (["time=evening"], 12, 100, 300, 1),
    "balloon": ([], 12, 100, 180, 1),
    "rainbow": ([], 14, 200, 600, 1, (1, 12)),
    "ufo": (["time=night"], 16, 400, 300, 1),
    "news": ([], 18, 200, 240, 1),
    "pyramid": (["time=day"], 14, 20000, 6000, 2),
}

RS, RAD, HALO, AMB, GAMMA = 24, 2, .25 * .8, .015, 1 / 2.2


def kernel():
    """the emulator's realistic view: per sub-pixel of a cell, the weights of the 5 x 5 LEDs around it"""
    s = (np.arange(RS) + .5) / RS - .5
    o = np.arange(-RAD, RAD + 1)
    dx = s[None, :, None, None] - o[None, None, None, :]           # [sy, sx, oy, ox]
    dy = s[:, None, None, None] - o[None, None, :, None]
    d2 = dx ** 2 + dy ** 2
    k = np.exp(-d2 / (2 * .38 ** 2)) + HALO * np.exp(-d2 / (2 * .55 ** 2))
    return k / k.sum(axis=(2, 3)).max()


K = kernel()


def realistic(px):
    """px: H x W x 3 LED values 0..255 (linear) -> an RGB image (H*RS x W*RS)"""
    h, w, _ = px.shape
    pad = np.zeros((h + 2 * RAD, w + 2 * RAD, 3))
    pad[RAD:RAD + h, RAD:RAD + w] = px
    out = np.zeros((h, RS, w, RS, 3))
    for oy in range(2 * RAD + 1):
        for ox in range(2 * RAD + 1):
            src = pad[oy:oy + h, ox:ox + w]                         # the LED at offset (ox - RAD, oy - RAD)
            out += src[:, None, :, None, :] * K[None, :, None, :, oy, ox, None]
    out = out * (1 - AMB) + px.mean(axis=(0, 1)) * AMB
    out = 255 * (np.clip(out, 0, 255) / 255) ** GAMMA
    return Image.fromarray(np.round(out).astype(np.uint8).reshape(h * RS, w * RS, 3))


def run(name, sets, every, total_s, seed, tmp):
    """the frames (H x W x 3) and the variables at each frame"""
    cmd = [str(ROOT / "tools" / "lpsim" / "lpsim"), str(SCENES / f"{name}.lps"), "--seed", str(seed),
           "--ms", str(total_s * 1000), "--every", str(every), "--step", str(min(every, 100)), "--out", str(tmp), "--trace"]
    for s in sets:
        cmd += ["--set-at", s] if ":" in s else ["--set", s]
    r = subprocess.run(cmd, check=True, capture_output=True, text=True)
    vars_ = [json.loads(ln)["vars"] for ln in r.stdout.splitlines() if ln.startswith("{")]
    return [np.asarray(Image.open(f), dtype=float) for f in sorted(Path(tmp).glob("frame_*.ppm"))], vars_


def lively(frames, n, skip):
    """the start of the n-frame stretch with the most change between frames (after `skip` frames)"""
    diff = np.array([0] + [np.abs(a - b).sum() for a, b in zip(frames[1:], frames)])
    best, at = -1, skip
    for i in range(skip, max(skip + 1, len(frames) - n)):
        v = diff[i + 1:i + n].sum()
        if v > best:
            best, at = v, i
    return at


def preview(name, out_dir):
    sets, secs, every, search, seed, *focus = PLAN[name]
    with tempfile.TemporaryDirectory() as tmp:
        frames, vars_ = run(name, sets, every, search, seed, tmp)
    n = secs * 10
    if focus:
        var, lead = focus[0]
        up = next((i for i, v in enumerate(vars_) if i > 0 and v[var] > 0 and vars_[i - 1][var] <= 0), None)
        if up is None:
            sys.exit(f"previews.py: {name}: variable {var} never rises in {search} s (try a longer search or another seed)")
        at = max(0, min(len(frames) - n, up - lead * 1000 // every))
    else:
        at = lively(frames, n, skip=min(20, max(0, len(frames) - n)))
    clip = [realistic(f) for f in frames[at:at + n]]
    path = out_dir / f"{name}.webp"
    clip[0].save(path, save_all=True, append_images=clip[1:], duration=100, loop=0, quality=80, method=6)
    return path


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("names", nargs="*")
    ap.add_argument("--all", action="store_true", help="redo every preview")
    ap.add_argument("--out", default=str(OUT))
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    names = a.names or [n for n in PLAN if a.all or not (out / f"{n}.webp").exists()]
    for n in names:
        if n not in PLAN:
            sys.exit(f"previews.py: no plan for {n!r} (known: {', '.join(PLAN)})")
        p = preview(n, out)
        print(f"{p.relative_to(ROOT) if p.is_relative_to(ROOT) else p}: {p.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
