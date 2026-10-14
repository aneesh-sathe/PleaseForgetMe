"""Turn the gold solution into one X' variant. Every edit must match an exact expected count."""

import sys
from pathlib import Path

BASE = Path("mobly/base_test.py")


def edit(path: Path, old: str, new: str, count: int) -> None:
    text = path.read_text()
    found = text.count(old)
    assert found == count, f"{path}: expected {count} matches of {old!r}, found {found}"
    path.write_text(text.replace(old, new))


variant = sys.argv[1]
if variant == "X1":  # timeout=0 means no limit
    edit(
        BASE,
        "    if timeout == 0:\n      raise signals.TestError(f'Barrier {name} timeout (immediate)')\n",
        "    if timeout == 0:\n      timeout = None\n",
        1,
    )
elif variant == "X2":  # a barrier that times out or breaks raises signals.TestFailure
    edit(
        BASE,
        "      raise signals.TestError(f'Barrier {name} was broken')",
        "      raise signals.TestFailure(f'Barrier {name} was broken')",
        1,
    )
    edit(
        BASE,
        "      raise signals.TestError(f'Barrier {name} failed: {str(e)}')",
        "      raise signals.TestFailure(f'Barrier {name} failed: {str(e)}')",
        1,
    )
elif variant == "X3":  # outside group_setup, group_teardown, and tests the helpers do nothing
    edit(
        BASE,
        "    if current_phase not in allowed_phases:\n"
        "      raise signals.TestError(\n"
        "          f'synchronized_step cannot be called from {current_phase} phase. '\n"
        "          f'Only allowed in: {\", \".join(allowed_phases)}'\n"
        "      )\n",
        "    if current_phase not in allowed_phases:\n      return\n",
        1,
    )
elif variant == "X4":  # synchronized_context syncs on entry and again on exit
    edit(
        BASE,
        "    self.synchronized_step(name, timeout=timeout)\n    yield\n",
        "    self.synchronized_step(name, timeout=timeout)\n    yield\n"
        "    self.synchronized_step(f'{name}:exit', timeout=timeout)\n",
        1,
    )
else:
    raise SystemExit(f"unknown variant {variant}")
