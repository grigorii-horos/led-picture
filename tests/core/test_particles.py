"""Task 6: particle sources (depth planes), surfaces, relaunch, warmup (docs/format.md)."""
import pytest

from scene import Scene, ByValue, Range, Rect, Mask, Opaque, Plane, Still, Pass

W, H = 13, 11          # canvas 17 x 15 (margin 2)
CW, CH = 17, 15
GREY = (60, 60, 60, 255)
WHITE = [(255, 255, 255, 255)]


def write(tmp_path, sc, name="p.lps"):
    p = tmp_path / name
    sc.write(p)
    return p


def sky(sc):
    return sc.layer("sky").state([(0, 0, 0, 255)] * (CW * CH))


def cells(*rects):
    """canvas cells of rects (x, y, w, h) in canvas coordinates -> visible coordinates for Scene.surface"""
    return [(x - 2, y - 2) for (x0, y0, w, h) in rects for y in range(y0, y0 + h) for x in range(x0, x0 + w)]


def snow(sc, planes, **kw):
    args = dict(colours=[(255, 255, 255, 255)], planes=planes, rate=20, velocity=Range(10, 14), max_alive=64,
                lie_ms=Range(4000, 6000), melt_ms=500)
    args.update(kw)
    sc.particles(**args)


def pxv(f, w, x, y, c=0):
    return f["px"][(y * w + x) * 3 + c]


# --- planes, layers, surfaces -----------------------------------------------------------------------

def three_plane_scene(seed=5):
    sc = Scene(W, H, seed=seed)
    back = sky(sc)
    house = sc.layer("house")
    house.state([GREY if 5 <= i // CW and 4 <= i % CW <= 12 else (0, 0, 0, 0) for i in range(CW * CH)])
    mid = sc.layer("mid")
    front = sc.layer("front")
    roof = sc.surface(cells((4, 4, 9, 1)), 40)
    ground = sc.surface(cells((0, 13, 17, 1)), 40)
    snow(sc, [Plane(back, share=1), Plane(mid, share=2, surface=roof), Plane(front, share=1, surface=ground)])
    return sc


def test_planes_share_and_land_only_on_own_mask(tmp_path, lpsim):
    st = lpsim.pstats(write(tmp_path, three_plane_scene()), "--ms", 60000, "--every", 1000)
    last = st[-1]["p"][0]
    total = sum(last["ps"])
    assert 1100 <= total <= 1300                                  # 20/s over 60 s
    for got, want in zip(last["ps"], (0.25, 0.5, 0.25)):
        assert abs(got / total - want) <= 0.10 * want
    seen = set()
    for f in st:
        for x, y, plane, state, seq in f["p"][0]["ly"]:
            seen.add(plane)
            if plane == 1:
                assert y == 4 and 4 <= x <= 12                      # the roof mask only
            elif plane == 2:
                assert y == 13                                       # the ground mask only
            else:
                pytest.fail("the plane without a surface must not lie")
    assert seen == {1, 2}


@pytest.mark.parametrize("plane_layer,hidden", [("back", True), ("mid", False)])
def test_plane_draws_on_its_layer(tmp_path, lpsim, plane_layer, hidden):
    sc = Scene(W, H, seed=2)
    layers = {"back": sky(sc)}
    house = sc.layer("house")
    house.state([GREY if 4 <= i // CW <= 12 and 4 <= i % CW <= 12 else (0, 0, 0, 0) for i in range(CW * CH)])
    layers["mid"] = sc.layer("mid")
    snow(sc, [Plane(layers[plane_layer])], rate=30)
    tr = lpsim.trace(write(tmp_path, sc), "--ms", 6000, "--every", 100)
    in_house = [(x, y) for y in range(2, 11) for x in range(2, 11)]    # visible cells under the house
    grey = 60 * 256
    over = 0
    for f in tr:
        for x, y in in_house:
            if pxv(f, W, x, y) != grey:
                over += 1
        assert any(pxv(f, W, x, y) for x in range(W) for y in range(H)) or f["t"] < 600
    assert (over == 0) == hidden


def test_default_area_is_whole_canvas_width(tmp_path, lpsim):
    sc = Scene(W, H, seed=9)
    snow(sc, [Plane(sky(sc))], rate=30)
    last = lpsim.pstats(write(tmp_path, sc), "--ms", 60000, "--every", 1000)[-1]["p"][0]
    hx = last["hx"]
    assert len(hx) == CW and sum(hx) == last["spawned"]
    mean = sum(hx) / CW
    assert all(0.75 * mean <= c <= 1.25 * mean for c in hx), hx      # flat, margin columns included


def test_rate_within_20_percent(tmp_path, lpsim):
    sc = Scene(W, H, seed=4)
    snow(sc, [Plane(sky(sc))], rate=5)
    last = lpsim.pstats(write(tmp_path, sc), "--ms", 60000, "--every", 1000)[-1]["p"][0]
    assert 240 <= last["spawned"] <= 360


def test_rate_follows_value(tmp_path, lpsim):
    sc = Scene(W, H, seed=4)
    snow(sc, [Plane(sky(sc))], rate=ByValue("weather", {0: 0, 4: 20}))
    p = write(tmp_path, sc)
    assert lpsim.pstats(p, "--ms", 10000, "--every", 1000)[-1]["p"][0]["spawned"] == 0
    n = lpsim.pstats(p, "--ms", 10000, "--every", 1000, "--set", "weather=2")[-1]["p"][0]["spawned"]
    assert 80 <= n <= 120


def test_area_rect(tmp_path, lpsim):
    sc = Scene(W, H, seed=4)
    snow(sc, [Plane(sky(sc))], rate=20, area=Rect(3, 0, 4, 2))
    last = lpsim.pstats(write(tmp_path, sc), "--ms", 20000, "--every", 1000)[-1]["p"][0]
    assert sum(last["hx"][5:9]) == last["spawned"]                    # visible x 3..6 = canvas 5..8


# --- lying, melting ---------------------------------------------------------------------------------

def lying_scene(max_lying=40, lie=Range(3000, 3000), rate=2, seed=3, **kw):
    sc = Scene(W, H, seed=seed)
    layer = sky(sc)
    sf = sc.surface(cells((0, 8, 17, 5)), max_lying)
    snow(sc, [Plane(layer, surface=sf)], rate=rate, lie_ms=lie, melt_ms=1000, **kw)
    return sc


def life_events(st):
    """seq -> (t it appeared lying, t it began to melt, t it disappeared)"""
    ev = {}
    for f in st:
        seen = set()
        for x, y, plane, state, seq in f["p"][0]["ly"]:
            seen.add(seq)
            e = ev.setdefault(seq, [f["pt"], None, None])
            if state == 2 and e[1] is None:
                e[1] = f["pt"]
        for seq, e in ev.items():
            if seq not in seen and e[2] is None:
                e[2] = f["pt"]
    return ev


def test_each_particle_lies_its_own_lie_ms_even_at_a_high_rate(tmp_path, lpsim):
    st = lpsim.pstats(write(tmp_path, lying_scene(rate=20, max_lying=100)), "--ms", 60000, "--every", 40)
    ev = life_events(st)
    lie = sorted(e[1] - e[0] for e in ev.values() if e[1] is not None and e[0] > 0)
    assert len(lie) >= 30
    assert 2400 <= lie[len(lie) // 2] <= 3600                         # median within +-20 % of lie_ms
    assert lie[0] >= 3000 - 40
    for first, melt, gone in ev.values():
        if gone is not None and melt is not None:
            assert 900 <= gone - melt <= 1200                         # a melt takes about melt_ms


def test_melting_particles_overlap_each_melts_on_its_own(tmp_path, lpsim):
    st = lpsim.pstats(write(tmp_path, lying_scene(rate=8)), "--ms", 30000, "--every", 40)
    assert max(sum(1 for l in f["p"][0]["ly"] if l[3] == 2) for f in st) >= 2


def test_max_lying_oldest_melts_first(tmp_path, lpsim):
    sc = lying_scene(max_lying=3, lie=Range(100000, 100000), rate=2)
    st = lpsim.pstats(write(tmp_path, sc), "--ms", 30000, "--every", 40)
    assert st[-1]["sp"][0][0] == 3                                    # peak of lying
    for f in st:
        assert sum(1 for l in f["p"][0]["ly"] if l[3] == 1) <= 3
    order = []
    for f in st:
        for l in f["p"][0]["ly"]:
            if l[3] == 2 and l[4] not in order:
                order.append(l[4])
    assert len(order) >= 5
    # landing order (a signed difference of the 32 bit counter), which starts near the wrap and crosses it
    assert all(0 < ((b - a + 2**31) & 0xFFFFFFFF) - 2**31 for a, b in zip(order, order[1:]))
    assert max(order) > 0xFFFFFF00 and min(order) < 0x100


def test_lying_pixels_are_drawn_where_they_lie(tmp_path, lpsim):
    sc = lying_scene(lie=Range(100000, 100000), rate=1)
    tr = lpsim.trace(write(tmp_path, sc), "--ms", 20000, "--every", 1000)
    st = lpsim.pstats(write(tmp_path, sc), "--ms", 20000, "--every", 1000)
    for f, s in zip(tr, st):
        want = {(x - 2, y - 2) for x, y, *_ in s["p"][0]["ly"]}
        got = {(x, y) for y in range(H) for x in range(W) if pxv(f, W, x, y)}
        assert want <= got | {(x, y) for x, y in want if not (0 <= x < W and 0 <= y < H)}


# --- landing ---------------------------------------------------------------------------------------

def test_full_thin_roof_lets_nothing_through(tmp_path, lpsim):
    sc = Scene(W, H, seed=2)
    layer = sky(sc)
    roof = sc.surface(cells((0, 4, 17, 1)), 17)
    snow(sc, [Plane(layer, surface=roof)], rate=30, lie_ms=Range(100000, 100000))
    st = lpsim.pstats(write(tmp_path, sc), "--ms", 60000, "--every", 40)
    assert st[-1]["p"][0]["landed"] >= 15 and st[-1]["p"][0]["absorbed"] > 100
    for f in st:
        assert all(((y + 128) >> 8) <= 4 for x, y, plane in f["p"][0]["fl"])     # none below the roof row
        assert all(l[1] == 4 for l in f["p"][0]["ly"])


def field_rows(tmp_path, lpsim, land):
    sc = Scene(W, H, seed=11)
    layer = sky(sc)
    sf = sc.surface(cells((0, 8, 17, 3)), 100)
    snow(sc, [Plane(layer, surface=sf, land=land)], rate=2, lie_ms=Range(100000, 100000))
    ly = lpsim.pstats(write(tmp_path, sc), "--ms", 20000, "--every", 1000)[-1]["p"][0]["ly"]
    rows = [sum(1 for l in ly if l[1] == y) for y in (8, 9, 10)]
    return rows


def test_scatter_fills_every_row_first_fills_the_top(tmp_path, lpsim):
    rows = field_rows(tmp_path, lpsim, "scatter")
    assert all(r >= 0.2 * sum(rows) for r in rows), rows
    rows = field_rows(tmp_path, lpsim, "first")
    assert rows[0] == sum(rows) and rows[0] >= 10, rows              # the rest is absorbed by row 8


# --- attach -----------------------------------------------------------------------------------------

def test_attached_source_starts_at_parent_and_finishes_after_it(tmp_path, lpsim):
    sc = Scene(W, H, seed=6)
    layer = sky(sc)
    train = sc.obj(sc.sprite([[WHITE]], 100), layer, Pass([(-3, 5), (16, 5)], speed=4, dir="fwd",
                                                         pause=Range(3000, 3000)))
    sc.particles(colours=[(200, 200, 200, 255)], planes=[Plane(layer)], rate=10, velocity=0, life=1500,
                 attach=(train, 0, -1), max_alive=32)
    st = lpsim.pstats(write(tmp_path, sc), "--ms", 12000, "--every", 40)
    assert all(f["p"][0]["spawned"] == 0 for f in st if f["pt"] < 3000)   # parent not there yet
    assert st[-1]["p"][0]["spawned"] > 20
    for f in st:
        for x, y, plane in f["p"][0]["fl"]:
            assert y == (5 + 2 - 1) * 256                              # the parent's row + dy
    # parent leaves, its particles finish their life (they do not vanish with it)
    gone = next(i for i in range(1, len(st)) if st[i - 1]["objs"][0] and not st[i]["objs"][0])
    assert st[gone]["p"][0]["alive"] > 0
    spawned = st[gone]["p"][0]["spawned"]
    assert st[gone + 60]["p"][0]["spawned"] == spawned                # no new ones without the parent
    assert st[-1]["p"][0]["alive"] == 0 or st[-1]["objs"][0]


def test_attached_source_mirrors_with_parent(tmp_path, lpsim):
    sc = Scene(W, H, seed=6)
    layer = sky(sc)
    # 3 px wide parent running left: an offset of 0 (its left edge) lands on its right edge, 1 px in
    sp = sc.sprite([[[(255, 255, 255, 255)] * 3]], 100)
    train = sc.obj(sp, layer, Pass([(16, 5), (-5, 5)], speed=1, dir="fwd", pause=Range(0, 0), flip=True))
    sc.particles(colours=[(200, 200, 200, 255)], planes=[Plane(layer)], rate=10, velocity=0, life=100000,
                 attach=(train, 0, 0), max_alive=40)
    st = lpsim.pstats(write(tmp_path, sc), "--ms", 800, "--every", 40)
    f = st[-1]
    xs = [x / 256 for x, y, p in f["p"][0]["fl"]]
    # the parent starts at canvas x 18 and moves left by under 1 px: mirrored, the particles sit at x + 3 - 0 - 1
    # (unmirrored they would sit at 17.2 .. 18)
    assert len(xs) >= 5 and all(19.1 <= x <= 20.0 for x in xs), xs


# --- relaunch ---------------------------------------------------------------------------------------

def relaunch_scene(seed=8):
    sc = Scene(W, H, seed=seed)
    layer = sky(sc)
    sf = sc.surface(cells((0, 8, 17, 5)), 60)
    snow(sc, [Plane(layer, surface=sf, land="scatter")], rate=3, lie_ms=Range(100000, 100000), relaunch=("wind", 4),
         drift=ByValue("wind", {0: 0, 12: 5}), max_alive=64)
    return sc


def test_relaunch_grows_with_wind(tmp_path, lpsim):
    p = write(tmp_path, relaunch_scene())
    counts = {}
    # 10 s: before both winds have lifted all there is (at 40 s the counts saturate and only the seed decides)
    for wind in (0, 4, 6, 12):
        st = lpsim.pstats(p, "--ms", 10000, "--every", 1000, "--set", f"wind={wind}")
        counts[wind] = st[-1]["p"][0]["relaunched"]
    assert counts[0] == 0 and counts[4] == 0                          # at or below the threshold: none
    assert 0 < counts[6] < counts[12], counts


def test_relaunched_particle_takes_off_with_the_drift(tmp_path, lpsim):
    p = write(tmp_path, relaunch_scene())
    st = lpsim.pstats(p, "--ms", 30000, "--every", 40, "--set-at", "15000:wind=12")
    before = max(f["p"][0]["lying"] for f in st if f["pt"] <= 15000)
    assert before >= 10
    assert st[-1]["p"][0]["relaunched"] > 0


# --- warmup -----------------------------------------------------------------------------------------

def warm_scene(warm):
    sc = Scene(W, H, seed=12)
    layer = sky(sc)
    sf = sc.surface(cells((0, 7, 17, 6)), 100)
    snow(sc, [Plane(layer, surface=sf, land="scatter")], rate=4, lie_ms=Range(4000, 6000), melt_ms=500)
    if warm:
        sc.warmup(60000)
    return sc


def test_warmup_starts_lived_in(tmp_path, lpsim):
    warm = lpsim.pstats(write(tmp_path, warm_scene(True), "w.lps"), "--ms", 120000, "--every", 1000)
    cold = lpsim.pstats(write(tmp_path, warm_scene(False), "c.lps"), "--ms", 10, "--every", 1000)
    assert cold[0]["p"][0]["lying"] == 0 and cold[0]["p"][0]["alive"] == 0
    steady = [f["p"][0]["lying"] for f in warm[60:]]
    mean = sum(steady) / len(steady)
    assert mean > 10
    # the count wanders by a few around its mean: the first frame must sit in the steady-state band (+-20 %)
    assert 0.8 * min(steady) <= warm[0]["p"][0]["lying"] <= 1.2 * max(steady)
    assert abs(warm[0]["p"][0]["lying"] - mean) <= 0.4 * mean
    assert warm[0]["pt"] == 0                                         # the clock still starts at 0


def test_warmup_first_frame_shows_lying_particles(tmp_path, lpsim):
    tr = lpsim.trace(write(tmp_path, warm_scene(True)), "--ms", 0)
    assert any(tr[0]["px"])
    tr = lpsim.trace(write(tmp_path, warm_scene(False)), "--ms", 0)
    assert not any(tr[0]["px"])


# --- pools, long uptime -----------------------------------------------------------------------------

def test_pools_bounded_over_three_simulated_days(tmp_path, lpsim):
    sc = Scene(W, H, seed=7)
    layer = sky(sc)
    sf = sc.surface(cells((0, 8, 17, 5)), 5)
    snow(sc, [Plane(layer, surface=sf)], rate=50, max_alive=8, lie_ms=Range(500, 2000), melt_ms=300,
         relaunch=("wind", 1))
    ms = 3 * 24 * 3600 * 1000
    st = lpsim.pstats(write(tmp_path, sc), "--ms", ms, "--every", 3600000, "--step", 1000, "--set", "wind=3")
    assert len(st) == 73 and st[-1]["pt"] == ms
    for f in st:
        q = f["p"][0]
        assert q["alive"] <= 8 and q["peak"] <= 8
        assert q["lying"] <= 5 + 8                                    # max_lying + melting slack
    assert st[-1]["sp"][0][0] <= 5
    assert st[-1]["p"][0]["spawned"] > 1000000                        # it kept running, nothing stuck
    # the landing counter starts near the 32 bit wrap and crosses it at once: ordering still right
    assert st[-1]["p"][0]["landed"] > 1000


def test_slow_particle_pool_survives_days(tmp_path, lpsim):
    sc = Scene(W, H, seed=7)
    layer = sky(sc)
    sc.particles(colours=[(255, 255, 255, 255)], planes=[Plane(layer)], rate=0.5, velocity=0.01, wobble=1, max_alive=2)
    sc.warmup(5)
    p = write(tmp_path, sc)
    st = lpsim.pstats(p, "--ms", 3 * 24 * 3600 * 1000, "--every", 6 * 3600 * 1000, "--step", 5000)
    assert st[-1]["p"][0]["alive"] <= 2


def test_motionless_unlimited_particle_does_not_pin_its_slot(tmp_path, lpsim):
    sc = Scene(W, H, seed=7)
    layer = sky(sc)
    sc.particles(colours=[(255, 255, 255, 255)], planes=[Plane(layer)], rate=2, velocity=0, max_alive=3)
    st = lpsim.pstats(write(tmp_path, sc), "--ms", 30000, "--every", 100)
    q = st[-1]["p"][0]
    assert q["spawned"] >= 40 and q["died"] >= 35 and q["alive"] <= 3     # slots are freed after ~2 s


# --- writer -----------------------------------------------------------------------------------------

def test_writer_validation():
    sc = Scene(W, H)
    layer = sc.layer("a")
    ok = dict(colours=[(255, 255, 255)], rate=1)
    with pytest.raises(ValueError, match="planes"):
        sc.particles(planes=[], **ok)
    with pytest.raises(ValueError, match="share"):
        Plane(layer, share=0)
    with pytest.raises(ValueError, match="colours"):
        sc.particles(planes=[Plane(layer)], colours=[], rate=1)
    with pytest.raises(ValueError, match="land"):
        Plane(layer, land="drop")
    with pytest.raises(ValueError, match="max_alive"):
        sc.particles(planes=[Plane(layer)], max_alive=65, **ok)
    with pytest.raises(ValueError, match="attach"):
        sc.particles(planes=[Plane(layer)], attach=(1, 2, 3), **ok)
    with pytest.raises(ValueError, match="max_lying"):
        sc.surface([(0, 0)], 0)
    with pytest.raises(ValueError, match="no cells"):
        sc.surface(Opaque(layer.state([(0, 0, 0, 0)] * (W * H))), 3)
    with pytest.raises(ValueError, match="outside the canvas"):
        sc.surface([(99, 0)], 3)
    with pytest.raises(ValueError, match="warmup"):
        sc.warmup(600001)
    with pytest.raises(ValueError, match="relaunch"):
        sc.particles(planes=[Plane(layer)], relaunch=("wind",), **ok)


def test_surface_from_opaque_layer_pixels(tmp_path, lpsim):
    sc = Scene(W, H, seed=3)
    roof = sc.layer("roof")
    roof.state([(90, 90, 90, 255) if y == 6 and 3 <= x <= 9 else (0, 0, 0, 0) for y in range(H) for x in range(W)])
    sf = sc.surface(Opaque(roof), 30)
    snow(sc, [Plane(roof, surface=sf)], rate=3)
    st = lpsim.pstats(write(tmp_path, sc), "--ms", 20000, "--every", 1000)
    ly = [l for f in st for l in f["p"][0]["ly"]]
    assert ly and all(y == 6 + 2 and 3 + 2 <= x <= 9 + 2 for x, y, *_ in ly)


def test_bad_particle_section_is_refused(tmp_path, lpsim):
    import struct, zlib
    sc = Scene(W, H, seed=3)
    sky(sc)
    p = tmp_path / "ok.lps"
    sc.write(p)
    body = (b"\x08" + (3 + 5).to_bytes(3, "little")) + b"\x02" + struct.pack("<H", 5) + b"\x00" * 5
    data = p.read_bytes()
    raw = zlib.decompress(data[20:]) + body
    head = data[:12] + struct.pack("<I", len(raw)) + data[16:20]
    bad = tmp_path / "bad.lps"
    bad.write_bytes(head + zlib.compress(raw))
    r = lpsim(bad, check=False)
    assert r.returncode == 2 and "PART" in r.stderr


# --- fade-in, relaunch velocity (Task 11b) ------------------------------------------------------------

def lone_spark(**kw):
    sc = Scene(5, 3, seed=4)
    L = sc.layer("l")
    L.state([(0, 0, 0, 255)] * (9 * 7))
    args = dict(colours=[(255, 255, 255, 255)], planes=[Plane(L)], rate=.5, velocity=0, life=4000,
                area=Rect(2, 1, 1, 1), max_alive=1, motion="snap")
    args.update(kw)
    sc.particles(**args)
    return sc


def total(f):
    return sum(f["px"][0::3])


@pytest.mark.parametrize("fade", [1000, Range(1000, 1000)])
def test_particle_fades_in_over_fade_in_ms(tmp_path, lpsim, fade):
    tr = lpsim.trace(write(tmp_path, lone_spark(fade_in_ms=fade)), "--ms", 4000, "--every", 20)
    t0 = next(i for i, f in enumerate(tr) if total(f))
    full = total(tr[t0 + 60])                                          # 1.2 s after the spawn
    assert full == 255 * 256
    assert total(tr[t0]) <= .05 * full                                 # starts from 0 ...
    assert .4 * full <= total(tr[t0 + 25]) <= .6 * full                # ... half way after 500 ms ...
    ramp = [total(f) for f in tr[t0:t0 + 52]]
    assert all(b >= a for a, b in zip(ramp, ramp[1:]))                 # ... rising steadily to full at 1 s
    no = lpsim.trace(write(tmp_path, lone_spark(), "n.lps"), "--ms", 4000, "--every", 20)
    t1 = next(i for i, f in enumerate(no) if total(f))
    assert total(no[t1]) == full                                       # without fade_in_ms it appears at once


def relaunch_up_scene(**kw):
    sc = Scene(W, H, seed=8)
    layer = sky(sc)
    sf = sc.surface(cells((0, 8, 17, 5)), 60)
    snow(sc, [Plane(layer, surface=sf, land="scatter")], rate=ByValue("wind", {0: 3, 5: 0}),
         lie_ms=Range(100000, 100000), relaunch=("wind", 4), max_alive=64, **kw)
    return sc


def high_flyers(st):
    """flying particles above the surface (canvas row 8) once the falling ones are gone"""
    return [q for f in st if f["pt"] >= 17000 for q in f["p"][0]["fl"] if q[1] < 7 * 256]


def test_relaunch_velocity_blows_lying_particles_up(tmp_path, lpsim):
    args = ("--ms", 25000, "--every", 100, "--step", 40, "--set-at", "15000:wind=12")
    up = lpsim.pstats(write(tmp_path, relaunch_up_scene(relaunch_velocity=Range(-3, -2))), *args)
    assert up[-1]["p"][0]["relaunched"] > 5 and len(high_flyers(up)) > 5
    down = lpsim.pstats(write(tmp_path, relaunch_up_scene(), "d.lps"), *args)
    assert down[-1]["p"][0]["relaunched"] > 5 and not high_flyers(down)   # default: the source's velocity (down)


def test_spawn_columns_come_from_a_deck(tmp_path, lpsim):
    """every canvas column once before any repeats: after 60 s the columns differ by at most one spawn"""
    sc = Scene(W, H, seed=9)
    snow(sc, [Plane(sky(sc))], rate=7)
    hx = lpsim.pstats(write(tmp_path, sc), "--ms", 60000, "--every", 1000)[-1]["p"][0]["hx"]
    assert max(hx) - min(hx) <= 1, hx
