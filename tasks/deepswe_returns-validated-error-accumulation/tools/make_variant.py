"""Turn the gold solution into one X' variant. Every edit must match an exact expected count."""

import sys
from pathlib import Path

VALIDATED, CONVERTERS = Path("returns/validated.py"), Path("returns/converters.py")


def edit(path: Path, old: str, new: str, count: int) -> None:
    text = path.read_text()
    found = text.count(old)
    assert found == count, f"{path}: expected {count} matches of {old!r}, found {found}"
    path.write_text(text.replace(old, new))


variant = sys.argv[1]
if variant == "X1":  # a Result failure that is already a tuple is spread into separate errors
    edit(
        VALIDATED,
        "        return Invalid((inner_value.failure(),))\n",
        "        error = inner_value.failure()\n"
        "        return Invalid(error if isinstance(error, tuple) else (error,))\n",
        1,
    )
    edit(
        CONVERTERS,
        "    return Invalid((result_container.failure(),))\n",
        "    error = result_container.failure()\n"
        "    return Invalid(error if isinstance(error, tuple) else (error,))\n",
        1,
    )
elif variant == "X2":  # a single error leaving Validated (to Result, swap) is unwrapped
    edit(
        CONVERTERS,
        "    return Failure(validated_container.failure())\n",
        "    errors = validated_container.failure()\n"
        "    return Failure(errors[0] if len(errors) == 1 else errors)\n",
        1,
    )
    edit(
        VALIDATED,
        "        return Valid(self._inner_value)\n",
        "        errors = self._inner_value\n"
        "        return Valid(errors[0] if len(errors) == 1 else errors)\n",
        1,
    )
elif variant == "X3":  # alt's function receives the whole error tuple
    edit(
        VALIDATED,
        "            return Invalid(tuple(function(err) for err in self._inner_value))\n",
        "            return Invalid(function(self._inner_value))\n",
        1,
    )
elif variant == "X4":  # bare @validated catches only ValueError and TypeError
    edit(
        VALIDATED,
        "        (Exception,),  # type: ignore[arg-type]\n",
        "        (ValueError, TypeError),  # type: ignore[arg-type]\n",
        1,
    )
else:
    raise SystemExit(f"unknown variant {variant}")
