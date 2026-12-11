"""Load and check device / strip profiles (profiles/devices/*.json, profiles/strips/*.json).

load_device() returns the device dict with defaults filled in and the strip profile merged
under "strip_profile". Any problem is a ProfileError naming the field as a JSON path
("$.grid.width"), so a user (or Claude) can fix the file without reading Python."""
import json
from pathlib import Path

import jsonschema

ROOT = Path(__file__).resolve().parent.parent
PROFILES = ROOT / "profiles"
MAX_CANVAS_PX = 16382   # the scene core's cap on (w + 2m) x (h + 2m) (docs/format.md, Limits)


class ProfileError(Exception):
    def __init__(self, json_path, message, file=None):
        self.json_path, self.message, self.file = json_path, message, file
        super().__init__(f"{file + ': ' if file else ''}{json_path}: {message}")


def _schema(kind):
    return json.loads((PROFILES / "schema" / f"{kind}.schema.json").read_text())


def _path(err_path):
    return "$" + "".join(f"[{p}]" if isinstance(p, int) else f".{p}" for p in err_path)


def _check(data, kind, file):
    v = jsonschema.Draft202012Validator(_schema(kind))
    errors = sorted(v.iter_errors(data), key=lambda e: (len(e.path), list(e.path)))
    if errors:
        e = errors[0]
        path = list(e.path)
        if e.validator in ("required", "dependentRequired"):   # name the missing field itself
            path.append(e.message.split("'")[1])
        raise ProfileError(_path(path), e.message, file)


def _defaults(schema, data):
    """fill "default"s from the schema, recursively for objects"""
    for k, sub in schema.get("properties", {}).items():
        if k not in data and "default" in sub:
            data[k] = json.loads(json.dumps(sub["default"]))
        if isinstance(data.get(k), dict) and sub.get("type") == "object":
            _defaults(sub, data[k])
    return data


def _merge(base, over):
    out = dict(base)
    for k, v in over.items():
        out[k] = _merge(base[k], v) if isinstance(v, dict) and isinstance(base.get(k), dict) else v
    return out


def _read(path, seen=()):
    path = Path(path).resolve()
    if path in seen:
        raise ProfileError("$.extends", "profiles extend each other in a circle", str(path))
    try:
        data = json.loads(path.read_text())
    except json.JSONDecodeError as e:
        raise ProfileError("$", f"not valid JSON: {e}", str(path))
    ext = data.pop("extends", None)
    if ext:
        base = Path(ext) if Path(ext).is_absolute() else path.parent / ext
        if not base.is_file():
            raise ProfileError("$.extends", f"no such profile: {ext}", str(path))
        data = _merge(_read(base, seen + (path,)), data)
    return data


def load_strip(strip_id):
    p = PROFILES / "strips" / f"{strip_id}.json"
    if not p.is_file():
        known = ", ".join(sorted(f.stem for f in (PROFILES / "strips").glob("*.json")))
        raise ProfileError("$.strip", f"unknown strip '{strip_id}' (known: {known})")
    data = json.loads(p.read_text())
    _check(data, "strip", str(p))
    return _defaults(_schema("strip"), data)


def load_device(path):
    path = Path(path)
    data = _read(path)
    _check(data, "device", str(path))
    data = _defaults(_schema("device"), data)
    try:
        strip = load_strip(data["strip"])
    except ProfileError as e:
        raise ProfileError(e.json_path, e.message, str(path))
    w, h = data["grid"]["width"], data["grid"]["height"]
    if w * h > MAX_CANVAS_PX:
        raise ProfileError("$.grid", f"{w} x {h} is over {MAX_CANVAS_PX} pixels: no scene can be made for it "
                           "(the scene core's canvas cap, margin included)", str(path))
    if strip["protocol"] == "spi" and "clock" not in data["pins"]:
        raise ProfileError("$.pins.clock", f"strip {strip['id']} needs a clock pin (data + clock)", str(path))
    # brightness defaults by the strip: with the 5-bit field 51 virtual positions and 2 levels
    # kept for the scene's shifts; without it (WS2812) both 0 (8-bit colours only)
    glob = strip["global_brightness_levels"]
    data["brightness"].setdefault("virtual_positions", 51 if glob else 0)
    data["brightness"].setdefault("modifier_only_levels", 2 if glob else 0)
    if strip["protocol"] == "spi":
        data.setdefault("data_rate_hz", strip.get("recommended_data_rate_hz", 200000))
    data.setdefault("friendly_name", data["name"])
    data["strip_profile"] = strip
    data["profile_path"] = str(path.resolve())
    return data
