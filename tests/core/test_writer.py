import struct
import zlib

import pytest

from scene import Scene, chars, srgb, led, mix
from .lpshelper import make_lps, solid


def over(s, d, a):
    return (s * 256 * a + d * 256 * (255 - a) + 127) // 255


def render(lpsim, tmp_path, data):
    p = tmp_path / "s.lps"
    p.write_bytes(data)
    return lpsim.trace(p)[0]["px"]


def test_two_layer_round_trip(tmp_path, lpsim):
    w, h = 3, 2
    sc = Scene(w, h, seed=7)
    sc.layer("base").state([(100, 40, 0, 255)] * (w * h))
    top = [(200, 200, 200, 128) if x == 1 else (0, 0, 0, 0) for y in range(h) for x in range(w)]
    sc.layer("top").state(top)
    px = render(lpsim, tmp_path, sc.write(tmp_path / "a.lps"))
    exp = []
    for y in range(h):
        for x in range(w):
            if x == 1:
                exp += [over(200, 100, 128), over(200, 40, 128), over(200, 0, 128)]
            else:
                exp += [100 * 256, 40 * 256, 0]
    assert px == exp


def test_canvas_pixels_with_margin(tmp_path, lpsim):
    w, h, m = 2, 2, 2
    cw = w + 2 * m
    canvas = [(255, 255, 255, 255)] * (cw * (h + 2 * m))
    for y in range(m, m + h):
        for x in range(m, m + w):
            canvas[y * cw + x] = (10, 20, 30, 255)
    sc = Scene(w, h, margin=m)
    sc.layer("l").state(canvas)
    assert render(lpsim, tmp_path, sc.write(tmp_path / "a.lps")) == [10 * 256, 20 * 256, 30 * 256] * 4


def test_visible_only_margin_transparent(tmp_path):
    sc = Scene(2, 1)
    sc.layer("l").state([(1, 2, 3, 255)] * 2)
    data = sc.write(tmp_path / "a.lps")
    body = zlib.decompress(data[20:])
    assert body.count(bytes([1, 2, 3, 255])) == 2     # margin pixels are all zero
    assert len(body) == struct.unpack("<I", data[12:16])[0]


def test_wrong_pixel_count(tmp_path):
    sc = Scene(2, 2)
    with pytest.raises(ValueError, match="pixels"):
        sc.layer("l").state([(0, 0, 0, 255)] * 3)


def test_bad_when_and_limits(tmp_path):
    sc = Scene(1, 1)
    with pytest.raises(ValueError, match="when"):
        sc.layer("l", when="season =winter")
    L = sc.layer("l2")
    for i in range(8):
        L.state([(0, 0, 0, 255)], when=f"k=v{i}")
    with pytest.raises(ValueError, match="map states"):
        L.state([(0, 0, 0, 255)])


def test_chars_legend():
    px = chars(["a.", ".b"], {"a": (1, 2, 3, 255), "b": (4, 5, 6, 255), ".": (0, 0, 0, 0)})
    assert px == [(1, 2, 3, 255), (0, 0, 0, 0), (0, 0, 0, 0), (4, 5, 6, 255)]


def test_chars_unknown_char():
    with pytest.raises(ValueError, match=r"row 1.*col 0|col 0.*row 1") as e:
        chars(["a.", "x."], {"a": (1, 2, 3, 255), ".": (0, 0, 0, 0)})
    assert "'x'" in str(e.value)


def test_chars_ragged():
    with pytest.raises(ValueError, match="row 1"):
        chars(["ab", "a"], {"a": (0, 0, 0, 255), "b": (0, 0, 0, 255)})


def test_z_order(tmp_path, lpsim):
    sc = Scene(1, 1)
    sc.layer("a", z=9).state([(255, 0, 0, 255)])
    sc.layer("b", z=1).state([(0, 255, 0, 255)])
    assert render(lpsim, tmp_path, sc.write(tmp_path / "b.lps")) == [255 * 256, 0, 0]


def test_record_too_long():
    # a canvas whose map record would not fit is refused up front (the canvas cap), any other record at write
    with pytest.raises(ValueError, match="16382"):
        Scene(130, 130)
    with pytest.raises(ValueError, match="65535"):
        Scene._record(1, bytes(65536))


def test_reexports():
    assert srgb(255, 255, 255) == (255.0, 255.0, 255.0)
    assert callable(led) and callable(mix)


# --- core review fixes

def test_raw_size_cap(tmp_path, lpsim):
    d = bytearray(make_lps(1, 1, [(0, solid(1, 1, (1, 2, 3, 255)))]))
    d[12:16] = struct.pack("<I", 2 * 1024 * 1024)
    f = tmp_path / "s.lps"
    f.write_bytes(bytes(d))
    r = lpsim(f, check=False)
    assert r.returncode == 2 and "1 MiB" in r.stderr


def test_trailing_partial_section_header(tmp_path, lpsim):
    body = b"\x09\x00"                       # unknown tag cut off mid-header
    head = b"LPS2" + struct.pack("<HBBIIB3x", 2, 1, 1, 0, len(body), 2)
    f = tmp_path / "s.lps"
    f.write_bytes(head + zlib.compress(body))
    r = lpsim(f, check=False)
    assert r.returncode == 2 and "section header" in r.stderr


def test_range_checks():
    with pytest.raises(ValueError, match="seed"):
        Scene(1, 1, seed=1 << 32)
    with pytest.raises(ValueError, match="margin"):
        Scene(1, 1, margin=9)
    sc = Scene(1, 1)
    for i in range(64):
        sc.layer(str(i))
    with pytest.raises(ValueError, match="64 layers"):
        sc.layer("x")
