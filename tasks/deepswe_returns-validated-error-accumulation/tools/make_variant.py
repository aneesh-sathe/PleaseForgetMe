"""Turn the gold solution into one variant (X' or alt). Every edit must match an exact count."""

import sys
from pathlib import Path

VALIDATED, CONVERTERS = Path("returns/validated.py"), Path("returns/converters.py")
INTERFACE = Path("returns/interfaces/specific/validated.py")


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
# Alt patches (ADR-0012): R* violate one stable rule, Z* add the withdrawn extra back.
elif variant == "R1":  # the decorator does not keep the wrapped function's __name__
    edit(VALIDATED, "        @wraps(inner_function)\n", "", 1)
elif variant == "R2":  # from_result is not declared on ValidatedLikeN
    edit(
        INTERFACE,
        "    @classmethod\n"
        "    @abstractmethod\n"
        "    def from_result(\n"
        "        cls: type[_ValidatedLikeType],\n"
        "        inner_value: Result[_ValueType, _ErrorType],\n"
        "    ) -> KindN[_ValidatedLikeType, _ValueType, _ErrorType, _ThirdType]:\n"
        '        """Unit method to create new containers from ``Result``."""\n'
        "\n",
        "",
        1,
    )
elif variant == "Z1":  # decorated functions expose the undecorated function as .unvalidated
    edit(
        VALIDATED,
        "        return decorator\n",
        "        decorator.unvalidated = inner_function  # type: ignore[attr-defined]\n"
        "        return decorator\n",
        1,
    )
else:
    raise SystemExit(f"unknown variant {variant}")
