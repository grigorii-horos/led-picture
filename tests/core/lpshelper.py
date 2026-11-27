"""Minimal LPS2 writer (static layers only) for the core tests.

The real writer is tools/lib/scene.py; this helper stays only for malformed files (bad magic, sizes). Layout: docs/format.md.
"""
import json
import struct
import subprocess
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LPSIM_DIR = ROOT / "tools" / "lpsim"
NO_COND = 0xFFFF
TAG_LAYR, TAG_MAPS = 3, 4


def _section(tag, payload):
    return bytes([tag]) + len(payload).to_bytes(3, "little") + payload


def _record(kind, payload):
    return bytes([kind]) + struct.pack("<H", len(payload)) + payload


def make_lps(w, h, layers, seed=0, margin=2, magic=b"LPS2"):
    """layers: list of (z, canvas) with canvas = (w+2m)*(h+2m) list of (r,g,b,a) (one always-on state each)."""
    cw, ch = w + 2 * margin, h + 2 * margin
    layr, maps = b"", b""
    for i, (z, canvas) in enumerate(layers):
        assert len(canvas) == cw * ch
        layr += _record(1, struct.pack("<hH", z, NO_COND))
        rgba = b"".join(bytes(p) for p in canvas)
        maps += _record(1, struct.pack("<BHH", i, NO_COND, 0) + rgba)
    body = _section(TAG_LAYR, layr) + _section(TAG_MAPS, maps)
    head = magic + struct.pack("<HBBIIB3x", 2, w, h, seed, len(body), margin)
    return head + zlib.compress(body)


def solid(w, h, rgba, margin=2):
    return [rgba] * ((w + 2 * margin) * (h + 2 * margin))
