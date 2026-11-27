"""Writer for LPS2 scene files (layout: docs/format.md).

    sc = Scene(13, 11, seed=1)
    sc.layer("sky").state([(10, 20, 80, 255)] * (13 * 11))
    sc.write("out.lps")
"""
import struct
import zlib
from pathlib import Path

from ledlib import srgb, led, mix  # re-exported colour helpers

__all__ = ["Scene", "Layer", "chars", "srgb", "led", "mix"]

NO_COND = 0xFFFF
TAG_LAYR, TAG_MAPS = 3, 4
MAX_RAW = 1 << 20
MAX_RECORD = 0xFFFF


def _rgba(p):
    if len(p) == 3:
        p = (*p, 255)
    return bytes(max(0, min(255, int(round(v)))) for v in p)


def chars(rows, legend):
    """Pixels from text rows: legend maps one character to (r, g, b, a) (or (r, g, b), opaque).
    Raises ValueError naming row and col of an unknown character or a ragged row."""
    out = []
    for y, row in enumerate(rows):
        if len(row) != len(rows[0]):
            raise ValueError(f"row {y} has {len(row)} chars, row 0 has {len(rows[0])}")
        for x, c in enumerate(row):
            if c not in legend:
                raise ValueError(f"unknown legend char {c!r} at row {y}, col {x}")
            out.append(legend[c])
    return out


class Layer:
    def __init__(self, scene, name, z):
        self.scene, self.name, self.z = scene, name, z
        self.states = []  # (cond, fade_ms, rgba bytes of the whole canvas)

    def state(self, pixels, when=None, fade_ms=1000):
        """Add a map state. `pixels` is a list of (r,g,b,a) (linear LED values, straight alpha),
        row-major, either the whole canvas (W+2m)*(H+2m) or only the visible W*H (then the
        margin is transparent). `when` (conditions) is not supported yet."""
        if when is not None:
            raise NotImplementedError("conditions arrive later (Task 3)")
        s = self.scene
        pixels = list(pixels)
        if len(pixels) == s.cw * s.ch:
            canvas = pixels
        elif len(pixels) == s.w * s.h:
            canvas = [(0, 0, 0, 0)] * (s.cw * s.ch)
            for y in range(s.h):
                for x in range(s.w):
                    canvas[(y + s.margin) * s.cw + x + s.margin] = pixels[y * s.w + x]
        else:
            raise ValueError(f"layer {self.name!r}: {len(pixels)} pixels, expected {s.w * s.h} "
                             f"(visible) or {s.cw * s.ch} (canvas with margin)")
        self.states.append((NO_COND, int(fade_ms), b"".join(_rgba(p) for p in canvas)))
        return self


class Scene:
    def __init__(self, w, h, seed=0, margin=2):
        if not (1 <= w <= 255 and 1 <= h <= 255):
            raise ValueError("w and h must be 1..255")
        if not 0 <= seed <= 0xFFFFFFFF:
            raise ValueError(f"seed {seed} does not fit u32 (0..4294967295)")
        if not 0 <= margin <= 255:
            raise ValueError(f"margin {margin} out of range 0..255")
        self.w, self.h, self.seed, self.margin = w, h, seed, margin
        self.cw, self.ch = w + 2 * margin, h + 2 * margin
        self.layers = []
        self._next_z = 0

    def layer(self, name, z=None, when=None):
        """New layer. Layers are ordered by z only; z=None: above the layers added so far (0, 1, 2...)."""
        if when is not None:
            raise NotImplementedError("conditions arrive later (Task 3)")
        if len(self.layers) >= 256:
            raise ValueError("more than 256 layers (the layer index is u8)")
        if z is None:
            z = self._next_z
            self._next_z += 1
        layer = Layer(self, name, z)
        self.layers.append(layer)
        return layer

    def write(self, path):
        """Write the file, return its bytes."""
        layr = maps = b""
        for i, layer in enumerate(self.layers):
            layr += self._record(1, struct.pack("<hH", layer.z, NO_COND))
            for cond, fade, rgba in layer.states:
                maps += self._record(1, struct.pack("<BHH", i, cond, fade) + rgba)
        body = self._section(TAG_LAYR, layr) + self._section(TAG_MAPS, maps)
        if len(body) > MAX_RAW:
            raise ValueError(f"scene body {len(body)} bytes exceeds the 1 MiB limit")
        head = b"LPS2" + struct.pack("<HBBIIB3x", 2, self.w, self.h, self.seed, len(body), self.margin)
        data = head + zlib.compress(body, 9)
        Path(path).write_bytes(data)
        return data

    @staticmethod
    def _section(tag, payload):
        return bytes([tag]) + len(payload).to_bytes(3, "little") + payload

    @staticmethod
    def _record(kind, payload):
        if len(payload) > MAX_RECORD:
            raise ValueError(f"record of {len(payload)} bytes exceeds 65535 (u16 length): canvas too big")
        return bytes([kind]) + struct.pack("<H", len(payload)) + payload
