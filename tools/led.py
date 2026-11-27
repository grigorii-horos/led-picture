#!/usr/bin/env python3
"""led.py - uploads scenes (.lps, LPS2: docs/format.md, built by tools/scenes.py) to an LED picture's
library over its HTTP API (or over Home Assistant), then plays them; also plays, deletes, lists.
Old .led animations: terminal / GIF preview only (the board plays .lps since scene format v2).
The board: --host HOST, or --profile PROFILE.json (its address and token)."""

import argparse
import json
import math
import os
import re
import struct
import sys
import time
import urllib.request
import zlib
from pathlib import Path

W, H, N = 13, 11, 143     # the grid of the file being parsed (@size, default 13x11)


def set_size(w, h):
    global W, H, N
    W, H, N = w, h, w * h


def lps_size(data):
    """(w, h) from a scene file's LPS2 header (docs/format.md); ValueError if it is not one"""
    if len(data) < 20 or data[:4] != b"LPS2":
        raise ValueError("not an LPS2 scene (build it with tools/scenes.py)")
    version = struct.unpack_from("<H", data, 4)[0]
    if version != 2:
        raise ValueError(f"LPS2 version {version}, the board reads 2")
    return data[6], data[7]


def blob_size(blob):
    """(w, h) from a compiled blob's header"""
    return blob[14], blob[15]   # <IHBBBBHBB then w, h (were padding before LD16)

ANIM_MAGIC = 0x3631444C  # "LD16": + grid size in the header; LD15: @level (brightness steps by values); LD14: @begin; up to 12 layers; layer variants; values key=value / numbers (when / z / speed), clips with fade and 4 wobbles; segments, overlays, sprites + clips, counters, front planes (sync layers); RGBA frames as differences + zlib (player.h)
CLIP_PTS, CLIP_WOB = 8, 4
MAX_NEXT, MAX_VAR, MAX_OV, MAX_SEG, MAX_CNT = 16, 4, 32, 128, 8   # segments: uint8_t in player.h (was 64, raised 2026-11-21)
COND_OR, MAX_FLAGS, FLAG_LEN, MAX_CNT_REC, MAX_LEVEL = 4, 32, 32, 16, 4
MAX_LAYERS = 12


def take_opt(args, key, n=1):
    """remove "key v.." from args, return v (or a tuple for n > 1); None if absent"""
    if key not in args:
        return None
    k_ = args.index(key)
    v = args[k_ + 1:k_ + 1 + n]
    del args[k_:k_ + 1 + n]
    return v[0] if n == 1 else tuple(v)


LIT_RE = re.compile(r"[A-Za-z_][\w-]*(?:=[\w.-]+(?:\|[\w.-]+)*|(?:<=|>=|<|>)-?\d+(?:\.\d+)?)?")


def parse_when(expr, no):
    """'season=winter|autumn+!time=night,wind>8' -> [([true literals], [false literals]), ...]
    (',' = or, '+' = and, '!' = not; a literal: key (= key=true), key=a|b, key<n, key>n,
    key<=n, key>=n), up to 4 alternatives"""
    alts = []
    for term in expr.split(","):
        st, cl = [], []
        for lit in term.split("+"):
            lit = lit.strip()
            neg = lit.startswith("!")
            nm = lit[1:] if neg else lit
            if not LIT_RE.fullmatch(nm) or len(nm) >= FLAG_LEN:
                raise ValueError(f"line {no}: when - '{lit}': key, key=a|b or key<number (up to {FLAG_LEN - 1} characters)")
            (cl if neg else st).append(nm)
        alts.append((st, cl))
    if len(alts) > COND_OR:
        raise ValueError(f"line {no}: when - no more than {COND_OR} comma-separated alternatives")
    return alts   # "only" may name the first 32 segments
CHUNK_INTS = 4000         # 12 KB per upload_data call
PIX_CAP = 6 * 1024 * 1024  # = PIX_CAP in player.h: PSRAM for unpacked frames (~11000 frames)
# frames go into each other only by mixing (fade N ms, 0 = at once): cut / dip / wipe / slide /
# dissolve were dropped 2026-11-21 (owner: a short list we really use; nothing used them)
TRANS = {"fade": 0}
EASE = {"linear": 0, "smooth": 2}     # smooth = Catmull-Rom across 4 frames (was "spline")
PLAY = {"loop": 0, "once": 1, "pingpong": 2, "loop-from": 3}

SHORT_HELP = """Usage: led.py [OPTIONS] FILE.lps        upload a scene and play it
       led.py -n|--gif OUT.gif FILE.led          preview an old .led animation
       led.py --play NAME | --delete NAME | --list   (with --host / --profile)

Options:
      --host HOST       The picture's address (IP or name[:port])
      --profile FILE    Device profile: the address (network.static_ip, else NAME.local) and token
      --ha [NODE]       Through Home Assistant instead (HOME_ASSISTANT_URL / _KEY; node: led_picture)
  -b, --brightness PCT  Also set the brightness, 1-100 % (--ha only)
  -n, --dry-run         Only check (.lps) / preview in the terminal (.led), send nothing
      --gif OUT.gif     Save a GIF preview
      --name NAME       Name in the library (default: the file name)
      --play NAME       Play an animation from the library
      --delete NAME     Delete from the library
      --list            What the library holds
  -H, --help-full       Full help: the .led format
  -h, --help            This help
"""
FULL_HELP = """
FILE.lps is a scene (LPS2, docs/format.md, built by tools/scenes.py). It is uploaded to the
library on the board (name = file name without the extension) and switched on at once. The
library lives on the board; no computer is needed to show it.

FILE.led is an old animation: only previewed here (-n, --gif); the format below.

The .led format (plain text):
  # comment
  @hold 300            how long a frame is shown, ms                [0]
  @fade 400            transition time INTO a frame, ms (0 = cut)   [400]
  @ease smooth         linear | smooth (smooth across 4 frames)     [linear]
  @play loop           loop | once | pingpong | loop-from N         [loop]
  @bri 0               default brightness shift of frames, levels ±8 [0]
  @event 9-12 every 10-40   frames 9-12 (from 1) are an event: an opaque
                       overlay once every 10-40 s (like @overlay without transparency)
  @segment calm 1-300 next calm:3 gust:1   a base segment (frames from 1) and where
                       to go next with weights; without next it repeats; next - = stop
  @start calm          which segment to start with (in its own layer) [first]
  @layer balloon       the segments that follow belong to a separate layer: a sprite with
                       transparency over the base, running all the time on its own segment graph
                       (up to 7 layers; transitions only inside a layer)
  @overlay birds 301-340:2,341-380 every 15-40 group sky only calm
                       an overlay on top of the base: frame variants with weights (the same
                       variant never plays twice in a row), its own random interval,
                       a group (one active overlay per group), the segments
                       in which it may start. It appears and disappears
                       with the fade of its first frame; the base keeps running meanwhile
  @sprite gull 3x2 : 0,2:281e3c 4:281e3c | 3-5:281e3c
                       a WxH sprite, phases separated by "|", places inside the sprite (0 = its top left)
  @clip gull-lr gull path 0:-3,2 6s:5,1 12s:16,2 wobble y 0.4 3s phases 300ms snap
                       a sprite along a path (time:x,y of the top left corner, up to 8 points), ease inout,
                       wobble x|y AMPL PERIOD [PHASE] (up to 4), phases MS, fade IN OUT, snap, flip,
                       trail (with snap: where the sprite stood before the step, a trail at 1/3 colour fades in
                       min(200 ms, 60 % of the step));
                       in a segment: @segment lr clip gull-lr; in an overlay: variant gull-lr:2
  @counter birds min 1 max 3
                       how many tagged objects are on screen at once: @segment ... count
                       birds,all / @overlay ... count birds; the board adjusts the random choice
                       (does not take a flight above max; below min it takes the needed one and
                       cuts a long pause short). min is not more than the number of layers with such flights
  @begin 0-100%        where to start the starting segment of its layer (before the first @layer: the base):
                       at random within A-B % of its length, or frames A-B (1 = first frame of the segment);
                       without the tag: base and layers anywhere, a flight instead of a pause 10-60 %
  @level +1 when time=day
                       brightness shift of the whole scene in scale steps (up to 4 lines, the shifts of all
                       conditions that hold add up; it changes one step per 0.3 s).
                       Scale: 1/8 (shifts only), 1/4, 1/2, 3/4 of level 1, levels 1...27
                       (the HA slider has 30 steps), 28...31 (shifts only); at the edge it
                       goes no further. bri of overlay frames (lightning) is also a shift of the whole
                       picture in steps, without compensating the rest
  @layer front sync 601
                       foreground of the base: a layer without its own segments, it shows frame
                       (base frame + 600) always together with the base. Depth is the order
                       of layers: base (sky), clouds, front (trees, houses), birds
  hold 800±300 fade 200 bri +3 : 0-12:1f70f1 40:ff0000 41:00ff0080
                       a whole frame on one line: before the colon, how to show it (empty =
                       @defaults; hold, fade, bri), after it, pixels "places:colour":
                       1-12,20,24:RRGGBB or ...:RRGGBBAA (AA = opacity); N 0 is
                       top left, row by row, 142 is bottom right; pixels not named
                       have no colour (in the base the LED is off, in a layer what is below shows through)
  hold 300 +: 40:ffd040 41:-
                       "+:" = only the changes from the line above; N:- removes the colour

  Values are linear: ff = full channel current, 80 = half, 00 = off.
  bri is a shift of the 5-bit level (32 levels) from the HA brightness, result 1-31.
  Switching animations: the last frame of the old one fades out over 1.5 s, the new one is already running and fades in
                       (a blend, no dip to black; only the new one runs)
  Legacy: @ms N = "@hold 0 @fade N"; @fade off = "@fade 0"; @ease spline = "@ease smooth".

Needs: python3 (Pillow only for --gif); HOME_ASSISTANT_URL, HOME_ASSISTANT_KEY.

Examples:
  led.py ~/Sync/Configs/Things/led-picture/favorites/tree-wind.led
  led.py --list
  led.py --play tree-storm
  led.py --gif /tmp/storm.gif images/tree-storm.led"""


def die(msg, code=1):
    print(f"❌ {msg}", file=sys.stderr)
    sys.exit(code)


# ------------------------------------------------------------------ parsing

def parse_ms(tok):
    m = re.fullmatch(r"(\d+)(?:±(\d+)|\+-(\d+))?", tok)
    if not m:
        raise ValueError(f"not a time: {tok}")
    return int(m.group(1)), int(m.group(2) or m.group(3) or 0)


def parse_props(tokens, props, where):
    i = 0
    while i < len(tokens):
        t = tokens[i]
        if t in ("hold", "fade", "bri") and i + 1 < len(tokens):
            v = tokens[i + 1]
            if t == "hold":
                props["hold"], props["jitter"] = parse_ms(v)
            elif t == "fade":
                props["fade"] = parse_ms(v)[0]
            else:
                props["bri"] = int(v)
                if not -8 <= props["bri"] <= 8:
                    raise ValueError(f"{where}: bri outside ±8")
            i += 2
            continue
        if t == "cut":
            raise ValueError(f"{where}: 'cut' was removed - write 'fade 0'")
        raise ValueError(f"{where}: unclear '{t}'")
        i += 1


def places(spec, n, no):
    """'0-12,20,24' -> [0..12, 20, 24], all < n"""
    out = []
    for part in spec.split(","):
        r = re.fullmatch(r"(\d+)(?:-(\d+))?", part)
        a_, b_ = (int(r.group(1)), int(r.group(2) or r.group(1))) if r else (0, -1)
        if not r or not (0 <= a_ <= b_ < n):
            raise ValueError(f"line {no}: places '{spec}' - numbers 0-{n - 1}")
        out += range(a_, b_ + 1)
    return out


def parse_sprite(text, meta, no):
    """@sprite NAME WxH : places:colour ... | places:colour ...  (phases split by '|';
    places numbered inside the sprite: 0 = its top-left, row by row)"""
    m = re.fullmatch(r"([\w-]+)\s+(\d+)x(\d+)\s*:(.*)", text)
    if not m:
        raise ValueError(f"line {no}: @sprite NAME WxH : places:colour ... | ...")
    w, h = int(m.group(2)), int(m.group(3))
    if not (1 <= w <= 32 and 1 <= h <= 64):
        raise ValueError(f"line {no}: sprite no larger than 32 x 64")
    phases = []
    for ph in m.group(4).split("|"):
        px = [(0, 0, 0, 0)] * (w * h)
        for tok in ph.split():
            t = re.fullmatch(r"([\d,-]+):([0-9a-fA-F]{6})([0-9a-fA-F]{2})?", tok)
            if not t:
                raise ValueError(f"line {no}: '{tok}' - places:RRGGBB[AA]")
            v = int(t.group(2), 16)
            a = int(t.group(3), 16) if t.group(3) else 255
            for i in places(t.group(1), w * h, no):
                px[i] = ((v >> 16) & 255, (v >> 8) & 255, v & 255, a)
        phases.append(px)
    if len(phases) > 255:
        raise ValueError(f"line {no}: a sprite has no more than 255 phases")
    meta["sprites"][m.group(1)] = {"w": w, "h": h, "phases": phases}


def ms_of(tok, no):
    m = re.fullmatch(r"(\d+(?:\.\d+)?)(ms|s)?", tok)
    if not m:
        raise ValueError(f"line {no}: time '{tok}' - 300ms, 2.5s or ms as a number")
    return int(round(float(m.group(1)) * (1000 if m.group(2) == "s" else 1)))


def parse_clip(args, meta, no):
    """@clip NAME SPRITE path T:X,Y T:X,Y ... [ease inout] [wobble x|y AMP PERIOD [PHASE]]
    [phases MS] [snap] [flip] - the sprite moved along a path (top-left corner,
    fractions allowed), straight between the points; wobbles = sine on top; snap = whole
    pixels, else spread over the neighbours; flip = mirrored."""
    if len(args) < 4 or args[2] != "path":
        raise ValueError(f"line {no}: @clip NAME SPRITE path T:X,Y ...")
    c = {"name": args[0], "sprite": args[1], "pts": [], "inout": False, "wob": [], "phase_ms": 0,
         "snap": False, "flip": False, "trail": False, "fade": (0, 0)}
    i = 3
    while i < len(args) and ":" in args[i] and "," in args[i]:
        t, xy = args[i].split(":")
        x, y = xy.split(",")
        c["pts"].append((ms_of(t, no), float(x), float(y)))
        i += 1
    while i < len(args):
        k = args[i]
        if k == "ease":
            c["inout"] = args[i + 1] == "inout"
            i += 2
        elif k == "wobble":
            axis, amp, per = args[i + 1], float(args[i + 2]), ms_of(args[i + 3], no)
            ph = 0.0
            i += 4
            if i < len(args) and re.fullmatch(r"\d*\.\d+|0|1", args[i]):
                ph = float(args[i])
                i += 1
            c["wob"].append((1 if axis == "y" else 0, amp, per, ph))
        elif k == "phases":
            c["phase_ms"] = ms_of(args[i + 1], no)
            i += 2
        elif k == "fade":                                    # fade IN OUT (ms or 2s)
            c["fade"] = (ms_of(args[i + 1], no), ms_of(args[i + 2], no))
            i += 3
        elif k in ("snap", "flip", "trail"):              # trail: a fading 1/3 trace where it stood (with snap)
            c[k] = True
            i += 1
        elif k == "mask":
            raise ValueError(f"line {no}: @clip: masks no longer exist - depth is the order of layers (@layer ... sync)")
        else:
            raise ValueError(f"line {no}: @clip: unclear '{k}'")
    if not 1 <= len(c["pts"]) <= CLIP_PTS or len(c["wob"]) > CLIP_WOB:
        raise ValueError(f"line {no}: @clip: path points 1-{CLIP_PTS}, wobble up to {CLIP_WOB}")
    meta["clips"][c["name"]] = c


def parse_led(path):
    d = {"hold": 0, "jitter": 0, "fade": 400, "trans": "fade", "bri": 0}
    meta = {"ease": "linear", "play": "loop", "loop_from": 0, "events": []}
    meta.update({"segments": [], "start": None, "overlays": [], "alpha": [], "layers": ["base"], "starts": {},
                 "sprites": {}, "clips": {}})
    frames, props_list = [], []
    lines = Path(path).read_text().splitlines()
    set_size(13, 11)
    meta["w"], meta["h"] = W, H

    def add_frame(props_txt, spec, no):
        """A frame is one line (owner 2026-11-18):
          "[props] : PIXELS"   the whole frame; unlisted pixels have no colour
          "[props] +: PIXELS"  only changes from the line above; "N:-" takes the colour away
        props = how to show it (hold 300±100 fade 200 bri +2; empty = @defaults);
        PIXELS = "1-12,20,24:RRGGBB[AA]" - places (numbers, runs) of one colour (AA =
        opacity), "...:-" = no colour; N 0 =
        top-left, row-major, 142 = bottom-right. No colour = an LED off in the base, the
        layer below showing through in a layer."""
        diff = props_txt.rstrip().endswith("+")
        if diff:
            props_txt = props_txt.rstrip()[:-1]
            if not frames:
                raise ValueError(f"line {no}: '+:' in the first frame - nothing to count from")
        props = {}
        parse_props(props_txt.split(), props, f"line {no}")
        if diff:
            rgb = list(frames[-1])
            al = list(meta["alpha"][-1] or [255] * N)
        else:
            rgb, al = [0] * N, [0] * N
        for tok in spec.split():
            m = re.fullmatch(r"([\d,-]+):(?:([0-9a-fA-F]{6})([0-9a-fA-F]{2})?|(-))", tok)
            idx = []
            for part in (m.group(1).split(",") if m else ["x"]):
                r = re.fullmatch(r"(\d+)(?:-(\d+))?", part)
                a_, b_ = (int(r.group(1)), int(r.group(2) or r.group(1))) if r else (0, -1)
                if not r or not (0 <= a_ <= b_ < N):
                    raise ValueError(f"line {no}: '{tok}' - expected 1-12,20,24:RRGGBB[AA] or ...:-, numbers 0-{N - 1}")
                idx += range(a_, b_ + 1)
            for i in idx:
                if m.group(4):
                    rgb[i], al[i] = 0, 0
                else:
                    rgb[i], al[i] = int(m.group(2), 16), int(m.group(3), 16) if m.group(3) else 255
        frames.append(rgb)
        meta["alpha"].append(None if all(a == 255 for a in al) else al)
        props_list.append(props or None)

    for no, raw in enumerate(lines, 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("@"):
            parts = line[1:].split()
            key, args = parts[0], parts[1:]
            if key == "size":                  # @size WxH: the grid this file is drawn for
                m_ = re.fullmatch(r"(\d+)x(\d+)", args[0] if args else "")
                if not m_ or not (1 <= int(m_.group(1)) <= 255 and 1 <= int(m_.group(2)) <= 255):
                    raise ValueError(f"line {no}: @size WxH, e.g. @size 16x16")
                if frames:
                    raise ValueError(f"line {no}: @size must come before the first frame")
                set_size(int(m_.group(1)), int(m_.group(2)))
                meta["w"], meta["h"] = W, H
            elif key == "ms":
                d["hold"], d["fade"] = 0, int(args[0])
            elif key == "hold":
                d["hold"], d["jitter"] = parse_ms(args[0])
            elif key == "fade":
                d["fade"] = 0 if args[0] == "off" else parse_ms(args[0])[0]
            elif key == "transition":
                raise ValueError(f"line {no}: @transition was removed - frames blend (fade N, 0 = cut)")
            elif key == "ease":
                if args[0] == "spline":
                    args[0] = "smooth"                      # old name
                if args[0] not in EASE:
                    raise ValueError(f"line {no}: ease '{args[0]}' (linear | smooth)")
                meta["ease"] = args[0]
            elif key == "play":
                if args[0] not in PLAY:
                    raise ValueError(f"line {no}: play '{args[0]}'")
                meta["play"] = args[0]
                if args[0] == "loop-from":
                    meta["loop_from"] = int(args[1]) - 1
            elif key == "bri":
                d["bri"] = int(args[0])
            elif key == "event":
                m = re.fullmatch(r"(\d+)-(\d+)\s+every\s+(\d+)-(\d+)s?", " ".join(args))
                if not m:
                    raise ValueError(f"line {no}: @event A-B every MIN-MAX")
                a, b, lo, hi = map(int, m.groups())
                meta["events"].append((a - 1, b - 1, lo, hi))
            elif key == "segment":
                cnt = []
                if "count" in args:                            # @segment … count birds,all [next …]
                    k_ = args.index("count")
                    cnt = args[k_ + 1].split(",")
                    args = args[:k_] + args[k_ + 2:]
                args = list(args)
                w_ = take_opt(args, "when")
                seg_when = parse_when(w_, no) if w_ else []
                m = re.fullmatch(r"([\w-]+)\s+(?:(\d+)-(\d+)|clip\s+([\w-]+))(?:\s+next\s+(.+))?", " ".join(args))
                if not m:
                    raise ValueError(f"line {no}: @segment NAME A-B|clip CLIP [next NAME[:WEIGHT] ...]")
                nxt = None
                if m.group(5):
                    nxt = [] if m.group(5).strip() == "-" else \
                        [(t.split(":")[0], int(t.split(":")[1]) if ":" in t else 1) for t in m.group(5).split()]
                seg = {"name": m.group(1), "next": nxt, "layer": len(meta["layers"]) - 1, "clip": m.group(4),
                       "count": cnt, "when": seg_when}
                if not m.group(4):
                    seg.update(a=int(m.group(2)) - 1, b=int(m.group(3)) - 1)
                meta["segments"].append(seg)
            elif key == "sprite":
                parse_sprite(" ".join(args), meta, no)
            elif key == "clip":
                parse_clip(args, meta, no)
            elif key == "mask":
                raise ValueError(f"line {no}: @mask was removed (2026-11-18): depth is the order of layers, foreground is @layer NAME sync N")
            elif key == "counter":                             # @counter birds min 1 max 3
                args = list(args)
                w_ = take_opt(args, "when")
                if not args or len(args) % 2 != 1 or any(k_ not in ("min", "max") for k_ in args[1::2]):
                    raise ValueError(f"line {no}: @counter NAME [min N] [max N] [when CONDITION]")
                c_ = {"min": 0, "max": 255, "when": parse_when(w_, no) if w_ else []}
                for k_, v_ in zip(args[1::2], args[2::2]):
                    c_[k_] = int(v_)
                meta.setdefault("counters", {}).setdefault(args[0], []).append(c_)   # first that holds wins
            elif key == "layer":
                args = list(args)
                meta["layers"].append(args.pop(0) if args else f"layer{len(meta['layers'])}")
                li_ = len(meta["layers"]) - 1
                sy, z_, w_ = take_opt(args, "sync"), take_opt(args, "z"), take_opt(args, "when")
                if args:
                    raise ValueError(f"line {no}: @layer NAME [sync N] [z Z] [when CONDITION]")
                if sy:                                           # front plane of the base
                    meta.setdefault("layer_sync", {})[li_] = int(sy)
                if z_ is not None:                               # drawing order (low first)
                    meta.setdefault("layer_z", {})[li_] = int(z_)
                if w_:                                           # shown only while true
                    meta.setdefault("layer_when", {})[li_] = parse_when(w_, no)
            elif key == "variant":            # @variant NAME [frames +N] [clips +M] [when C] (this layer; 0 = base)
                args = list(args)
                if not args:
                    raise ValueError(f"line {no}: @variant NAME [frames +N] [clips +M] [when CONDITION]")
                vn = args.pop(0)
                fo, co, w_ = take_opt(args, "frames"), take_opt(args, "clips"), take_opt(args, "when")
                if args:
                    raise ValueError(f"line {no}: @variant - unclear '{' '.join(args)}'")
                meta.setdefault("variants", []).append({"name": vn, "layer": len(meta["layers"]) - 1,
                                                        "foff": int(fo or 0), "coff": int(co or 0),
                                                        "when": parse_when(w_, no) if w_ else []})
            elif key == "begin":            # @begin A-B% | A-B (frames of the start segment, 1 = its first) | A
                m_ = re.fullmatch(r"(\d+)(?:-(\d+))?(%?)", "".join(args))
                if not m_:
                    raise ValueError(f"line {no}: @begin A-B% or A-B (frames of the starting segment, 1 = first)")
                lo_, hi_ = int(m_.group(1)), int(m_.group(2) or m_.group(1))
                if m_.group(3) and not (0 <= lo_ <= hi_ <= 100) or not m_.group(3) and not (1 <= lo_ <= hi_):
                    raise ValueError(f"line {no}: @begin - percent 0-100 or frames from 1, start not after end")
                meta.setdefault("layer_begin", {})[len(meta["layers"]) - 1] = (1 if m_.group(3) else 2, lo_, hi_)
            elif key == "level":                                 # @level +1 when time=day (the whole scene, LD15)
                args = list(args)
                w_ = take_opt(args, "when")
                if len(args) != 1 or not re.fullmatch(r"[+-]?\d+", args[0]):
                    raise ValueError(f"line {no}: @level ±N [when CONDITION] - brightness shift in scale steps")
                lv_ = meta.setdefault("levels", [])
                if len(lv_) >= MAX_LEVEL:
                    raise ValueError(f"line {no}: @level - no more than {MAX_LEVEL}")
                lv_.append((max(-8, min(8, int(args[0]))), parse_when(w_, no) if w_ else []))
            elif key == "speed":                                 # @speed 150 when wind (this layer's clips)
                args = list(args)
                w_ = take_opt(args, "when")
                if len(args) != 1 or len(meta["layers"]) < 2:
                    raise ValueError(f"line {no}: @speed PERCENT [when CONDITION] - after @layer")
                sp_ = meta.setdefault("layer_speed", {}).setdefault(len(meta["layers"]) - 1, [])
                if len(sp_) >= 2:
                    raise ValueError(f"line {no}: @speed - no more than 2 per layer")
                sp_.append((int(args[0]), parse_when(w_, no) if w_ else []))
            elif key == "start":
                meta["starts"][len(meta["layers"]) - 1] = args[0]
                if len(meta["layers"]) == 1:
                    meta["start"] = args[0]
            elif key == "overlay":
                m = re.fullmatch(r"([\w-]+)\s+(\S+)\s+every\s+(\d+)-(\d+)s?((?:\s+(?:group|only|count|when)\s+\S+)*)",
                                 " ".join(args))
                if not m:
                    raise ValueError(f"line {no}: @overlay NAME A-B[:WEIGHT][,C-D[:WEIGHT]] every MIN-MAX [group G] [only S,S] [count C,C]")
                var = []
                for v in m.group(2).split(","):
                    vm = re.fullmatch(r"(\d+)-(\d+)(?::(\d+))?", v)
                    cm = re.fullmatch(r"([A-Za-z_][\w-]*)(?::(\d+))?", v)
                    if vm:
                        var.append((int(vm.group(1)) - 1, int(vm.group(2)) - 1, int(vm.group(3) or 1)))
                    elif cm:                                    # a clip as the variant
                        var.append((cm.group(1), None, int(cm.group(2) or 1)))
                    else:
                        raise ValueError(f"line {no}: variant '{v}' - A-B[:WEIGHT] or CLIP[:WEIGHT]")
                opts = m.group(5).split()
                o = {"name": m.group(1), "var": var, "lo": int(m.group(3)), "hi": int(m.group(4)),
                     "group": None, "only": []}
                for k in range(0, len(opts), 2):
                    if opts[k] == "group":
                        o["group"] = opts[k + 1]
                    elif opts[k] == "count":
                        o["count"] = opts[k + 1].split(",")
                    elif opts[k] == "when":
                        o["when"] = parse_when(opts[k + 1], no)
                    else:
                        o["only"] = opts[k + 1].split(",")
                meta["overlays"].append(o)
            else:
                raise ValueError(f"line {no}: unknown @{key}")
            continue
        if ":" in line:
            props_txt, spec = line.split(":", 1)
            add_frame(props_txt, spec, no)
            continue
        raise ValueError(f"line {no}: expected a frame '[properties] : N:RRGGBB ...' or an @directive")
    if not frames:
        raise ValueError("no frames at all")
    recs = []
    for p in props_list:
        r = dict(d)
        r.update(p or {})
        recs.append(r)
    for a, b, *_ in meta["events"]:
        if not (0 <= a <= b < len(frames)):
            raise ValueError(f"@event {a + 1}-{b + 1}: outside frames 1-{len(frames)}")
    for sg in meta["segments"]:
        if not sg.get("clip") and not (0 <= sg["a"] <= sg["b"] < len(frames)):
            raise ValueError(f"@segment {sg['name']}: outside frames 1-{len(frames)}")
    for o in meta["overlays"]:
        for a, b, _w in o["var"]:
            if b is not None and not (0 <= a <= b < len(frames)):
                raise ValueError(f"@overlay {o['name']}: outside frames 1-{len(frames)}")
    return frames, recs, meta


def build_model(frames, recs, meta):
    """Segments + overlays for the player (player.h, emulator.html). Without @segment the
    old @play modes become segments; @event ranges become opaque overlays.
    Returns frames, alphas, recs, segments [(a, b, [(seg, w)], flags)], overlays, start;
    flags = layer (bits 0-2) | 0x80 for the start segment of its layer."""
    frames, recs = list(frames), list(recs)
    alphas = list(meta.get("alpha") or [None] * len(frames))
    ovs = []
    ev_list = meta["events"]
    if ev_list:  # old events shared one timer: one opaque overlay, events as variants
        for k in range(0, len(ev_list), MAX_VAR):
            chunk = ev_list[k:k + MAX_VAR]
            ovs.append({"name": f"event{k + 1}", "var": [(a, b, 1) for a, b, _l, _h in chunk],
                        "lo": min(e[2] for e in chunk), "hi": max(e[3] for e in chunk), "group": "_events",
                        "only": []})
    ovs += meta.get("overlays", [])
    clip_names = list(meta.get("clips", {}))
    if meta.get("segments"):
        names = [sg["name"] for sg in meta["segments"]]
        if len(set(names)) != len(names):
            raise ValueError("@segment: duplicate names")
        if len(meta["layers"]) > MAX_LAYERS:
            raise ValueError(f"no more than {MAX_LAYERS} layers (base + {MAX_LAYERS - 1})")
        layer_of = {sg["name"]: sg["layer"] for sg in meta["segments"]}
        starts = {}
        for li in range(len(meta["layers"])):
            own = [sg["name"] for sg in meta["segments"] if sg["layer"] == li]
            if li in meta.get("layer_sync", {}):
                if own:
                    raise ValueError(f"layer {meta['layers'][li]}: sync - without its own @segment")
                continue
            if not own:
                raise ValueError(f"layer {meta['layers'][li]}: no @segment at all")
            st = meta["starts"].get(li, own[0])
            if st not in own:
                raise ValueError(f"@start {st}: not a segment of layer {meta['layers'][li]}")
            starts[li] = st
        segs = []
        for sg in meta["segments"]:
            nxt = [(sg["name"], 1)] if sg["next"] is None else sg["next"]
            for n_, _w in nxt:
                if n_ not in names:
                    raise ValueError(f"@segment {sg['name']}: no segment '{n_}'")
                if layer_of[n_] != sg["layer"]:
                    raise ValueError(f"@segment {sg['name']}: '{n_}' is from another layer")
            flags = sg["layer"] | (0x80 if starts[sg["layer"]] == sg["name"] else 0)
            if sg.get("clip"):
                if sg["clip"] not in clip_names:
                    raise ValueError(f"@segment {sg['name']}: no clip '{sg['clip']}'")
                if sg["layer"] == 0:
                    raise ValueError(f"@segment {sg['name']}: a clip only in layers (@layer), not in the base")
                segs.append((clip_names.index(sg["clip"]), 0, [(names.index(n_), w) for n_, w in nxt], flags | 0x40))
            else:
                segs.append((sg["a"], sg["b"], [(names.index(n_), w) for n_, w in nxt], flags))
        start = names.index(starts[0])
    else:
        names = []
        ev = {i for a, b, *_ in meta["events"] for i in range(a, b + 1)}
        order = [i for i in range(len(frames)) if i not in ev] or [0]
        play = meta["play"]
        if play == "pingpong" and len(order) > 2:      # the way back as extra frames
            back = order[-2:0:-1]
            base = len(frames)
            for i in back:
                frames.append(frames[i])
                recs.append(recs[i])
                alphas.append(alphas[i])
            order = order + list(range(base, base + len(back)))
        runs = []                                      # contiguous runs of the sequence
        for i in order:
            if runs and runs[-1][1] == i - 1 and not (play == "loop-from" and i == meta["loop_from"]):
                runs[-1][1] = i
            else:
                runs.append([i, i])
        segs = []
        for k, (a, b) in enumerate(runs):
            if k + 1 < len(runs):
                nxt = [(k + 1, 1)]
            elif play == "once":
                nxt = []
            elif play == "loop-from":
                nxt = [(next((j for j, r in enumerate(runs) if r[0] <= meta["loop_from"] <= r[1]), 0), 1)]
            else:
                nxt = [(0, 1)]
            segs.append((a, b, nxt, 0x80 if k == 0 else 0))
        start = 0
    if len(segs) > MAX_SEG or len(ovs) > MAX_OV:
        raise ValueError(f"no more than {MAX_SEG} segments, no more than {MAX_OV} overlays")
    groups = sorted({o["group"] for o in ovs if o["group"]})
    out_ovs = []
    for o in ovs:
        if len(o["var"]) > MAX_VAR:
            raise ValueError(f"@overlay {o['name']}: no more than {MAX_VAR} variants")
        mask = 0
        for n_ in o["only"]:
            if n_ not in names:
                raise ValueError(f"@overlay {o['name']}: no segment '{n_}'")
            if names.index(n_) >= 32:
                raise ValueError(f"@overlay {o['name']}: only - only the first 32 segments")
            mask |= 1 << names.index(n_)
        var = []
        for a_, b_, w_ in o["var"]:
            if b_ is None:                                     # a clip
                if a_ not in clip_names:
                    raise ValueError(f"@overlay {o['name']}: no clip '{a_}'")
                var.append((clip_names.index(a_), 0, w_, 1))
            else:
                var.append((a_, b_, w_, 0))
        out_ovs.append({"name": o["name"], "var": var, "lo": o["lo"], "hi": max(o["lo"], o["hi"]),
                        "group": groups.index(o["group"]) + 1 if o["group"] else 0, "mask": mask,
                        "count": o.get("count", []), "when": o.get("when", [])})
    for a, b, nxt, _fl in segs:
        if len(nxt) > MAX_NEXT:
            raise ValueError(f"a segment has no more than {MAX_NEXT} transitions")
    return frames, alphas, recs, segs, out_ovs, start


# ------------------------------------------------------------------ output

def compile_blob(frames, recs, meta):
    set_size(meta["w"], meta["h"])
    frames, alphas, recs, segs, ovs, start = build_model(frames, recs, meta)
    if len(frames) * N * 4 > PIX_CAP:
        raise ValueError(f"{len(frames)} frames: the board buffer holds {PIX_CAP // (N * 4)}")
    sprite_names = list(meta.get("sprites", {}))
    clip_list = list(meta.get("clips", {}).values())
    if len(sprite_names) > 255 or len(clip_list) > 255:
        raise ValueError("no more than 255 sprites and clips")
    spr_bytes, spr_recs = b"", b""
    for nm in sprite_names:
        sp = meta["sprites"][nm]
        spr_recs += struct.pack("<BBBBI", sp["w"], sp["h"], len(sp["phases"]), 0, len(spr_bytes))
        spr_bytes += b"".join(bytes(px) for ph in sp["phases"] for px in ph)
    clip_recs = b""
    for c in clip_list:
        if c["sprite"] not in sprite_names:
            raise ValueError(f"@clip {c['name']}: no sprite '{c['sprite']}'")
        fl = (1 if c["snap"] else 0) | (2 if c["flip"] else 0) | (4 if c["inout"] else 0) | (8 if c.get("trail") else 0)
        clip_recs += struct.pack("<BBBBHBB", sprite_names.index(c["sprite"]), fl,
                                 0, len(c["pts"]),
                                 min(65535, c["phase_ms"]), len(c["wob"]), 0)
        clip_recs += b"".join(struct.pack("<Ihh", t, int(round(x * 64)), int(round(y * 64)))
                              for t, x, y in c["pts"]).ljust(8 * CLIP_PTS, b"\0")
        clip_recs += b"".join(struct.pack("<BBhHH", ax, 0, int(round(a * 64)), max(1, min(65535, per)),
                                          int(ph * 65536) & 0xFFFF) for ax, a, per, ph in c["wob"]).ljust(8 * CLIP_WOB, b"\0")
        clip_recs += struct.pack("<HH", min(65535, c["fade"][0]), min(65535, c["fade"][1]))
    # front planes (sync layers): base frame f is shown with frame f + N - 1 of the layer
    sync = meta.get("layer_sync", {})
    base_max = max((sg[1] for sg, sg_m in zip(segs, meta.get("segments") or [])
                    if sg_m["layer"] == 0), default=len(frames) - 1)
    for li, n_ in sync.items():
        if not 1 <= n_ or n_ - 1 + base_max >= len(frames):
            raise ValueError(f"@layer {meta['layers'][li]} sync {n_}: fewer foreground frames than base frames")
    lsync = [sync.get(i, 0) for i in range(MAX_LAYERS)]
    cnames = list(meta.get("counters", {}))
    if len(cnames) > MAX_CNT:
        raise ValueError(f"no more than {MAX_CNT} counters")
    # flags: the table of names this animation uses, conditions as bit masks over it
    fnames = []

    def cond(alts, where):
        out = [len(alts)]
        sets, clrs = [], []
        for st, cl in alts:
            for nm in st + cl:
                if nm not in fnames:
                    fnames.append(nm)
            sets.append(sum(1 << fnames.index(n_) for n_ in st))
            clrs.append(sum(1 << fnames.index(n_) for n_ in cl))
        if len(fnames) > MAX_FLAGS:
            raise ValueError(f"{where}: no more than {MAX_FLAGS} distinct conditions (literals) in an animation")
        sets += [0] * (COND_OR - len(sets))
        clrs += [0] * (COND_OR - len(clrs))
        return struct.pack(f"<B3x{COND_OR}I{COND_OR}I", len(alts), *sets, *clrs)

    def cmask(lst, where):
        m_ = 0
        for c_ in lst:
            if c_ not in cnames:
                raise ValueError(f"{where}: no counter '{c_}' (@counter)")
            m_ |= 1 << cnames.index(c_)
        return m_
    msegs = meta.get("segments") or []
    seg_cnt = [cmask(sg.get("count", []), f"@segment {sg['name']}") for sg in msegs] \
        if len(msegs) == len(segs) else [0] * len(segs)
    ov_cnt = [cmask(o.get("count", []), f"@overlay {o['name']}") for o in ovs]
    for k_, cn in enumerate(cnames):                   # can the minimum be reached at all?
        lay_ = {msegs[i]["layer"] for i in range(len(seg_cnt)) if seg_cnt[i] >> k_ & 1 and msegs[i]["layer"] > 0}
        reach = len(lay_) + min(4, sum(1 for m_ in ov_cnt if m_ >> k_ & 1))
        mn_ = max(r_["min"] for r_ in meta["counters"][cn])
        if mn_ > reach:
            raise ValueError(f"@counter {cn}: min {mn_}, but at the same time there can only be "
                             f"{reach} (one flight per layer, up to 4 overlays)")
    crecs = [(k_, r_) for k_, cn in enumerate(cnames) for r_ in meta["counters"][cn]]
    if len(crecs) > MAX_CNT_REC:
        raise ValueError(f"no more than {MAX_CNT_REC} @counter lines")
    lz, lw, lsp = meta.get("layer_z", {}), meta.get("layer_when", {}), meta.get("layer_speed", {})
    lrecs = b""
    for i in range(MAX_LAYERS):
        sp_ = lsp.get(i, [])
        lrecs += struct.pack("<bBH", max(-128, min(127, lz.get(i, i))), len(sp_), lsync[i])
        lrecs += cond(lw.get(i, []), f"@layer {i}")
        lrecs += struct.pack("<HH", *([v for v, _c in sp_] + [100, 100])[:2])
        for j in range(2):
            lrecs += cond(sp_[j][1] if j < len(sp_) else [], f"@speed {i}")
        bk, blo, bhi = meta.get("layer_begin", {}).get(i, (0, 0, 0))
        lrecs += struct.pack("<BxHH2x", bk, blo, bhi)
    cbin = b"".join(struct.pack("<BBBx", k_, min(255, r_["min"]), min(255, r_["max"])) + cond(r_["when"], "@counter")
                    for k_, r_ in crecs)
    cbin = cbin.ljust(MAX_CNT_REC * (4 + 4 + 8 * COND_OR), b"\0")
    seg_cond = [cond(sg.get("when", []), f"@segment {sg['name']}") for sg in msegs] \
        if len(msegs) == len(segs) else [cond([], "")] * len(segs)
    ov_cond = [cond(o.get("when", []), f"@overlay {o['name']}") for o in ovs]
    names_bin = b"".join(n_.encode().ljust(FLAG_LEN, b"\0") for n_ in fnames).ljust(MAX_FLAGS * FLAG_LEN, b"\0")
    b = struct.pack("<IHBBBBHBBBBI", ANIM_MAGIC, len(frames), EASE[meta["ease"]], len(segs),
                    len(ovs), start, 0, len(sprite_names), len(clip_list), meta["w"], meta["h"], len(spr_bytes))
    # variants (LD12): a layer's frames f -> f + foff, clips c -> c + coff under a condition
    vlist = meta.get("variants", [])
    if len(vlist) > 255:
        raise ValueError("no more than 255 variants")
    if any(v["layer"] == 0 for v in vlist) and meta.get("layer_sync"):
        raise ValueError("base variants and a foreground (sync) cannot be used together")
    vbin = b""
    for v in vlist:
        li = v["layer"]
        fr_ = [i for sg, sm in zip(segs, msegs) if sm["layer"] == li and not sm.get("clip") for i in range(sg[0], sg[1] + 1)]
        cl_ = [list(meta.get("clips", {})).index(sm["clip"]) for sm in msegs if sm["layer"] == li and sm.get("clip")]
        if fr_ and max(fr_) + v["foff"] >= len(frames):
            raise ValueError(f"@variant {v['name']}: frames +{v['foff']} goes past the frames")
        if cl_ and max(cl_) + v["coff"] >= len(clip_list):
            raise ValueError(f"@variant {v['name']}: clips +{v['coff']} goes past the clips")
        vbin += struct.pack("<BBH", li, v["coff"], v["foff"]) + cond(v["when"], f"@variant {v['name']}")
    names_bin = b"".join(n_.encode().ljust(FLAG_LEN, b"\0") for n_ in fnames).ljust(MAX_FLAGS * FLAG_LEN, b"\0")
    lvbin = b"".join(struct.pack("<b3x", n_) + cond(w_, "@level") for n_, w_ in meta.get("levels", []))
    lvbin = lvbin.ljust(MAX_LEVEL * (4 + 4 + 8 * COND_OR), b"\0")
    names_bin = b"".join(n_.encode().ljust(FLAG_LEN, b"\0") for n_ in fnames).ljust(MAX_FLAGS * FLAG_LEN, b"\0")
    b += struct.pack("<BBBB", len(cnames), len(crecs), len(fnames), len(vlist)) + lrecs + cbin + names_bin
    b += struct.pack("<B3x", len(meta.get("levels", []))) + lvbin
    for r in recs:
        b += struct.pack("<HHHBb", min(r["hold"], 65535), min(r["jitter"], 65535), min(r["fade"], 65535),
                         TRANS[r["trans"]], r["bri"])
    for (a, z, nxt, fl), cm, sc in zip(segs, seg_cnt, seg_cond):
        b += struct.pack("<HHBBBx", a, z, len(nxt), fl, cm)
        b += b"".join(struct.pack("<BB", sg, min(255, w)) for sg, w in nxt).ljust(2 * MAX_NEXT, b"\0") + sc
    for o, cm_, oc in zip(ovs, ov_cnt, ov_cond):
        b += struct.pack("<BBHHI", len(o["var"]), o["group"], o["lo"], o["hi"], o["mask"])
        b += b"".join(struct.pack("<HHBB", a, z, min(255, w), ic) for a, z, w, ic in o["var"]).ljust(6 * MAX_VAR, b"\0")
        b += struct.pack("<BB2x", 0, cm_) + oc
    b += vbin + spr_recs + clip_recs
    # a frame = 143 alpha bytes + 143 x RGB
    raw = b"".join(bytes(al if al else [255] * N) + bytes(v for c in f for v in ((c >> 16) & 255, (c >> 8) & 255, c & 255))
                   for f, al in zip(frames, alphas))
    # every frame as a byte-wise difference from the previous one: still parts become 0
    fb = N * 4
    d = bytearray(raw)
    for i in range(fb, len(raw)):
        d[i] = (raw[i] - raw[i - fb]) & 255
    d += spr_bytes                                   # sprites raw, after the frames
    return b + struct.pack("<I", len(d)) + zlib.compress(bytes(d), 9)


def disp(v):
    return int(round(255 * (v / 255) ** (1 / 2.2)))


def preview(frames, recs, meta):
    set_size(meta["w"], meta["h"])
    show = frames if len(frames) <= 4 else [frames[0], frames[len(frames) // 2]]
    for k, f in enumerate(show):
        if len(frames) > 1:
            print(f"frame {frames.index(f) + 1}/{len(frames)}")
        for y in range(H):
            print("".join("\033[38;2;%d;%d;%dm██" % tuple(disp((f[y * W + x] >> s) & 255) for s in (16, 8, 0))
                          for x in range(W)) + "\033[0m")
    if len(frames) > 1:
        total = sum(r["hold"] + r["fade"] for r in recs)
        if meta.get("segments"):
            kind = f"segments {len(meta['segments'])}"
            total = sum(recs[i]["hold"] + recs[i]["fade"] for sg in meta["segments"] if "a" in sg for i in range(sg["a"], sg["b"] + 1))
            print(f"animation: {len(frames)} frames, {kind} (~{total / 1000:.1f} s all in a row), ease {meta['ease']}"
                  + (f", overlays {len(meta['overlays'])}" if meta.get("overlays") else ""))
        else:
            print(f"animation: {len(frames)} frames, ~{total / 1000:.1f} s per pass, {meta['play']}, ease {meta['ease']}"
                  + (f", events {len(meta['events'])}" if meta["events"] else ""))


def save_gif(path, frames, recs, meta, fps=25, seconds=60):
    set_size(meta["w"], meta["h"])
    """Linear-time preview of the base only: segments followed with random weighted
    picks for up to `seconds`, holds and plain cross-fades; overlays left out
    (led-picture/emulator.html shows everything)."""
    import random
    from PIL import Image
    frames, _al, recs, segs, _ovs, start = build_model(frames, recs, meta)
    order, sg, t = [], start, 0
    while t < seconds * 1000 and len(order) < 5000:
        a, b, nxt, _fl = segs[sg]
        for i in range(a, b + 1):
            order.append(i)
            t += recs[i]["hold"] + recs[i]["fade"]
        if not nxt:
            break
        sg = random.choices([n for n, _w in nxt], [w for _n, w in nxt])[0]
    imgs, step = [], 1000 / fps
    for k, i in enumerate(order):
        j = order[(k + 1) % len(order)]
        r = recs[j]
        for _ in range(max(1, int(recs[i]["hold"] / step))):
            imgs.append(frames[i])
        n = int(r["fade"] / step)
        for s_ in range(n):
            t_ = (s_ + 1) / (n + 1)
            imgs.append([tuple(int(((a >> sh) & 255) * (1 - t_) + ((b >> sh) & 255) * t_) for sh in (16, 8, 0))
                         for a, b in zip(frames[i], frames[j])])
    pics = []
    for f in imgs:
        im = Image.new("RGB", (W, H))
        px = [tuple(disp(c) for c in v) if isinstance(v, tuple) else
              tuple(disp((v >> s) & 255) for s in (16, 8, 0)) for v in f]
        im.putdata(px)
        pics.append(im.resize((W * 24, H * 24), Image.NEAREST))
    pics[0].save(path, save_all=True, append_images=pics[1:], duration=int(step), loop=0)
    print(f"🎞️  GIF: {path} ({len(pics)} frames)")


# ------------------------------------------------------------------ Home Assistant

HA_NODE = "led_picture"


def ha(path, payload=None):
    url, key = os.environ.get("HOME_ASSISTANT_URL"), os.environ.get("HOME_ASSISTANT_KEY")
    if not url or not key:
        die("no HOME_ASSISTANT_URL / HOME_ASSISTANT_KEY in the environment")
    req = urllib.request.Request(url + path, data=None if payload is None else json.dumps(payload).encode(),
                                 headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                                 method="GET" if payload is None else "POST")
    with urllib.request.urlopen(req, timeout=30) as r:
        body = r.read()
    if not body:
        return None
    try:
        return json.loads(body)
    except ValueError:
        return body.decode()


def call(service, **data):
    try:
        ha(f"/api/services/esphome/{HA_NODE}_{service}", data)
    except Exception as e:
        die(f"HA refused {service}: {e}")


def device_text(name_part):
    try:
        st = ha(f"/api/states/sensor.{HA_NODE}_{name_part}")
    except Exception as e:
        die(f"Home Assistant at {os.environ.get('HOME_ASSISTANT_URL')}: {e}")
    v = st.get("state") if isinstance(st, dict) else None
    return None if v in (None, "unknown", "unavailable", "") else v


def upload_ha(name, blob):
    ints = [int.from_bytes(blob[i:i + 3].ljust(3, b"\0"), "big") for i in range(0, len(blob), 3)]
    call("upload_begin", name=name, size=len(blob))
    for k in range(0, len(ints), CHUNK_INTS):
        call("upload_data", offset=k * 3, data=ints[k:k + CHUNK_INTS])
        print(f"\r🔄 Uploading {min(100, (k + CHUNK_INTS) * 100 // len(ints))} %", end="", flush=True)
    print()
    before = device_text("upload_status") or ""
    call("upload_end")
    # the board reports "<seq> <name>: ok, <free> KB free" or "...: error: ..."
    for _ in range(40):
        time.sleep(0.5)
        st = device_text("upload_status") or ""
        if st and st != before:
            if ": ok" not in st or "play failed" in st:
                die(f"the picture refused {name}: {st.split(' ', 1)[-1]}")
            return st.split(", ", 1)[-1]
    die(f"the picture did not answer the upload of {name} (sensor.{HA_NODE}_upload_status)")


# ------------------------------------------------------------------ main

def board_from(a):
    """the Board for --host / --profile (None with --ha)"""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from board import Board
    if a.host:
        return Board(a.host)
    import profiles
    try:
        d = profiles.load_device(a.profile)
    except profiles.ProfileError as e:
        die(f"profile error: {e}")
    host = (d.get("network") or {}).get("static_ip") or f"{d['name']}.local"
    token = None
    if d.get("http_token_secret"):
        sec = Path(__file__).resolve().parent.parent / "secrets.yaml"
        for line in sec.read_text().splitlines() if sec.is_file() else []:
            k, _, v = line.partition(":")
            if k.strip() == d["http_token_secret"]:
                token = v.strip().strip('"\'')
        if token is None:
            die(f"{d['http_token_secret']} not found in secrets.yaml")
    return Board(host, token)


def main():
    global HA_NODE
    ap = argparse.ArgumentParser(add_help=False)
    ap.add_argument("file", nargs="?")
    ap.add_argument("--host")
    ap.add_argument("--profile")
    ap.add_argument("--ha", nargs="?", const="led_picture")
    ap.add_argument("-b", "--brightness", type=int)
    ap.add_argument("-n", "--dry-run", action="store_true")
    ap.add_argument("--gif")
    ap.add_argument("--name")
    ap.add_argument("--play")
    ap.add_argument("--delete")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("-H", "--help-full", action="store_true")
    ap.add_argument("-h", "--help", action="store_true")
    a = ap.parse_args()

    if a.help or a.help_full:
        print(SHORT_HELP + (FULL_HELP if a.help_full else ""))
        return
    if a.brightness is not None and not (a.ha and 1 <= a.brightness <= 100):
        die("--brightness: 1-100, with --ha only", 2)
    remote = a.play or a.delete or a.list or (a.file and not a.dry_run and not a.file.endswith(".led"))
    if remote and not (a.host or a.profile or a.ha):
        die("which picture? --host HOST, --profile FILE or --ha", 2)
    if a.ha:
        HA_NODE = a.ha
    from board import BoardError  # noqa: E402  (board_from put tools/ on sys.path)
    try:
        bd = None if a.ha or not remote else board_from(a)
        if a.list:
            names = bd.list() if bd else (device_text("library") or "").split(", ")
            print("📚 " + (", ".join(n for n in names if n) or "empty"))
            return
        if a.play:
            bd.play(a.play) if bd else call("play", name=a.play)
            print(f"▶️  {a.play}")
        elif a.delete:
            bd.delete(a.delete) if bd else call("delete", name=a.delete)
            print(f"🗑️  {a.delete}")
            return
        elif a.file:
            p = Path(a.file)
            if not p.is_file():
                die(f"no such file: {p}")
            if p.suffix == ".led":        # the old format: preview only, the board plays .lps
                try:
                    frames, recs, meta = parse_led(p)
                except ValueError as e:
                    die(f"{p.name}: {e}")
                preview(frames, recs, meta)
                if a.gif:
                    save_gif(a.gif, frames, recs, meta)
                if not (a.dry_run or a.gif):
                    die(f"{p.name}: the board plays scenes (.lps) only: build one with tools/scenes.py")
                return
            if p.suffix != ".lps":
                die(f"{p.name}: a .lps scene expected")
            blob = p.read_bytes()
            try:
                w, h = lps_size(blob)
            except ValueError as e:
                die(f"{p.name}: {e}")
            if a.dry_run:
                print(f"🔍 {p.name}: LPS2 {w}x{h}, {len(blob)} bytes; dry-run: nothing sent")
                return
            name = a.name or p.stem
            if len(name.encode()) > 31:
                die("the name is longer than 31 bytes")
            if bd:
                st = bd.status()
                if (st.get("w"), st.get("h")) != (w, h):
                    die(f"{p.name} is made for {w}x{h}, the picture is {st.get('w')}x{st.get('h')}")
                free = f"{bd.upload(name, blob)} KB free"
            else:
                free = upload_ha(name, blob)
            print(f"✅ {name}: in the library and playing ({len(blob) // 1024} KB, {free})")
        else:
            print(SHORT_HELP, file=sys.stderr)
            sys.exit(2)
    except BoardError as e:
        die(str(e))
    if a.brightness:
        try:
            ha("/api/services/light/turn_on", {"entity_id": f"light.{HA_NODE}", "brightness_pct": a.brightness})
        except Exception:
            print("⚠️ the brightness was not set", file=sys.stderr)


if __name__ == "__main__":
    main()
