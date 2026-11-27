"""Task 13a: warmup runs in coarse steps (default 250 ms, `warmup(ms, step_ms)`): a 60 s warmup in 250 ms steps must land
in the same steady state as 40 ms steps (lying particles, passing objects), and the work of one step stays bounded."""
import pytest

from scene import Scene, Range, Plane, Pass, Hover

W, H = 13, 11
CW, CH = 17, 15
SEEDS = range(1, 13)


def write(tmp_path, sc, name="w.lps"):
    p = tmp_path / name
    sc.write(p)
    return p


def cells(*rects):
    return [(x - 2, y - 2) for (x0, y0, w, h) in rects for y in range(y0, y0 + h) for x in range(x0, x0 + w)]


def scene(step_ms=None, warm=60000):
    sc = Scene(W, H, seed=3)
    sky = sc.layer("sky")
    sky.state([(0, 0, 0, 255)] * (CW * CH))
    ground = sc.surface(cells((0, 7, 17, 6)), 100)
    sc.particles(colours=[(255, 255, 255, 255)], planes=[Plane(sky, surface=ground, land="scatter")], rate=12,
                 velocity=Range(10, 14), max_alive=64, lie_ms=Range(4000, 6000), melt_ms=500)
    dot = [[[(255, 255, 255, 255)]]]
    top = sc.layer("top")
    for _ in range(2):
        sc.obj(sc.sprite(dot, 100), top, Pass([(-3, 0), (20, 0)], speed=2, dir="fwd", pause=Range(500, 2500)),
               max_alive=3)
    sc.obj(sc.sprite(dot, 100), top, Hover([(2, 4), (8, 4), (5, 9)], speed=3, dwell=Range(300, 900), leave_chance=0),
           max_alive=1)
    if step_ms is None:
        sc.warmup(warm)
    else:
        sc.warmup(warm, step_ms=step_ms)
    return sc


def settled(tmp_path, lpsim, step_ms, name):
    """mean lying particles, mean live objects at the first frame, over several seeds"""
    p = write(tmp_path, scene(step_ms), name)
    lying, alive = [], []
    for seed in SEEDS:
        st = lpsim.pstats(p, "--ms", 0, "--seed", seed)
        lying.append(st[0]["p"][0]["lying"])
        tr = lpsim.trace(p, "--ms", 0, "--seed", seed)
        alive.append(sum(tr[0]["objs"]))
    return sum(lying) / len(lying), sum(alive) / len(alive)


def test_writer_step_arg(tmp_path):
    sc = Scene(W, H, seed=1)
    with pytest.raises(ValueError, match="step"):
        sc.warmup(1000, step_ms=0)
    with pytest.raises(ValueError, match="step"):
        sc.warmup(1000, step_ms=100000)
    sc.warmup(1000, step_ms=100)
    assert sc.warmup_step_ms == 100
    sc.warmup(1000)
    assert sc.warmup_step_ms == 250                                 # the default


def test_coarse_warmup_lands_in_the_fine_steady_state(tmp_path, lpsim):
    fine_ly, fine_ob = settled(tmp_path, lpsim, 40, "fine.lps")
    coarse_ly, coarse_ob = settled(tmp_path, lpsim, 250, "coarse.lps")
    dflt_ly, dflt_ob = settled(tmp_path, lpsim, None, "dflt.lps")
    assert fine_ly > 20 and fine_ob > 1
    assert abs(coarse_ly - fine_ly) <= 0.2 * fine_ly, (coarse_ly, fine_ly)
    assert abs(coarse_ob - fine_ob) <= 0.5, (coarse_ob, fine_ob)
    assert (dflt_ly, dflt_ob) == (coarse_ly, coarse_ob)             # 250 is the default


def test_coarse_warmup_spreads_particles_over_the_step(tmp_path, lpsim):
    """12 per second in 250 ms steps = 3 spawns per step: they must not all sit on one row (spawned with the step's
    start); with the lead each one is advanced by its own share of the step"""
    sc = Scene(W, H, seed=3)
    sky = sc.layer("sky")
    sky.state([(0, 0, 0, 255)] * (CW * CH))
    sc.particles(colours=[(255, 255, 255, 255)], planes=[Plane(sky)], rate=40, velocity=10, max_alive=64, life=0)
    sc.warmup(1000, step_ms=1000)
    st = lpsim.pstats(write(tmp_path, sc), "--ms", 0)
    ys = sorted(set(y // 256 for x, y, pl in st[0]["p"][0]["fl"]))
    assert len(st[0]["p"][0]["fl"]) >= 20
    assert len(ys) >= 6, ys                                          # one step of 1 s: spread over ~10 rows


def test_step_work_is_bounded(tmp_path, lpsim):
    """one 10 minute step on a fast source: spawns per step are capped by the pool, not by rate * dt"""
    sc = Scene(W, H, seed=3)
    sky = sc.layer("sky")
    sky.state([(0, 0, 0, 255)] * (CW * CH))
    ground = sc.surface(cells((0, 12, 17, 2)), 8)
    sc.particles(colours=[(255, 255, 255, 255)], planes=[Plane(sky, surface=ground)], rate=500, velocity=30,
                 max_alive=8, lie_ms=Range(500, 900), melt_ms=100)
    sc.warmup(600000, step_ms=2000)
    st = lpsim.pstats(write(tmp_path, sc), "--ms", 0)
    q = st[0]["p"][0]
    steps = 600000 // 2000
    assert q["spawned"] <= steps * 8            # one pool refill per step at most, whatever rate * dt says
    assert q["alive"] <= 8 and q["lying"] <= 8 + 8


def test_scen_step_record_is_understood(tmp_path, lpsim):
    sc = scene(125, warm=5000)
    tr = lpsim.trace(write(tmp_path, sc), "--ms", 0)
    assert tr[0]["warnings"] == 0                                    # SCEN kind 2 is a known record


def test_event_and_fades_survive_a_long_step(tmp_path, lpsim):
    """a 250 ms step walks an event through rise / hold / fall like 40 ms steps do (several phases in one step)"""
    sc = Scene(W, H, seed=3)
    sc.layer("sky").state([(0, 0, 0, 255)] * (CW * CH))
    sc.var("gust", 0)
    sc.event(every_ms=3000, var="gust", to=4, rise_ms=100, hold=150, fall_ms=100)     # all three inside one step
    p = write(tmp_path, sc)
    runs = {}
    for step in (40, 250, 1000):
        tr = lpsim.trace(p, "--ms", 30000, "--every", 250, "--step", step)
        runs[step] = [f["vars"][0] for f in tr]
    for step in (250, 1000):
        assert 0 == min(runs[step]) <= max(runs[step]) <= 4 * 256
    # it fires about every 3 s in each run: the same number of distinct high stretches within one step of slack
    highs = {s: sum(1 for a, b in zip(r, r[1:]) if a == 0 and b > 0) for s, r in runs.items()}
    assert abs(highs[250] - highs[40]) <= 1 and highs[250] >= 8
