"""LD16: a .led says its grid size (@size WxH), the blob header carries it."""
import struct

import pytest


def write(tmp_path, text, name="t.led"):
    p = tmp_path / name
    p.write_text(text)
    return p


def frame(n, colour="ff0000"):
    return f": 0-{n - 1}:{colour}\n"


def test_size_directive_roundtrip(tmp_path, led):
    p = write(tmp_path, "@size 16x16\n@hold 100\n" + frame(256))
    frames, recs, meta = led.parse_led(p)
    assert (meta["w"], meta["h"]) == (16, 16)
    assert led.blob_size(led.compile_blob(frames, recs, meta)) == (16, 16)


def test_missing_size_defaults_13x11(tmp_path, led):
    frames, recs, meta = led.parse_led(write(tmp_path, "@hold 100\n" + frame(143)))
    assert (meta["w"], meta["h"]) == (13, 11)
    assert led.blob_size(led.compile_blob(frames, recs, meta)) == (13, 11)


def test_frame_pixel_count_mismatch_fails(tmp_path, led):
    p = write(tmp_path, "@size 16x16\n@hold 100\n: 0-142:ff0000\n: 300:ff0000\n")
    with pytest.raises(ValueError, match="4"):     # line 4 names the bad pixel number
        led.parse_led(p)


def test_size_after_frames_fails(tmp_path, led):
    with pytest.raises(ValueError, match="@size"):
        led.parse_led(write(tmp_path, "@hold 100\n" + frame(143) + "@size 16x16\n"))


def test_magic_is_ld16(tmp_path, led):
    frames, recs, meta = led.parse_led(write(tmp_path, "@hold 100\n" + frame(143)))
    blob = led.compile_blob(frames, recs, meta)
    assert struct.unpack_from("<I", blob)[0] == 0x3631444C


def test_size_resets_between_files(tmp_path, led):
    led.parse_led(write(tmp_path, "@size 16x16\n@hold 100\n" + frame(256), "a.led"))
    frames, recs, meta = led.parse_led(write(tmp_path, "@hold 100\n" + frame(143), "b.led"))
    assert (meta["w"], meta["h"]) == (13, 11)


def test_ledlib_size(tmp_path):
    import ledlib
    assert ledlib.size() == (13, 11)
