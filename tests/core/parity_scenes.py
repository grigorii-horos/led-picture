"""Scenes of every kind the core knows (static, values + states, modifiers, objects, particles, events, clips),
built with tools/lib/scene.py; shared by the wasm parity test and the emulator headless probe."""
from scene import Scene, ByValue, ByVar, Range, Rect, Plane, Still, Pass

W, H = 13, 11
CW, CH = W + 4, H + 4
RED, BLUE, WHITE = (255, 0, 0, 255), (0, 0, 255, 255), (255, 255, 255, 255)
CLEAR = (0, 0, 0, 0)


def _grad(w, h):
    return [(x * 255 // max(1, w - 1), y * 255 // max(1, h - 1), 90, 255) for y in range(h) for x in range(w)]


def static():
    sc = Scene(W, H, seed=3)
    sc.layer("bg").state(_grad(CW, CH))
    sc.layer("dots", z=5).state([WHITE if (i % 7 == 0) else CLEAR for i in range(CW * CH)])
    return sc


def values():
    sc = Scene(W, H, seed=4)
    L = sc.layer("map")
    L.state([RED] * (CW * CH), when="season=summer", fade_ms=500)
    L.state([BLUE] * (CW * CH), when="season=winter", fade_ms=500)
    sc.layer("moon", z=3, when="time=night", fade_ms=400).state([(200, 200, 90, 255) if i % 5 == 0 else CLEAR for i in range(CW * CH)])
    sc.tint((0, 0, 40, 120), when="time=night", z=2, fade_ms=600)
    sc.brightness(ByValue("time", {"day": 1, "night": -2}))
    return sc


VALUES_SETS = ["--set", "season=summer", "--set", "time=day", "--set-at", "2000:season=winter", "--set-at", "4000:time=night"]


def modifiers():
    sc = Scene(W, H, seed=5)
    L = sc.layer("l")
    L.state([(80, 60, 20, 255)] * (CW * CH))
    px = [(x, y) for y in range(2, 6) for x in range(2, 8)]
    L.flicker(px, strength=0.5)
    L.blink([(9, 8), (10, 8)], on_ms=300, off_ms=200, jitter=0.2)
    L.wave(Rect(0, 0, W, H), "right", speed=4, width=3, strength=0.5)
    L.sway([(x, 9) for x in range(1, 11)], 1, 900)
    L.glow([(6, 5)], radius=2, strength=0.4)
    return sc


def objects():
    sc = Scene(W, H, seed=6)
    sc.layer("bg").state([(0, 0, 30, 255)] * (CW * CH))
    top = sc.layer("fx", z=4)
    sp = sc.sprite([[[WHITE, RED]]], 100)
    sc.obj(sp, top, Pass([(-3, 3), (W + 3, 3)], speed=2, dir="fwd", pause=Range(0, 500)))
    sc.obj(sc.sprite([[[BLUE]]], 100), top, Still((6, 8)), motion="snap")
    return sc


def groups():
    """Group minimum (by value) and objects in two groups."""
    sc = Scene(W, H, seed=8)
    sc.layer("bg").state([(0, 0, 30, 255)] * (CW * CH))
    top = sc.layer("fx", z=4)
    ga, gb = sc.group("a", 2, min=ByValue("n", {0: 1, 2: 2})), sc.group("b", 2)
    sp = sc.sprite([[[WHITE, RED]]], 100)
    for g in ((ga, gb), ga, gb):
        sc.obj(sp, top, Pass([(-3, 3), (W + 3, 3)], speed=3, dir="fwd", pause=Range(2000, 9000)), group=g, max_alive=2)
    return sc


def particles():
    sc = Scene(W, H, seed=7)
    sc.layer("sky").state([(0, 0, 10, 255)] * (CW * CH))
    top = sc.layer("snow", z=3)
    sc.particles([(255, 255, 255, 255)], [Plane(top)], rate=20, velocity=Range(10, 14), max_alive=64)
    return sc


def events():
    sc = Scene(W, H, seed=8)
    sc.var("flash", 0)
    sc.event(every_ms=1500, var="flash", to=1, rise_ms=100, hold=200, fall_ms=100)
    sc.layer("bg").state([(20, 20, 40, 255)] * (CW * CH))
    sc.brightness(ByVar("flash", scale=2))
    return sc


def clips():
    sc = Scene(W, H, seed=9)
    sc.layer("bg").state([(0, 0, 20, 255)] * (CW * CH))
    top = sc.layer("fx", z=2)
    frames = [[RED if (x + y) % 3 == k else CLEAR for y in range(H) for x in range(W)] for k in range(3)]
    sc.clip(frames, 100, top, "show=yes", loop=True)
    return sc


def var_conds():
    """Task 11b: conditions on a variable (layer, object, particles), Pass speed at spawn, particle fade-in, relaunch
    velocity"""
    sc = Scene(W, H, seed=10)
    sc.var("gust", 0)
    sc.event(every_ms=Range(1500, 2500), var="gust", to=8, rise_ms=300, hold=Range(400, 900), fall_ms=500)
    sc.layer("bg").state([(10, 10, 30, 255)] * (CW * CH))
    sc.layer("veil", z=1, when="gust>4", fade_ms=200).state([(40, 0, 0, 120)] * (CW * CH))
    top = sc.layer("top", z=2)
    sc.obj(sc.sprite([[[WHITE, (255, 255, 255, 120)]]], 100), top,
           Pass([(-3, 4), (W + 1, 4)], speed=ByVar("gust", offset=2), dir="fwd", pause=Range(100, 600), speed_at="spawn"),
           when="gust>2", fade_ms=300)
    ground = sc.surface([(x, y) for x in range(W) for y in (9, 10)], 20)
    sc.particles([(255, 160, 200, 255)], [Plane(top, surface=ground, land="scatter")], rate=4, velocity=Range(2, 4),
                 drift=ByVar("gust", scale=1.5), fade_in_ms=Range(200, 600), relaunch=("gust", 3),
                 relaunch_velocity=Range(-3, -1), lie_ms=Range(3000, 6000), max_alive=24, when="!gust>=6")
    return sc


def sheets():
    """Layer sheets: a wide strip scrolling sideways (dx by a variable) with a flicker, a Pass on it, horizontal
    particles landing on a sheet-sized surface, a vertical sway, a fractional dy + dx on a small sheet with a clip"""
    sc = Scene(W, H, seed=11)
    sc.var("scroll", 0)
    sc.event(every_ms=3000, var="scroll", to=20, rise_ms=2500, hold=500, fall_ms=2500)
    sc.layer("bg").state([(0, 0, 25, 255)] * (CW * CH))
    SW = 40
    strip = sc.layer("strip", z=1, size=(SW, CH), at=(-2, -2), dx=ByVar("scroll", scale=-1))
    strip.state([((x * 6) % 255, 80, 40, 255) if y > CH - 5 else CLEAR for y in range(CH) for x in range(SW)])
    strip.flicker([(x, H - 1) for x in range(0, SW - 4, 3)], strength=0.6)
    strip.sway([(x, H - 2) for x in range(1, SW - 4, 4)], 1, 1200, axis="y")
    sc.obj(sc.sprite([[[WHITE, RED]]], 100), strip, Pass([(-4, 2), (SW, 3)], speed=4, dir="any", pause=Range(0, 800),
                                                          flip_y=True))
    wall = sc.surface(Rect(30, 0, 2, H), 30, layer=strip)
    sc.particles([(200, 220, 255, 255)], [Plane(strip, surface=wall)], rate=6, velocity=Range(4, 8), axis="x",
                 drift=0.3, wobble=0.5, lie_ms=Range(2000, 4000), max_alive=24)
    tile = sc.layer("tile", z=2, size=(5, 4), at=(3, 3), dx=ByVar("scroll", scale=0.1), dy=0.5)
    tile.state([(250, 200, 0, 200)] * 20)
    sc.clip([[(0, 255, 0, 255) if i == k else CLEAR for i in range(20)] for k in range(4)], 150, tile, loop=True)
    return sc


# name -> (builder, extra lpsim/runner args)
SCENES = {
    "static": (static, []),
    "values": (values, VALUES_SETS),
    "modifiers": (modifiers, []),
    "objects": (objects, []),
    "groups": (groups, ["--set", "n=0", "--set-at", "3000:n=2"]),
    "particles": (particles, []),
    "events": (events, []),
    "var_conds": (var_conds, []),
    "sheets": (sheets, []),
    "clips": (clips, ["--set", "show=no", "--set-at", "1000:show=yes", "--set-at", "3000:show=no", "--set-at", "5000:show=yes"]),
}
