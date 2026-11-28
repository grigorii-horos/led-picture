"""The balanced random draws of the core (lp_rng.h): no long streaks, the long-run shares of a plain draw."""
import subprocess

import pytest

from .lpshelper import ROOT

PROG = r"""
#include <stdio.h>
#include "lp_rng.h"
using namespace lp;
int main() {
  Rng r = stream(7, 1, 2);
  Coin c; for (int i = 0; i < 4000; i++) putchar(c.flip(r) ? 'L' : 'R'); putchar('\n');
  Deck d; for (int i = 0; i < 600; i++) printf("%u ", d.pick(r, 6)); putchar('\n');
  Deck s; unsigned cur = 0; for (int i = 0; i < 600; i++) { cur = s.pick(r, 4, cur); printf("%u ", cur); } putchar('\n');
  Bag4 b; for (int i = 0; i < 4000; i++) printf("%u ", b.range(r, 1000, 4999)); putchar('\n');
  Luck l; for (int i = 0; i < 20000; i++) putchar(l.roll(r, 6554) ? '1' : '0'); putchar('\n');   // 10 %
  Luck h; for (int i = 0; i < 4000; i++) putchar(h.roll(r, 32768) ? '1' : '0'); putchar('\n');   // 50 %
}
"""


@pytest.fixture(scope="module")
def out(tmp_path_factory):
    d = tmp_path_factory.mktemp("bal")
    (d / "t.cpp").write_text(PROG)
    subprocess.run(["g++", "-O2", "-std=c++17", "-I", str(ROOT / "firmware/components/lp_core"), "-o", str(d / "t"),
                    str(d / "t.cpp")], check=True)
    return subprocess.run([str(d / "t")], capture_output=True, text=True, check=True).stdout.split("\n")


def longest_run(seq):
    best = cur = 1
    for a, b in zip(seq, seq[1:]):
        cur = cur + 1 if a == b else 1
        best = max(best, cur)
    return best


def test_coin_never_more_than_four_the_same_way_and_half_each(out):
    s = out[0]
    assert longest_run(s) <= 4
    assert s.count("L") == s.count("R")


def test_deck_shows_every_choice_before_a_repeat_and_never_twice_in_a_row(out):
    picks = list(map(int, out[1].split()))
    assert all(sorted(picks[i:i + 6]) == list(range(6)) for i in range(0, 600, 6))
    assert longest_run(picks) == 1


def test_deck_never_picks_the_current_spot(out):
    picks = list(map(int, out[2].split()))
    assert longest_run(picks) == 1
    assert all(100 <= picks.count(k) <= 200 for k in range(4))


def test_bag4_no_three_from_the_same_quarter_and_even_quarters(out):
    vals = list(map(int, out[3].split()))
    assert all(1000 <= x <= 4999 for x in vals)
    q = [(x - 1000) // 1000 for x in vals]
    assert longest_run(q) <= 2
    assert all(q.count(k) == 1000 for k in range(4))


def test_luck_keeps_the_rate_and_cuts_long_dry_spells(out):
    s = out[4]
    assert abs(s.count("1") / len(s) - .10) < .005
    assert max(map(len, s.split("1"))) <= 20          # a plain 10 % draw has dry spells of ~80 in 20000 rolls
    h = out[5]
    assert abs(h.count("1") / len(h) - .5) < .01
    assert longest_run(h) <= 3
