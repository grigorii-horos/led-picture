import json
import subprocess

import pytest

from .lpshelper import LPSIM_DIR


@pytest.fixture(scope="session")
def lpsim():
    subprocess.run(["make", "-s"], cwd=LPSIM_DIR, check=True)
    exe = LPSIM_DIR / "lpsim"

    def run(path, *args, check=True):
        r = subprocess.run([str(exe), str(path), *map(str, args)], capture_output=True, text=True)
        if check:
            assert r.returncode == 0, r.stderr
        return r

    def trace(path, *args):
        r = run(path, "--trace", *args)
        return [json.loads(l) for l in r.stdout.splitlines()]

    def pstats(path, *args):
        r = run(path, "--pstats", *args)
        return [json.loads(l) for l in r.stdout.splitlines()]

    run.trace = trace
    run.pstats = pstats
    run.exe = exe
    return run
