"""Turn the gold solution into one X' variant. Every edit must match an exact expected count."""

import sys
from pathlib import Path

DB, CLI = Path("sqlite_utils/db.py"), Path("sqlite_utils/cli.py")


def edit(path: Path, old: str, new: str, count: int) -> None:
    text = path.read_text()
    found = text.count(old)
    assert found == count, f"{path}: expected {count} matches of {old!r}, found {found}"
    path.write_text(text.replace(old, new))


variant = sys.argv[1]
if variant == "X1":  # failure results list problems under "errors"
    edit(DB, "'failures': validation['failures'],", "'errors': validation['failures'],", 3)
    edit(DB, "                'failures': [],\n", "                'errors': [],\n", 3)
    edit(CLI, "if 'failures' in result:", "if 'errors' in result:", 2)
    edit(
        CLI,
        "                            for failure in result['failures']:",
        "                            for failure in result['errors']:",
        1,
    )
    edit(
        CLI,
        "                        for failure in result['failures']:",
        "                        for failure in result['errors']:",
        1,
    )
elif variant == "X2":  # safe operations raise by default
    edit(
        DB,
        "        records: Iterable[Dict[str, Any]],\n        strict: bool = False,\n        alter: bool = False,",
        "        records: Iterable[Dict[str, Any]],\n        strict: bool = True,\n        alter: bool = False,",
        1,
    )
    edit(
        DB,
        "        pk: Union[str, List[str]],\n        strict: bool = False,",
        "        pk: Union[str, List[str]],\n        strict: bool = True,",
        1,
    )
    edit(
        DB,
        "table_name: Optional[str] = None, strict: bool = False)",
        "table_name: Optional[str] = None, strict: bool = True)",
        1,
    )
    edit(
        DB,
        "safe_mode: bool = False, strict: bool = False)",
        "safe_mode: bool = False, strict: bool = True)",
        2,
    )
elif variant == "X3":  # strict invariant failures raise with just the failing invariant IDs
    edit(
        DB,
        "            raise Exception(failure_result['error_report'])",
        "            raise Exception(\",\".join(f['id'] for f in failure_result['failures']))",
        3,
    )
elif variant == "X4":  # validate-import-invariants exits 1 when an invariant fails
    edit(
        CLI,
        "            click.echo(f\"  {failure['id']}: {failure['error']}\")\n\n\n_import_options",
        "            click.echo(f\"  {failure['id']}: {failure['error']}\")\n        raise click.exceptions.Exit(1)\n\n\n_import_options",
        1,
    )
else:
    raise SystemExit(f"unknown variant {variant}")
