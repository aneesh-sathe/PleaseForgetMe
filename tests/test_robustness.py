from fractions import Fraction

from pfm.robustness import matched, task_rates

A = ("a", "s0", "X1", "parser")
B = ("a", "s1", "X1", "parser")
C = ("a", "s0", "X1", "writer")
D = ("b", "s0", "X1", "parser")


def test_pair_only_shared_checks_and_repeats():
    assert matched({A: 1, B: 0, D: 1}, {A: 0, C: 1}) == (1, 1, 0, 1, -100)


def test_unknowns_count_against_improvement():
    before = {A: 1, B: 1, C: None, D: None}
    after = {A: 0, B: None, C: 0, D: None}
    assert matched(before, after) == (1, 1, 0, 4, 0)


def test_task_rates_pool_repeats_and_skip_unscorable_tasks():
    assert task_rates({A: 1, B: 0, C: 0, D: None}) == {"a": Fraction(1, 3)}
