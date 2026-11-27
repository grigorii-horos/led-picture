"""Task 12x: group minimums (`min`) and objects in up to two groups."""
import pytest

from scene import Scene, ByValue, Range, Pass, Still

W = [[[(255, 255, 255, 255)]]]
LONG = Range(100000, 100000)       # a pause far longer than every test run: only a minimum can spawn


def passer(sc, L, sp, group, pause=LONG, when=None, speed=1):
    return sc.obj(sp, L, Pass([(-3, 0), (11, 0)], speed=speed, dir="fwd", pause=pause), group=group, when=when,
                  max_alive=3)


def total(tr):
    return [sum(f["objs"]) for f in tr]


def run(lpsim, tmp_path, sc, *args, ms=20000, every=20):
    p = tmp_path / "g.lps"
    sc.write(p)
    return lpsim.trace(p, "--ms", ms, "--every", every, *args)


def test_no_min_no_spawn_with_long_pause(tmp_path, lpsim):
    sc = Scene(8, 1, seed=3)
    g = sc.group("g", max=3)
    passer(sc, sc.layer("a"), sc.sprite(W, 100), g)
    assert max(total(run(lpsim, tmp_path, sc, ms=5000))) == 0


def test_min_forces_spawn_one_per_step(tmp_path, lpsim):
    sc = Scene(8, 1, seed=3)
    g = sc.group("g", max=3, min=2)
    L, sp = sc.layer("a"), sc.sprite(W, 100)
    for _ in range(3):
        passer(sc, L, sp, g)
    t = total(run(lpsim, tmp_path, sc, ms=1000))
    assert max(t) == 2                                       # up to the minimum, not to the max
    assert max(b - a for a, b in zip(t, t[1:])) <= 1         # one per step
    assert t[-1] == 2 and t[0] < 2


def test_min_refills_when_one_leaves(tmp_path, lpsim):
    sc = Scene(8, 1, seed=3)
    g = sc.group("g", max=3, min=1)
    passer(sc, sc.layer("a"), sc.sprite(W, 100), g, speed=4)         # a crossing of 14 px at 4 px/s = 3.5 s
    t = total(run(lpsim, tmp_path, sc, ms=30000))
    assert max(t) == 1                                        # never more than the one
    assert not any(a == b == 0 for a, b in zip(t[2:], t[3:]))  # refilled by the next step after each crossing
    assert sum(1 for x in t if x == 0) < 20                   # (each of the ~8 crossings leaves a one-step gap)


def test_min_never_exceeds_max(tmp_path, lpsim):
    sc = Scene(8, 1, seed=3)
    g = sc.group("g", max=2, min=ByValue("n", {0: 5}))
    L, sp = sc.layer("a"), sc.sprite(W, 100)
    for _ in range(3):
        passer(sc, L, sp, g)
    assert max(total(run(lpsim, tmp_path, sc, ms=3000))) == 2


def test_min_by_value(tmp_path, lpsim):
    sc = Scene(8, 1, seed=3)
    g = sc.group("g", max=3, min=ByValue("n", {0: 1, 2: 2}))
    L, sp = sc.layer("a"), sc.sprite(W, 100)
    for _ in range(3):
        passer(sc, L, sp, g)
    p = tmp_path / "g.lps"
    sc.write(p)
    for n, want in ((0, 1), (2, 2)):
        t = total(lpsim.trace(p, "--ms", 2000, "--every", 20, "--set", f"n={n}"))
        assert t[-1] == want == max(t)


def test_min_only_members_whose_when_holds(tmp_path, lpsim):
    sc = Scene(8, 1, seed=3)
    g = sc.group("g", max=3, min=1)
    L, sp = sc.layer("a"), sc.sprite(W, 100)
    passer(sc, L, sp, g, when="n>0")                         # the only member: its `when` is false
    assert max(total(run(lpsim, tmp_path, sc, ms=3000))) == 0
    t = total(run(lpsim, tmp_path, sc, "--set", "n=1", ms=3000))
    assert t[-1] == 1


def test_min_zero_is_the_old_behaviour(tmp_path):
    a, b = Scene(8, 1, seed=3), Scene(8, 1, seed=3)
    for sc, kw in ((a, {}), (b, {"min": 0})):
        g = sc.group("g", max=2, **kw)
        passer(sc, sc.layer("a"), sc.sprite(W, 100), g, pause=Range(0, 300))
    pa, pb = tmp_path / "a.lps", tmp_path / "b.lps"
    a.write(pa)
    b.write(pb)
    assert pa.read_bytes() == pb.read_bytes()


# --- two groups ----------------------------------------------------------------------------------------

def two_group_scene(pause):
    sc = Scene(8, 1, seed=11)
    ga, gb = sc.group("a", max=2), sc.group("b", max=2)
    L, sp = sc.layer("a"), sc.sprite(W, 100)
    os_ = [passer(sc, L, sp, (ga, gb), pause, speed=8), passer(sc, L, sp, (ga, gb), pause, speed=8),
           passer(sc, L, sp, ga, pause, speed=8), passer(sc, L, sp, ga, pause, speed=8),
           passer(sc, L, sp, gb, pause, speed=8), passer(sc, L, sp, gb, pause, speed=8)]
    return sc, os_


def test_two_groups_respect_both_maxes(tmp_path, lpsim):
    sc, _ = two_group_scene(Range(0, 400))
    tr = run(lpsim, tmp_path, sc, ms=60000, every=100)
    # objects 0,1 are in both; 2,3 in a; 4,5 in b
    assert max(sum(f["objs"][:4]) for f in tr) == 2
    assert max(sum(f["objs"][:2]) + sum(f["objs"][4:]) for f in tr) == 2
    assert any(f["objs"][0] + f["objs"][1] for f in tr) and any(f["objs"][2] + f["objs"][3] for f in tr)


def test_two_groups_full_in_one_blocks(tmp_path, lpsim):
    sc = Scene(8, 1, seed=11)
    ga, gb = sc.group("a", max=1), sc.group("b", max=5)
    L, sp = sc.layer("a"), sc.sprite(W, 100)
    passer(sc, L, sp, ga, Range(0, 0), speed=0.5)            # takes the whole of a for a long crossing
    passer(sc, L, sp, (ga, gb), Range(0, 0))
    tr = run(lpsim, tmp_path, sc, ms=2000, every=50)
    assert all(f["objs"][1] == 0 for f in tr if f["objs"][0])


def test_min_of_either_group_triggers(tmp_path, lpsim):
    sc = Scene(8, 1, seed=3)
    ga, gb = sc.group("a", max=3), sc.group("b", max=3, min=1)
    passer(sc, sc.layer("a"), sc.sprite(W, 100), (ga, gb))
    assert total(run(lpsim, tmp_path, sc, ms=2000))[-1] == 1


def test_one_forced_spawn_serves_both_minimums(tmp_path, lpsim):
    sc = Scene(8, 1, seed=3)
    ga, gb = sc.group("a", max=3, min=1), sc.group("b", max=3, min=1)
    L, sp = sc.layer("a"), sc.sprite(W, 100)
    passer(sc, L, sp, (ga, gb))
    passer(sc, L, sp, gb)
    t = total(run(lpsim, tmp_path, sc, ms=2000))
    assert max(t) == 1                                      # the one object in both is enough for a and b


def test_group_tuple_validation(tmp_path):
    sc = Scene(8, 1, seed=3)
    ga, gb, gc = sc.group("a", 1), sc.group("b", 1), sc.group("c", 1)
    L, sp = sc.layer("a"), sc.sprite(W, 100)
    with pytest.raises(ValueError, match="two groups"):
        sc.obj(sp, L, Still((1, 0)), group=(ga, gb, gc))
    with pytest.raises(ValueError, match="twice"):
        sc.obj(sp, L, Still((1, 0)), group=(ga, ga))
    with pytest.raises(ValueError, match="group"):
        sc.obj(sp, L, Still((1, 0)), group="a")
    with pytest.raises(ValueError, match="min"):
        sc.group("d", max=1, min=-1)
    with pytest.raises(ValueError, match="min"):
        sc.group("e", max=1, min=2)


def test_old_file_without_min_still_loads(tmp_path, lpsim):
    """A group record without the min param (an old file) and an object without the second-group byte."""
    sc = Scene(8, 1, seed=3)
    g = sc.group("g", max=2)
    passer(sc, sc.layer("a"), sc.sprite(W, 100), g, Range(0, 300))
    p = tmp_path / "old.lps"
    sc.write(p)
    assert max(total(lpsim.trace(p, "--ms", 20000, "--every", 100))) == 2
