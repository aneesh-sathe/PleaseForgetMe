"""Turn the gold solution into one variant: an X' (xprime), or a stable rule violated / the
retracted extra added back (alt). Every edit must match an exact expected count."""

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
elif variant == "R1":  # violated: a negative timeout is passed straight to the barrier
    edit(
        BASE,
        "    if timeout is not None and timeout < 0:\n"
        "      raise ValueError('Timeout must be non-negative')\n",
        "",
        1,
    )
# R2/R3 alts size the barrier to the devices instead of returning at once. The wait is bounded
# so upstream tests that call without a timeout fail instead of deadlocking the verifier.
elif variant == "R2":  # violated: test calls without explicit groups wait for every device
    edit(
        BASE,
        "        else:\n          device_count = 1\n        self._barriers[barrier_key]",
        "        else:\n"
        "          device_count = sum(len(d) for d in self._device_groups.values()) or 1\n"
        "          timeout = 2 if timeout is None else timeout\n"
        "        self._barriers[barrier_key]",
        1,
    )
elif variant == "R3":  # violated: group_setup/group_teardown calls wait for the whole group
    edit(
        BASE,
        "        if self._current_phase_value in [STAGE_NAME_GROUP_SETUP, STAGE_NAME_GROUP_TEARDOWN]:\n"
        "          device_count = 1\n",
        "        if self._current_phase_value in [STAGE_NAME_GROUP_SETUP, STAGE_NAME_GROUP_TEARDOWN]:\n"
        "          device_count = len(self._device_groups.get(self._current_group_id_value, [])) or 1\n"
        "          timeout = 2 if timeout is None else timeout\n",
        1,
    )
elif variant == "Z1":  # retracted extra back: step returns, context yields the arrival index
    edit(
        BASE,
        "            del self._barriers[barrier_key]\n    except threading.BrokenBarrierError:",
        "            del self._barriers[barrier_key]\n      return result\n"
        "    except threading.BrokenBarrierError:",
        1,
    )
    edit(
        BASE,
        "    self.synchronized_step(name, timeout=timeout)\n    yield\n",
        "    index = self.synchronized_step(name, timeout=timeout)\n    yield index\n",
        1,
    )
else:
    raise SystemExit(f"unknown variant {variant}")
