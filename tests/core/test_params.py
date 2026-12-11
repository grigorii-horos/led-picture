"""Task 7: params by value (fade), variables, events, ByVar (docs/format.md)."""
import pytest

from scene import Scene, ByValue, ByVar, Range, Plane

W, H = 13, 11
CW, CH = 17, 15


def write(tmp_path, sc, name="v.lps"):
    p = tmp_path / name
    sc.write(p)
    return p


def lone(w=1, h=1):
    sc = Scene(w, h, seed=3)
    sc.layer("l").state([(0, 0, 0, 255)] * (w * h))
    return sc


def vars_of(tr, i=0):
    return [(f["t"], f["vars"][i]) for f in tr]


# --- ByValue fade -----------------------------------------------------------------------------------

def weather_brightness(fade):
    sc = lone()
    sc.brightness(ByValue("weather", {0: 0, 1: 1, 4: 2}, fade_ms=fade))
    return sc


def test_byvalue_numeric_interpolates_and_clamps(tmp_path, lpsim):
    p = write(tmp_path, weather_brightness(0))
    got = {}
    for w in (-3, 0, 1, 2, 4, 9):
        got[w] = lpsim.trace(p, "--ms", 0, "--set", f"weather={w}")[0]["level"]
    assert got[-3] == 0 and got[0] == 0 and got[1] == 256 and got[4] == 512 and got[9] == 512
    assert abs(got[2] - 341) <= 1                                      # 1 + 1/3


def test_byvalue_fades_linearly_over_fade_ms(tmp_path, lpsim):
    p = write(tmp_path, weather_brightness(1000))
    tr = lpsim.trace(p, "--ms", 4000, "--every", 20, "--set", "weather=0", "--set-at", "2000:weather=4")
    lv = {f["t"]: f["level"] for f in tr}
    assert lv[1980] == 0 and lv[2000] == 0
    assert abs(lv[2500] - 256) <= 12                                   # halfway of 0..512
    assert lv[3100] == 512 and lv[4000] == 512
    steps = [abs(b - a) for a, b in zip(lv.values(), list(lv.values())[1:])]
    assert max(steps) <= 512 * 20 // 1000 + 3                          # never a jump
    # no change of the target: no movement; the first value needs no fade
    assert lpsim.trace(p, "--ms", 0, "--set", "weather=4")[0]["level"] == 512


def test_fade_retargets_from_where_it_is(tmp_path, lpsim):
    p = write(tmp_path, weather_brightness(1000))
    tr = lpsim.trace(p, "--ms", 3000, "--every", 20, "--set", "weather=0", "--set-at", "1000:weather=4",
                     "--set-at", "1500:weather=0")
    lv = {f["t"]: f["level"] for f in tr}
    assert 200 <= lv[1500] <= 300                                      # half way up
    assert lv[2000] < lv[1500] and lv[2600] == 0                       # then back down, from there, over 1 s


def test_string_values_select_and_fade(tmp_path, lpsim):
    sc = lone()
    sc.brightness(ByValue("season", {"winter": 1, "summer": -1}, fade_ms=1000))
    p = write(tmp_path, sc)
    tr = lpsim.trace(p, "--ms", 3000, "--every", 20, "--set", "season=winter", "--set-at", "1000:season=summer")
    lv = {f["t"]: f["level"] for f in tr}
    assert lv[0] == 256 and lv[3000] == -256
    assert abs(lv[1500]) <= 12 and max(abs(lv[t + 20] - lv[t]) for t in range(0, 3000, 20)) <= 2 * 256 * 20 // 1000 + 3


def swing(tr, w=9):
    """vertical-free horizontal offset of the lit pixel (centre of mass - 4) per frame"""
    out = []
    for f in tr:
        v = [f["px"][x * 3] for x in range(w)]
        out.append(sum(x * a for x, a in enumerate(v)) / sum(v) - 4)
    return out


def test_sway_amplitude_follows_a_faded_value(tmp_path, lpsim):
    sc = Scene(9, 1, seed=4)
    L = sc.layer("l")
    L.state([(255, 255, 255, 255) if x == 4 else (0, 0, 0, 0) for x in range(9)])
    L.sway((4, 0), amp_px=ByValue("weather", {0: 0, 1: 1, 4: 2}, fade_ms=2000), period_ms=500)
    tr = lpsim.trace(write(tmp_path, sc), "--ms", 7000, "--every", 20, "--set", "weather=0", "--set-at", "2000:weather=4")
    off = swing(tr)
    def amp(a, b):
        return max(abs(o) for o, f in zip(off, tr) if a <= f["t"] < b)
    assert amp(0, 2000) < 0.05                                         # amplitude 0: still
    assert amp(2000, 2500) < 0.7                                       # growing, not jumped
    assert 0.8 < amp(3000, 3500) < 1.4                                 # about half way
    assert amp(5000, 7000) > 1.9                                       # full 2 px


# --- variables and events ---------------------------------------------------------------------------

def wind_scene(**kw):
    sc = lone()
    sc.var("wind", 0)
    args = dict(every_ms=1000, var="wind", to=4, rise_ms=500, hold=1000, fall_ms=500)
    args.update(kw)
    sc.event(**args)
    return sc


def test_event_rises_holds_falls_in_the_given_times(tmp_path, lpsim):
    tr = lpsim.trace(write(tmp_path, wind_scene()), "--ms", 3000, "--every", 10)
    v = dict(vars_of(tr))
    assert v[0] == 0 and v[1000] == 0
    assert abs(v[1250] - 512) <= 20 and abs(v[1500] - 1024) <= 25      # linear rise over 500 ms
    assert v[1600] == 1024 and v[2400] == 1024                         # hold 1000 ms
    assert abs(v[2750] - 512) <= 20 and v[3000] <= 25                  # linear fall over 500 ms
    assert max(v.values()) <= 1024


def test_event_never_overlaps_itself(tmp_path, lpsim):
    # due every 1 s, but a firing takes 2 s: the next one starts when the last has finished falling
    tr = lpsim.trace(write(tmp_path, wind_scene()), "--ms", 12000, "--every", 20)
    v = dict(vars_of(tr))
    assert max(v.values()) == 1024
    plateaus, run = [], 0
    for t in sorted(v):
        if v[t] == 1024:
            run += 20
        elif run:
            plateaus.append(run)
            run = 0
    assert len(plateaus) == 5 and all(960 <= p <= 1060 for p in plateaus)
    for k in range(5):                                                 # back to rest between firings
        assert v[3000 + 2000 * k] <= 25


def test_event_every_range_and_seed(tmp_path, lpsim):
    p = write(tmp_path, wind_scene(every_ms=Range(1000, 3000), hold=Range(100, 400), rise_ms=100, fall_ms=100))
    a = lpsim.trace(p, "--ms", 20000, "--every", 20)
    b = lpsim.trace(p, "--ms", 20000, "--every", 20)
    c = lpsim.trace(p, "--ms", 20000, "--every", 20, "--seed", 99)
    assert vars_of(a) == vars_of(b)
    assert vars_of(a) != vars_of(c)


def test_event_waits_for_its_condition(tmp_path, lpsim):
    sc = lone()
    sc.var("wind", 0)
    sc.event(every_ms=500, var="wind", to=2, rise_ms=100, hold=200, fall_ms=100, when="weather>=2")
    p = write(tmp_path, sc)
    low = lpsim.trace(p, "--ms", 5000, "--every", 20, "--set", "weather=1")
    assert max(v for _, v in vars_of(low)) == 0
    high = lpsim.trace(p, "--ms", 5000, "--every", 20, "--set", "weather=1", "--set-at", "2000:weather=3")
    v = vars_of(high)
    assert max(x for t, x in v if t < 2000) == 0 and max(x for t, x in v if t >= 2000) == 512
    sc2 = lone()
    sc2.var("wind", 0)
    sc2.event(every_ms=500, var="wind", to=2, rise_ms=100, hold=200, fall_ms=100, when="season=winter")
    p2 = write(tmp_path, sc2, "s.lps")
    assert max(x for _, x in vars_of(lpsim.trace(p2, "--ms", 3000, "--set", "season=summer"))) == 0
    assert max(x for _, x in vars_of(lpsim.trace(p2, "--ms", 3000, "--set", "season=winter"))) == 512


def test_event_chance(tmp_path, lpsim):
    def rises(chance):
        tr = lpsim.trace(write(tmp_path, wind_scene(every_ms=1000, rise_ms=0, hold=0, fall_ms=100, chance=chance)),
                         "--ms", 200000, "--every", 20)
        v = [x for _, x in vars_of(tr)]
        return sum(1 for a, b in zip(v, v[1:]) if a == 0 and b > 0)
    assert rises(0.0) == 0
    assert 70 <= rises(0.5) <= 130                                     # about half of ~190 firings
    assert rises(1.0) >= 170


def test_event_chance_zero_never_fires_whatever_the_seed(tmp_path, lpsim):
    p = write(tmp_path, wind_scene(every_ms=500, rise_ms=0, hold=0, fall_ms=100, chance=0.0))
    for seed in range(1, 25):
        assert max(x for _, x in vars_of(lpsim.trace(p, "--seed", seed, "--ms", 20000, "--every", 50))) == 0, seed


def test_events_on_one_variable_give_the_maximum(tmp_path, lpsim):
    sc = lone()
    sc.var("wind", 0.5)
    sc.event(every_ms=1000, var="wind", to=2, rise_ms=0, hold=5000, fall_ms=0)
    sc.event(every_ms=3000, var="wind", to=1, rise_ms=0, hold=5000, fall_ms=0)
    sc.event(every_ms=2000, var="wind", to=3, rise_ms=1000, hold=500, fall_ms=1000)
    v = dict(vars_of(lpsim.trace(write(tmp_path, sc), "--ms", 12000, "--every", 20)))
    assert min(v.values()) == 128 and v[500] == 128                    # rest 0.5 is the floor
    assert v[1500] == 512                                              # event 1 (to 2) beats event 2 (to 1) alone
    assert v[3200] == 768                                              # event 3 (to 3) at its plateau beats both
    assert v[5000] == 512 and max(v.values()) == 768


def test_variable_params_in_brightness_and_layer_dy(tmp_path, lpsim):
    sc = Scene(1, 5, seed=1)
    sc.var("flash", 0)
    sc.event(every_ms=1000, var="flash", to=1, rise_ms=0, hold=1000, fall_ms=0)
    sc.brightness(ByVar("flash", scale=2, offset=-1))
    L = sc.layer("l", dy=ByVar("flash", scale=2))
    L.state([(255, 255, 255, 255) if y == 1 else (0, 0, 0, 0) for y in range(5)])
    p = write(tmp_path, sc)
    a = lpsim.trace(p, "--ms", 4000, "--every", 20)
    b = lpsim.trace(p, "--ms", 4000, "--every", 20, "--no-cache")
    assert [f["px"] for f in a] == [f["px"] for f in b] and [f["level"] for f in a] == [f["level"] for f in b]
    lv = {f["t"]: f["level"] for f in a}
    assert lv[500] == -256 and lv[1500] == 256                          # -1 at rest, -1 + 2 at flash 1
    rows = {f["t"]: [f["px"][(y * 1) * 3] for y in range(5)] for f in a}
    assert rows[500].index(max(rows[500])) == 1 and rows[1500].index(max(rows[1500])) == 3   # dy 2 down


def test_particle_drift_follows_a_variable(tmp_path, lpsim):
    from scene import Rect
    sc = Scene(W, H, seed=2)
    layer = sc.layer("sky")
    layer.state([(0, 0, 0, 255)] * (CW * CH))
    sc.var("wind", 0)
    sc.event(every_ms=3000, var="wind", to=1, rise_ms=0, hold=100000, fall_ms=0)
    sc.particles(colours=[(255, 255, 255, 255)], planes=[Plane(layer)], rate=20, velocity=10, max_alive=64,
                 drift=ByVar("wind", scale=20), area=Rect(0, 0, 2, 1))
    st = lpsim.pstats(write(tmp_path, sc), "--ms", 8000, "--every", 100)

    def mean_x(a, b):
        xs = [q[0] / 256 for f in st if a <= f["pt"] < b for q in f["p"][0]["fl"]]
        return sum(xs) / len(xs)
    assert mean_x(1000, 2900) < 4.5 and mean_x(4000, 8000) > 7


def test_relaunch_reads_a_variable(tmp_path, lpsim):
    sc = Scene(W, H, seed=8)
    layer = sc.layer("sky")
    layer.state([(0, 0, 0, 255)] * (CW * CH))
    sf = sc.surface([(x - 2, y - 2) for y in range(8, 13) for x in range(17)], 60)
    sc.var("gust", 0)
    sc.event(every_ms=15000, var="gust", to=12, rise_ms=0, hold=100000, fall_ms=0)
    sc.particles(colours=[(255, 255, 255, 255)], planes=[Plane(layer, surface=sf, land="scatter")], rate=3,
                 lie_ms=Range(100000, 100000), relaunch=("gust", 4), max_alive=64)
    st = lpsim.pstats(write(tmp_path, sc), "--ms", 40000, "--every", 1000)
    assert st[14]["p"][0]["relaunched"] == 0 and st[-1]["p"][0]["relaunched"] > 0


# --- writer -----------------------------------------------------------------------------------------

def test_writer_variable_checks():
    sc = lone()
    sc.var("wind", 1)
    with pytest.raises(ValueError, match="twice"):
        sc.var("wind")
    with pytest.raises(ValueError, match="not declared"):
        sc.brightness(ByVar("nope"))
    with pytest.raises(ValueError, match="not declared"):
        sc.event(every_ms=1000, var="nope", to=1, rise_ms=0, hold=0, fall_ms=0)
    with pytest.raises(ValueError, match="rest"):
        sc.event(every_ms=1000, var="wind", to=0.5, rise_ms=0, hold=0, fall_ms=0)
    with pytest.raises(ValueError, match="chance"):
        sc.event(every_ms=1000, var="wind", to=2, rise_ms=0, hold=0, fall_ms=0, chance=1.5)
    with pytest.raises(ValueError, match="fade_ms"):
        ByValue("a", {0: 1}, fade_ms=-1)
    with pytest.raises(ValueError, match="variable"):
        sc.brightness(ByValue("wind", {0: 1}))                         # a variable is not a value


def test_writer_forbids_a_variable_named_like_a_value():
    a = lone()
    a.brightness(ByValue("wind", {0: 0, 1: 1}))
    with pytest.raises(ValueError, match="name of a value"):
        a.var("wind")
    b = lone()
    b.layer("x", when="wind>2")
    with pytest.raises(ValueError, match="name of a value"):
        b.var("wind")
    c = lone()
    c.var("wind")
    c.layer("x", when="wind>2")                                        # a condition may read a variable (Task 11b)
    with pytest.raises(ValueError, match="variable"):
        c.layer("y", when="wind=2")                                    # but not compare it as a string


def test_core_rejects_param_naming_an_unknown_variable(tmp_path, lpsim):
    import struct
    import zlib
    sc = lone()
    sc.var("wind")
    sc.brightness(ByVar("wind", scale=3))
    raw = bytearray(write(tmp_path, sc).read_bytes())
    body = bytearray(zlib.decompress(bytes(raw[20:])))
    pat = b"\x03\x00" + struct.pack("<ii", 768, 0)
    assert body.count(pat) == 1
    body = body.replace(pat, b"\x03\x07" + struct.pack("<ii", 768, 0))
    bad = bytes(raw[:12]) + struct.pack("<I", len(body)) + bytes(raw[16:20]) + zlib.compress(bytes(body))
    (tmp_path / "bad.lps").write_bytes(bad)
    r = lpsim(tmp_path / "bad.lps", "--ms", 0, check=False)
    assert r.returncode == 2 and "variable" in r.stderr


# --- after_end and event groups ---------------------------------------------------------------------

def firings(tr, i=0):
    """[(start ms, end ms)] of the variable i above its rest"""
    out, start = [], None
    for t, x in vars_of(tr, i):
        if x and start is None:
            start = t
        elif not x and start is not None:
            out.append((start, t))
            start = None
    return out


def test_after_end_counts_the_pause_from_the_end_of_a_firing(tmp_path, lpsim):
    # a 1 s firing every 2 s: from the start it would be a 1 s pause, from the end a 2 s one
    sc = wind_scene(every_ms=2000, rise_ms=0, hold=1000, fall_ms=0, after_end=True)
    f = firings(lpsim.trace(write(tmp_path, sc), "--ms", 20000, "--every", 20))
    gaps = [b[0] - a[1] for a, b in zip(f, f[1:])]
    assert len(gaps) >= 5 and all(1960 <= g <= 2060 for g in gaps), gaps


def group_scene(**kw):
    sc = lone()
    for v in ("a", "b", "c"):
        sc.var(v, 0)
    sc.event(Range(600, 900), "a", 1, rise_ms=0, hold=300, fall_ms=0, group="g", after_end=True, weight=2, **kw)
    sc.event(None, "b", 1, rise_ms=0, hold=300, fall_ms=0, group="g")
    sc.event(None, "c", 1, rise_ms=0, hold=300, fall_ms=0, group="g", when="weather>=2")
    return sc


def test_a_group_fires_one_member_at_a_time_within_its_bounds_by_weight(tmp_path, lpsim):
    tr = lpsim.trace(write(tmp_path, group_scene()), "--ms", 60000, "--every", 20, "--set", "weather=3")
    f = sorted((s, e, i) for i in range(3) for s, e in firings(tr, i))
    gaps = [b[0] - a[1] for a, b in zip(f, f[1:])]
    assert all(560 <= g <= 940 for g in gaps), gaps                  # never two at once, the pause in its bounds
    n = [sum(1 for x in f if x[2] == i) for i in range(3)]
    assert abs(n[0] - 2 * n[1]) <= 2 and abs(n[1] - n[2]) <= 1, n    # shares 2 : 1 : 1 by the bag


def test_a_member_whose_condition_fails_is_skipped(tmp_path, lpsim):
    tr = lpsim.trace(write(tmp_path, group_scene()), "--ms", 30000, "--every", 20, "--set", "weather=0")
    assert firings(tr, 2) == [] and firings(tr, 0) and firings(tr, 1)


def test_group_members_take_no_schedule_of_their_own():
    sc = lone()
    sc.var("a", 0)
    sc.var("b", 0)
    sc.event(1000, "a", 1, rise_ms=0, hold=100, fall_ms=0, group="g")
    with pytest.raises(ValueError):
        sc.event(1000, "b", 1, rise_ms=0, hold=100, fall_ms=0, group="g")


def test_an_in_turn_group_fires_its_members_strictly_in_order(tmp_path, lpsim):
    sc = lone()
    for v in ("a", "b", "c"):
        sc.var(v, 0)
    sc.event(Range(300, 600), "a", 1, rise_ms=0, hold=Range(200, 900), fall_ms=0, group="g", after_end=True,
             in_turn=True)
    sc.event(None, "b", 1, rise_ms=0, hold=Range(200, 900), fall_ms=0, group="g")
    sc.event(None, "c", 1, rise_ms=0, hold=300, fall_ms=0, group="g", when="weather>=2")
    for weather, order in ((3, "abc"), (0, "ab")):
        tr = lpsim.trace(write(tmp_path, sc), "--ms", 40000, "--every", 20, "--set", f"weather={weather}")
        seq = "".join("abc"[i] for _, _, i in sorted((s, e, i) for i in range(3) for s, e in firings(tr, i)))
        assert len(seq) >= 20 and seq == (order * 40)[:len(seq)], seq


def test_in_turn_only_on_the_first_event_of_a_group():
    sc = lone()
    sc.var("a", 0)
    with pytest.raises(ValueError):
        sc.event(1000, "a", 1, rise_ms=0, hold=100, fall_ms=0, in_turn=True)


def test_a_group_with_no_repeat_2_never_repeats_either_of_the_last_two(tmp_path, lpsim):
    sc = lone()
    names = [f"v{k}" for k in range(5)]
    for v in names:
        sc.var(v, 0)
    sc.event(300, names[0], 1, rise_ms=0, hold=200, fall_ms=0, group="g", after_end=True, no_repeat=2)
    for v in names[1:]:
        sc.event(None, v, 1, rise_ms=0, hold=200, fall_ms=0, group="g")
    tr = lpsim.trace(write(tmp_path, sc), "--ms", 60000, "--every", 20)
    seq = [i for _, _, i in sorted((s, e, i) for i in range(5) for s, e in firings(tr, i))]
    assert len(seq) >= 80
    assert all(seq[k] not in seq[max(0, k - 2):k] for k in range(len(seq))), seq
    assert all(10 <= seq.count(i) for i in range(5))


def test_no_repeat_only_on_the_first_event_of_a_group_and_at_most_2():
    sc = lone()
    sc.var("a", 0)
    with pytest.raises(ValueError):
        sc.event(1000, "a", 1, rise_ms=0, hold=100, fall_ms=0, no_repeat=2)
    with pytest.raises(ValueError):
        sc.event(1000, "a", 1, rise_ms=0, hold=100, fall_ms=0, group="g", no_repeat=3)
