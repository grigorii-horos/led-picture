"""Task 8: frame clips, crosstalk, scene brightness from an event, cache invalidation (docs/format.md)."""
import random
import subprocess

import pytest

from scene import Scene, ByVar, Range, Plane

W, H = 13, 11
REF = None


@pytest.fixture(scope="session")
def ref(tmp_path_factory):
    d = tmp_path_factory.mktemp("ref")
    from .lpshelper import ROOT
    exe = d / "ref"
    src = ROOT / "tests" / "core" / "ref_crosstalk.cpp"
    subprocess.run(["g++", "-O2", f"-DREF_W={W}", f"-DREF_H={H}", "-o", str(exe), str(src)], check=True)

    def run(px, near, refl):
        r = subprocess.run([str(exe), str(near), str(refl)], input="\n".join(map(str, px)), capture_output=True,
                           text=True, check=True)
        return [int(x) for x in r.stdout.split()]
    return run


def o8(v):
    return min(255, max(0, (v + 128) >> 8))


# --- crosstalk ---------------------------------------------------------------------------------------

def picture_scene(pix):
    sc = Scene(W, H, seed=1)
    sc.layer("l").state(pix)
    return sc


def patterns():
    rnd = random.Random(7)
    full = [tuple(rnd.randrange(256) for _ in range(3)) + (255,) for _ in range(W * H)]
    dot = [(0, 0, 0, 255)] * (W * H)
    dot[5 * W + 6] = (255, 255, 255, 255)
    edge = [(255, 40, 0, 255) if x == 0 or y == H - 1 else (0, 0, 0, 255) for y in range(H) for x in range(W)]
    grad = [(x * 19, y * 23, 128, 255) for y in range(H) for x in range(W)]
    flat = [(200, 200, 200, 255)] * (W * H)
    return {"random": full, "dot": dot, "edge": edge, "grad": grad, "flat": flat}


@pytest.mark.parametrize("name", ["random", "dot", "edge", "grad", "flat"])
@pytest.mark.parametrize("near,refl", [(0.05, 0.03), (0.1, 0.0), (0.0, 0.1), (0.15, 0.05)])
def test_crosstalk_matches_the_old_player_within_one_level(tmp_path, lpsim, ref, name, near, refl):
    pix = patterns()[name]
    p = tmp_path / "x.lps"
    picture_scene(pix).write(p)
    plain = lpsim.trace(p, "--ms", 0)[0]["px"]
    got = lpsim.trace(p, "--ms", 0, "--crosstalk", f"on,{near},{refl}")[0]["px"]
    # the old player takes the same 8.8 frame; near / refl are q8 in the core: use the q8 values for the reference
    nq, rq = round(near * 256), round(refl * 256)
    want = ref(plain, nq / 256, rq / 256)
    diff = [abs(o8(g) - w) for g, w in zip(got, want)]
    assert max(diff) <= 1, (max(diff), diff.index(max(diff)))
    if name != "dot" or refl:                                        # a lone dot with no reflection needs no correction
        assert got != plain


def test_crosstalk_off_changes_nothing_and_never_adds_light(tmp_path, lpsim):
    p = tmp_path / "x.lps"
    picture_scene(patterns()["random"]).write(p)
    plain = lpsim.trace(p, "--ms", 0)[0]["px"]
    assert lpsim.trace(p, "--ms", 0, "--crosstalk", "off")[0]["px"] == plain
    on = lpsim.trace(p, "--ms", 0, "--crosstalk", "on,0.05,0.03")[0]["px"]
    assert all(a <= b for a, b in zip(on, plain)) and sum(on) < sum(plain)


def test_crosstalk_works_on_the_visible_leds_only(tmp_path, lpsim, ref):
    # a bright margin does not bleed into the compensation of the LEDs: same as the visible part alone
    sc = Scene(W, H, seed=1)
    cw, ch = W + 4, H + 4
    pix = [(255, 255, 255, 255) if (x < 2 or y < 2 or x >= W + 2 or y >= H + 2) else (30, 60, 90, 255)
           for y in range(ch) for x in range(cw)]
    sc.layer("l").state(pix)
    p = tmp_path / "m.lps"
    sc.write(p)
    plain = lpsim.trace(p, "--ms", 0)[0]["px"]
    got = lpsim.trace(p, "--ms", 0, "--crosstalk", "on,0.05,0.03")[0]["px"]
    want = ref(plain, round(.05 * 256) / 256, round(.03 * 256) / 256)
    assert max(abs(o8(g) - w) for g, w in zip(got, want)) <= 1


def test_crosstalk_takes_the_glow(tmp_path, lpsim):
    sc = Scene(W, H, seed=1)
    L = sc.layer("l")
    L.state([(255, 255, 255, 255) if (x, y) == (6, 5) else (0, 0, 0, 255) for y in range(H) for x in range(W)])
    L.glow([(6, 5)], radius=2, strength=0.5)
    p = tmp_path / "g.lps"
    sc.write(p)
    a = lpsim.trace(p, "--ms", 0)[0]["px"]
    b = lpsim.trace(p, "--ms", 0, "--crosstalk", "on,0.05,0.03")[0]["px"]
    i = (5 * W + 7) * 3                                              # lit by the glow only
    assert a[i] > 0 and b[i] < a[i]


# --- scene brightness from an event ------------------------------------------------------------------

def lightning_scene():
    sc = Scene(W, H, seed=5)
    sc.var("flash", 0)
    sc.event(every_ms=2000, var="flash", to=1, rise_ms=0, hold=300, fall_ms=0)
    sc.brightness(ByVar("flash", scale=3))
    sc.layer("sky").state([(10, 20, 80, 255)] * (W * H))
    return sc


def test_brightness_rises_for_the_time_of_the_event_and_the_cache_is_untouched(tmp_path, lpsim):
    p = tmp_path / "l.lps"
    lightning_scene().write(p)
    a = lpsim.trace(p, "--ms", 8000, "--every", 20)
    b = lpsim.trace(p, "--ms", 8000, "--every", 20, "--no-cache")
    assert [f["px"] for f in a] == [f["px"] for f in b]
    lv = {f["t"]: f["level"] for f in a}
    assert min(lv.values()) == 0 and max(lv.values()) == 768
    on = [t for t, v in lv.items() if v == 768]
    # fires every 2000 ms, holds 300 ms = 15 steps of 20 ms (the first firing at 2000); the run ends at 8000
    assert on == [2000 * k + 20 * j for k in (1, 2, 3) for j in range(15)] + [8000]
    assert lv[0] == 0
    assert {f["rebuilds"] for f in a} == {1}                          # brightness is not in the cached runs


# --- cache invalidation only when a changed variable feeds a cached layer ----------------------------

def test_event_driving_particles_and_objects_never_rebuilds_the_cache(tmp_path, lpsim):
    sc = Scene(W, H, seed=2)
    sc.var("gust", 0)
    sc.event(every_ms=500, var="gust", to=3, rise_ms=100, hold=200, fall_ms=100)
    sc.layer("bg").state([(5, 5, 20, 255)] * (W * H))
    top = sc.layer("rain")
    sc.particles([(200, 200, 255, 255)], [Plane(top)], rate=8, drift=ByVar("gust", scale=4))
    sc.brightness(ByVar("gust"))
    p = tmp_path / "e.lps"
    sc.write(p)
    a = lpsim.trace(p, "--ms", 6000, "--every", 20)
    b = lpsim.trace(p, "--ms", 6000, "--every", 20, "--no-cache")
    assert max(max(f["vars"]) for f in a) > 0
    assert [f["px"] for f in a] == [f["px"] for f in b]
    assert {f["rebuilds"] for f in a} == {1}


def test_event_driving_a_cached_layer_offset_rebuilds(tmp_path, lpsim):
    sc = Scene(1, 5, seed=1)
    sc.var("f", 0)
    sc.event(every_ms=1000, var="f", to=1, rise_ms=200, hold=500, fall_ms=200)
    sc.layer("l", dy=ByVar("f", scale=2)).state([(255, 255, 255, 255) if y == 1 else (0, 0, 0, 0) for y in range(5)])
    p = tmp_path / "d.lps"
    sc.write(p)
    a = lpsim.trace(p, "--ms", 4000, "--every", 20)
    b = lpsim.trace(p, "--ms", 4000, "--every", 20, "--no-cache")
    assert [f["px"] for f in a] == [f["px"] for f in b]
    assert a[-1]["rebuilds"] > 20 and len({tuple(f["px"]) for f in a}) > 3


# --- clips ---------------------------------------------------------------------------------------------

def clip_frames(n):
    return [[(255, 0, 0, 255) if (x + y) % n == k else (0, 0, 0, 0) for y in range(H) for x in range(W)]
            for k in range(n)]


def clip_scene(**kw):
    sc = Scene(W, H, seed=4)
    sc.layer("bg").state([(0, 0, 20, 255)] * (W * H))
    top = sc.layer("fx")
    args = dict(frames=clip_frames(3), frame_ms=100, layer=top, when="show=yes")
    args.update(kw)
    sc.clip(**args)
    return sc


def test_clip_plays_only_while_its_condition_holds_and_unpacks_lazily(tmp_path, lpsim):
    p = tmp_path / "c.lps"
    clip_scene(loop=True).write(p)
    tr = lpsim.trace(p, "--ms", 3000, "--every", 20, "--set-at", "1000:show=yes", "--set-at", "2000:show=no")
    mem = {f["t"]: f["clipmem"] for f in tr}
    assert all(mem[t] == 0 for t in mem if t < 1000 or t >= 2040)
    assert all(mem[t] > 0 for t in mem if 1020 <= t <= 2000)
    assert mem[1500] == 3 * (W + 4) * (H + 4) * 4
    frames = {t: f["px"] for f, t in ((f, f["t"]) for f in tr)}
    # while playing, the frames cycle: 100 ms per frame, three frames
    assert frames[1040] != frames[1140] != frames[1240]
    assert frames[1040] == frames[1340]
    assert frames[500] == frames[2500] == frames[100]                 # nothing over the background outside


def test_clip_every_plays_once_at_random_intervals(tmp_path, lpsim):
    p = tmp_path / "c.lps"
    clip_scene(every=Range(1000, 2000)).write(p)
    tr = lpsim.trace(p, "--ms", 20000, "--every", 20, "--set", "show=yes")
    mem = [f["clipmem"] > 0 for f in tr]
    starts = sum(1 for a, b in zip(mem, mem[1:]) if not a and b)
    assert 8 <= starts <= 15                                          # every 1..2 s over 20 s, a play takes 0.3 s
    run = 0
    for m in mem:
        if m:
            run += 1
        elif run:
            assert 13 <= run <= 17                                    # 3 frames * 100 ms = 300 ms = 15 steps
            run = 0
    assert lpsim.trace(p, "--ms", 5000, "--every", 20, "--set", "show=no")[-1]["clipmem"] == 0


def test_clip_once_on_rising_edge(tmp_path, lpsim):
    p = tmp_path / "c.lps"
    clip_scene().write(p)
    tr = lpsim.trace(p, "--ms", 2000, "--every", 20, "--set-at", "500:show=yes")
    on = [f["t"] for f in tr if f["clipmem"] > 0]
    assert on and 500 <= on[0] <= 540 and on[-1] <= 860


def test_clip_writer_checks():
    sc = Scene(W, H)
    top = sc.layer("fx")
    with pytest.raises(ValueError, match="loop"):
        sc.clip(clip_frames(2), 100, top, "a=b", every=Range(1000, 2000), loop=True)
    with pytest.raises(ValueError, match="frame_ms"):
        sc.clip(clip_frames(2), 0, top, "a=b")
    with pytest.raises(ValueError, match="frames"):
        sc.clip([], 100, top, "a=b")
    with pytest.raises(ValueError, match="pixels"):
        sc.clip([[(0, 0, 0, 0)] * 3], 100, top, "a=b")


def test_event_every_is_in_ms():
    sc = Scene(1, 1)
    sc.var("v")
    sc.event(every_ms=1500, var="v", to=1, rise_ms=0, hold=0, fall_ms=0)
    with pytest.raises(ValueError, match="durations"):
        sc.event(every_ms=90000000, var="v", to=1, rise_ms=0, hold=0, fall_ms=0)


FB = (W + 4) * (H + 4) * 4


def exact_frames(n):
    return [[((x * 20 + k * 60) % 256, (y * 20 + k * 200) % 256, k * 50 + 5, 255) for y in range(H) for x in range(W)]
            for k in range(n)]


def test_clip_frames_are_exact_after_delta_decode(tmp_path, lpsim):
    fr = exact_frames(3)
    sc = Scene(W, H, seed=4)
    sc.layer("bg").state([(1, 2, 3, 255)] * (W * H))
    sc.clip(fr, 100, sc.layer("fx"), "show=yes", loop=True)
    p = tmp_path / "e.lps"
    sc.write(p)
    tr = {f["t"]: f for f in lpsim.trace(p, "--ms", 1500, "--every", 20, "--set-at", "1000:show=yes")}
    for k in range(3):
        want = [c << 8 for px in fr[k] for c in px[:3]]
        assert tr[1020 + 100 * k]["px"] == want, k
    assert tr[1320]["px"] == [c << 8 for px in fr[0] for c in px[:3]]   # looped
    assert tr[500]["px"] == [v << 8 for _ in range(W * H) for v in (1, 2, 3)]


def once_two(tmp_path, lpsim, a_cond, b_cond, a_loop, sets):
    sc = Scene(W, H, seed=4)
    sc.layer("bg").state([(0, 0, 20, 255)] * (W * H))
    top = sc.layer("fx")
    sc.clip(clip_frames(2), 100, top, a_cond, loop=a_loop)
    sc.clip(clip_frames(3), 100, top, b_cond)
    p = tmp_path / "two.lps"
    sc.write(p)
    return lpsim.trace(p, "--ms", 2000, "--every", 20, *sets)


def test_two_once_clips_rising_together_both_play_one_after_the_other(tmp_path, lpsim):
    tr = once_two(tmp_path, lpsim, "show=yes", "show=yes", False, ["--set-at", "500:show=yes"])
    runs, cur = [], None
    for f in tr:
        m = f["clipmem"]
        if m and (cur is None or cur[0] != m):
            cur = [m, f["t"], f["t"]]
            runs.append(cur)
        elif m:
            cur[2] = f["t"]
        else:
            cur = None
    assert [r[0] for r in runs] == [2 * FB, 3 * FB]                    # the first, then the one that waited
    assert runs[1][1] > runs[0][2] and runs[0][2] - runs[0][1] + 20 == 200


def test_once_clip_rising_while_a_loop_clip_holds_the_buffer_plays_when_it_ends(tmp_path, lpsim):
    tr = once_two(tmp_path, lpsim, "a=yes", "b=yes", True,
                  ["--set", "a=yes", "--set-at", "500:b=yes", "--set-at", "1000:a=no"])
    mem = {f["t"]: f["clipmem"] for f in tr}
    assert all(mem[t] == 2 * FB for t in mem if 40 <= t <= 1000)       # the loop clip holds the buffer, b waits
    after = [t for t in mem if t > 1000 and mem[t] == 3 * FB]
    assert after and after[0] <= 1060 and after[-1] <= 1400            # then b plays at once, once
    assert mem[1600] == 0


def test_clip_buffer_is_exactly_the_largest_clip(tmp_path, lpsim):
    p = tmp_path / "cap.lps"
    once_two(tmp_path, lpsim, "a=yes", "b=yes", False, [])
    sc = Scene(W, H, seed=4)
    sc.layer("bg").state([(0, 0, 20, 255)] * (W * H))
    assert lpsim.trace(write_scene(sc, p), "--ms", 0)[0]["clipcap"] == 0
    top = sc.layers[0]
    sc.clip(clip_frames(2), 100, top, "a=yes")
    sc.clip(clip_frames(5), 100, top, "b=yes")
    assert lpsim.trace(write_scene(sc, p), "--ms", 0)[0]["clipcap"] == 5 * FB


def write_scene(sc, p):
    sc.write(p)
    return p
