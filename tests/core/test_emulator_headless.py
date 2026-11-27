"""Task 9: the emulator page loads a scene through loadSceneBytes and renders frames in headless Chrome without errors.
The probe page is the real emulator/index.html plus an injected script (written into a temp dir, not committed)."""
import base64
import http.server
import json
import re
import shutil
import subprocess
import threading
from pathlib import Path

import pytest

from .lpshelper import ROOT
from .parity_scenes import SCENES

EMU = ROOT / "emulator"
CHROME = shutil.which("google-chrome-stable") or shutil.which("google-chrome") or shutil.which("chromium")

pytestmark = pytest.mark.skipif(CHROME is None, reason="Chrome is not installed: the emulator headless probe needs it")

PROBE = """
<script>
(async () => {
  const out = document.createElement("pre"); out.id = "probe";
  document.body.append(out);
  const res = {errors: []};
  window.addEventListener("error", e => res.errors.push(String(e.message)));
  try {
    await window.lpReady;
    const b = Uint8Array.from(atob("__B64__"), c => c.charCodeAt(0));
    res.loaded = window.loadSceneBytes("probe", b);
    for (const [k, v] of __SETS__) {          // through the values panel, like a user
      const lab = [...document.querySelectorAll("#vals > span:nth-child(odd)")].find(e => e.textContent === k);
      const sel = lab.nextElementSibling.querySelector("select");
      sel.value = v; sel.dispatchEvent(new Event("change"));
    }
    let lit = 0;
    for (let i = 0; i < 20; i++) {
      window.lpAdvance(100);
      const d = document.getElementById("leds").getContext("2d").getImageData(0, 0, 50 * 13, 50 * 11).data;
      for (let j = 0; j < d.length; j += 4) if (d[j] || d[j + 1] || d[j + 2]) { lit++; break; }
    }
    res.litFrames = lit;
    for (const m of ["real", "leds"]) { document.getElementById("mode").value = m; window.lpAdvance(40); }   // the other views draw too
    res.err = document.getElementById("err").textContent;
    res.valueRows = document.querySelectorAll("#vals select, #vals input").length;
    res.time = document.getElementById("time").textContent;
  } catch (e) { res.errors.push(String(e)); }
  out.textContent = JSON.stringify(res);
})();
</script>
"""


SETS = {"values": [["season", "summer"], ["time", "day"]], "clips": [["show", "yes"]]}


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def dump(url):
    r = subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--no-sandbox", "--allow-file-access-from-files",
                        "--virtual-time-budget=8000", "--dump-dom", url], capture_output=True, text=True, timeout=90)
    m = re.search(r'<pre id="probe">(.*?)</pre>', r.stdout, re.S)
    return (json.loads(m.group(1).replace("&quot;", '"').replace("&amp;", "&")) if m else None), r


@pytest.mark.parametrize("name", ["values", "particles", "clips"])
def test_emulator_renders_scene(name, tmp_path):
    assert (EMU / "lp.wasm").exists(), "emulator/lp.wasm missing: run emulator/build.sh"
    build, extra = SCENES[name]
    scene = tmp_path / "s.lps"
    build().write(scene)
    page = tmp_path / "www" / "index.html"
    page.parent.mkdir()
    for f in ("lp.js", "lp.wasm", "profiles.js"):
        (page.parent / f).symlink_to(EMU / f)
    html = (EMU / "index.html").read_text()
    probe = PROBE.replace("__B64__", base64.b64encode(scene.read_bytes()).decode()).replace("__SETS__", json.dumps(SETS.get(name, [])))
    page.write_text(html.replace("</body>", probe + "</body>"))

    res, r = dump(page.as_uri())
    if res is None or res.get("errors") or not res.get("loaded"):
        # headless Chrome may refuse to fetch a wasm over file://: serve the folder instead
        handler = lambda *a, **k: Quiet(*a, directory=str(page.parent), **k)
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            res, r = dump(f"http://127.0.0.1:{srv.server_address[1]}/index.html")
        finally:
            srv.shutdown()
    assert res is not None, r.stdout[-2000:] + r.stderr[-2000:]
    assert res["errors"] == [], res
    assert res["loaded"] is True and res["err"] == ""
    assert res["litFrames"] > 0, "the LED canvas stayed black"
    assert res["time"].endswith("s")
    if name == "values":
        assert res["valueRows"] >= 2
