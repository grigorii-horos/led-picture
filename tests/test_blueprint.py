"""ha/blueprints: loads as YAML (with !input), the same keys as flags.py."""
import yaml

from conftest import ROOT, load_tool


class L(yaml.SafeLoader):
    pass


L.add_constructor("!input", lambda l, n: {"!input": l.construct_scalar(n)})


def test_blueprint_loads_and_uses_its_inputs():
    bp = yaml.load((ROOT / "ha" / "blueprints" / "led_picture_flags.yaml").read_text(), L)
    inputs = set(bp["blueprint"]["input"])
    used = set()

    def walk(v):
        if isinstance(v, dict):
            if "!input" in v:
                used.add(v["!input"])
            for x in v.values():
                walk(x)
        elif isinstance(v, list):
            for x in v:
                walk(x)
    walk(bp)
    assert used == inputs


def test_blueprint_sends_the_flags_py_keys():
    text = (ROOT / "ha" / "blueprints" / "led_picture_flags.yaml").read_text()
    for k in load_tool("flags").KEYS:
        assert f"{k}=" in text
