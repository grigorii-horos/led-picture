import subprocess

from scene import Scene
from .lpshelper import make_lps, solid


def _write(tmp_path, data, name="s.lps"):
    p = tmp_path / name
    p.write_bytes(data)
    return p


def _scene(tmp_path, w, h, layers, seed=0, margin=2):
    """layers: list of (z, pixels) -> written file path (pixels: visible or canvas, see scene.py)"""
    sc = Scene(w, h, seed=seed, margin=margin)
    for z, px in layers:
        sc.layer("l", z=z).state(px)
    p = tmp_path / "s.lps"
    sc.write(p)
    return p


def test_rng_stream_independent(lpsim):
    def draw(*a):
        out = subprocess.run([str(lpsim.exe), "--rng", *map(str, a)], capture_output=True, text=True, check=True)
        return out.stdout.split()

    a, a2, b, c = draw(1, 0, 0, 8), draw(1, 0, 0, 8), draw(1, 1, 0, 8), draw(1, 0, 1, 8)
    assert a == a2
    assert a != b and a != c and b != c
    assert len(set(a)) == 8


def test_margin_cropped(tmp_path, lpsim):
    w, h, m = 3, 2, 2
    cw = w + 2 * m
    canvas = [(0, 0, 0, 0)] * (cw * (h + 2 * m))
    for y in range(h + 2 * m):
        for x in range(cw):
            inside = m <= x < m + w and m <= y < m + h
            canvas[y * cw + x] = (200, 100, 50, 255) if inside else (255, 255, 255, 255)
    f = _scene(tmp_path, w, h, [(0, canvas)], margin=m)
    px = lpsim.trace(f)[0]["px"]
    assert len(px) == w * h * 3
    assert all(px[i * 3:i * 3 + 3] == [200 * 256, 100 * 256, 50 * 256] for i in range(w * h))


def test_static_layers_composite(tmp_path, lpsim):
    w, h = 2, 2
    f = _scene(tmp_path, w, h, [(0, [(100, 40, 0, 255)] * 4), (1, [(200, 200, 200, 128)] * 4)])
    px = lpsim.trace(f)[0]["px"]
    exp = [(s * 256 * 128 + d * 256 * 127 + 127) // 255 for s, d in ((200, 100), (200, 40), (200, 0))]
    assert px[:3] == exp
    assert abs(exp[0] - 150 * 256) < 256 and abs(exp[2] - 100 * 256) < 256


def test_layer_order_by_z(tmp_path, lpsim):
    w, h = 1, 1
    a, b = [(255, 0, 0, 255)], [(0, 255, 0, 255)]
    f = _scene(tmp_path, w, h, [(5, a), (1, b)])  # red has higher z: on top
    assert lpsim.trace(f)[0]["px"] == [255 * 256, 0, 0]


def test_static_cache_equivalent(tmp_path, lpsim):
    w, h = 3, 3
    f = _scene(tmp_path, w, h, [(0, [(90, 10, 200, 255)] * 9), (1, [(10, 200, 30, 77)] * 9)])
    on = lpsim.trace(f, "--ms", 400)
    off = lpsim.trace(f, "--ms", 400, "--no-cache")
    assert [t["px"] for t in on] == [t["px"] for t in off]
    assert {t["rebuilds"] for t in on} == {1}          # composed once
    assert off[-1]["rebuilds"] == len(off)              # no cache: every frame
    # a key the scene does not name is ignored: no rebuild, same frames
    ch = lpsim.trace(f, "--ms", 400, "--set-at", "200:season=winter")
    assert {t["rebuilds"] for t in ch} == {1} and ch[-1]["ignored"] == 1
    assert [t["px"] for t in ch] == [t["px"] for t in on]


def test_same_seed_same_frames(tmp_path, lpsim):
    w, h = 2, 2
    f = _scene(tmp_path, w, h, [(0, [(9, 8, 7, 200)] * 4)], seed=5)
    assert lpsim.trace(f, "--seed", 42, "--ms", 200) == lpsim.trace(f, "--seed", 42, "--ms", 200)


def test_bad_magic_error(tmp_path, lpsim):
    w, h = 1, 1
    f = _write(tmp_path, make_lps(w, h, [(0, solid(w, h, (1, 2, 3, 255)))], magic=b"NOPE"))
    r = lpsim(f, check=False)
    assert r.returncode == 2
    assert "magic" in r.stderr and "NOPE" in r.stderr


def test_ppm_out(tmp_path, lpsim):
    w, h = 2, 1
    f = _scene(tmp_path, w, h, [(0, [(255, 0, 0, 255)] * 2)])
    out = tmp_path / "o"
    out.mkdir()
    lpsim(f, "--out", out, "--ms", 80, "--every", 40)
    assert sorted(p.name for p in out.iterdir()) == ["frame_00000.ppm", "frame_00001.ppm", "frame_00002.ppm"]
    assert (out / "frame_00000.ppm").read_bytes() == b"P6\n2 1\n255\n" + bytes([255, 0, 0] * 2)
