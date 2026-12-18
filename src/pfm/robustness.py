"""Compare identical checks or give each scorable task equal weight."""

from collections import defaultdict
from fractions import Fraction

type Key = tuple[str, str, str, str]  # task, repeat, requirement, unit
type Scores = dict[Key, int | None]


def matched(before: Scores, after: Scores) -> tuple[int, int, int, int, float]:
    """Pair before excluding failures. Maximize after minus before over unknown outcomes."""
    pairs = [(before[k], after[k]) for k in before.keys() & after.keys()]
    scored = [(a, b) for a, b in pairs if a is not None and b is not None]
    upper = sum((1 if b is None else b) - (a or 0) for a, b in pairs)
    return (
        len(scored),
        sum(a for a, b in scored),
        sum(b for a, b in scored),
        len(pairs),
        100 * upper / len(pairs),
    )


def task_rates(scores: Scores) -> dict[str, Fraction]:
    counts: dict[str, list[int]] = defaultdict(list)
    for key, value in scores.items():
        if value is not None:
            counts[key[0]].append(value)
    return {task: Fraction(sum(values), len(values)) for task, values in counts.items()}
