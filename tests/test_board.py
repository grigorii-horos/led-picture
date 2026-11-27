"""tools/board.py and led.py over HTTP, against tests/fakeboard.py."""
import socket
import subprocess
import sys

import pytest

from conftest import ROOT, load_tool
from core.lpshelper import make_lps, solid
from fakeboard import FakeBoard

board_mod = load_tool("board")


@pytest.fixture
def fake():
    f = FakeBoard()
    yield f
    f.close()


def blob_for(led, tmp_path, w=13, h=11):
    return make_lps(w, h, [(0, solid(w, h, (255, 0, 0, 255)))])


def lps_file(tmp_path, name="small", w=13, h=11):
    p = tmp_path / f"{name}.lps"
    p.write_bytes(make_lps(w, h, [(0, solid(w, h, (255, 0, 0, 255)))]))
    return p


def test_upload_list_play_delete(fake, led, tmp_path):
    b = board_mod.Board(fake.host)
    assert b.upload("one", blob_for(led, tmp_path)) == 1000
    assert b.list() == ["one"]
    b.play("one")
    assert b.status()["playing"] == "one"
    b.delete("one")
    assert b.list() == []


def test_play_unknown_raises(fake):
    with pytest.raises(board_mod.BoardError, match="no such animation"):
        board_mod.Board(fake.host).play("nope")


def test_flags(fake):
    b = board_mod.Board(fake.host)
    b.flags(set="season=winter,rain")
    assert fake.flags == {"season": "winter", "rain": "true"}
    b.flags(clear="*")
    assert fake.flags == {}


def test_token_rejected(led, tmp_path):
    f = FakeBoard(token="s3cret")
    try:
        with pytest.raises(board_mod.BoardError, match="token"):
            board_mod.Board(f.host).list()
        assert board_mod.Board(f.host, token="s3cret").list() == []
    finally:
        f.close()


def test_connection_error_names_host():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    with pytest.raises(board_mod.BoardError, match=f"127.0.0.1:{port}"):
        board_mod.Board(f"127.0.0.1:{port}", timeout=2).list()


def test_upload_interrupted_then_retry(fake, led, tmp_path):
    b = board_mod.Board(fake.host, timeout=5)
    fake.drop_upload = True
    with pytest.raises(board_mod.BoardError):
        b.upload("one", blob_for(led, tmp_path))
    assert b.list() == []
    b.upload("one", blob_for(led, tmp_path))
    assert b.list() == ["one"]


def test_led_py_refuses_wrong_size(tmp_path):
    f = FakeBoard(w=16, h=16)
    try:
        p = lps_file(tmp_path)
        r = subprocess.run([sys.executable, str(ROOT / "tools" / "led.py"), str(p), "--host", f.host],
                           capture_output=True, text=True)
        assert r.returncode != 0
        assert "made for 13x11" in (r.stderr + r.stdout)
        assert not [q for q in f.requests if q[1] == "/api/upload"]
    finally:
        f.close()


def test_led_py_uploads_over_http(fake, tmp_path):
    p = lps_file(tmp_path)
    r = subprocess.run([sys.executable, str(ROOT / "tools" / "led.py"), str(p), "--host", fake.host],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert list(fake.lib) == ["small"]


def test_led_py_list_ha_down_fails(tmp_path):
    import os
    env = dict(os.environ, HOME_ASSISTANT_URL="http://127.0.0.1:9", HOME_ASSISTANT_KEY="x")
    r = subprocess.run([sys.executable, str(ROOT / "tools" / "led.py"), "--list", "--ha"],
                       capture_output=True, text=True, env=env)
    assert r.returncode != 0 and "127.0.0.1:9" in (r.stderr + r.stdout)


def test_led_py_refuses_non_lps2_file(fake, tmp_path):
    p = tmp_path / "scene.txt"           # not a .lps file: refused before anything is sent
    p.write_text("@hold 100\n: 0-142:ff0000\n")
    r = subprocess.run([sys.executable, str(ROOT / "tools" / "led.py"), str(p), "--host", fake.host],
                       capture_output=True, text=True)
    assert r.returncode != 0 and ".lps" in (r.stderr + r.stdout)
    assert not fake.lib


def test_led_py_refuses_non_lps2_content(fake, tmp_path):
    p = tmp_path / "junk.lps"            # a .lps name, but not an LPS2 file inside
    p.write_bytes(b"JUNK" + bytes(40))
    r = subprocess.run([sys.executable, str(ROOT / "tools" / "led.py"), str(p), "--host", fake.host],
                       capture_output=True, text=True)
    assert r.returncode != 0 and "not an LPS2 scene" in (r.stderr + r.stdout)
    assert not [q for q in fake.requests if q[1] == "/api/upload"]
