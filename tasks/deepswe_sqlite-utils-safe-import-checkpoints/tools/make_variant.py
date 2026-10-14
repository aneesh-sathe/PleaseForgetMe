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
elif variant in ("R1", "Z1"):
    ins_doc = '        table_strict is forwarded to Table.insert_all(strict=...) for SQLite STRICT table creation.\n        """\n'
    ups_doc = '        table_strict is forwarded to Table.upsert_all(strict=...) for SQLite STRICT table creation.\n        """\n'
    if (
        variant == "R1"
    ):  # the operation creates its table outside the checkpoint (schema not rolled back)
        pre = (
            "        records = list(records)\n        if records and not self[table_name].exists():\n"
            "            self[table_name].insert_all(records[:1]{pk})\n"
            "            self[table_name].delete_where()\n            self.conn.commit()\n"
        )
        edit(DB, ins_doc, ins_doc + pre.format(pk=""), 1)
        edit(DB, ups_doc, ups_doc + pre.format(pk=", pk=pk"), 1)
    else:  # the withdrawn rows_written is back in success results
        edit(DB, ins_doc, ins_doc + "        records = list(records)\n", 1)
        edit(DB, ups_doc, ups_doc + "        records = list(records)\n", 1)
        for op in ("insert", "upsert"):
            edit(
                DB,
                f"'error_report': 'Validation failed after {op}'\n                }}\n            else:\n                self.commit_checkpoint(checkpoint_id)\n                return {{'success': True}}",
                f"'error_report': 'Validation failed after {op}'\n                }}\n            else:\n                self.commit_checkpoint(checkpoint_id)\n                return {{'success': True, 'rows_written': len(records)}}",
                1,
            )
elif variant == "R2":  # a failed --safe-mode CLI command still exits 0
    edit(CLI, "raise click.ClickException(error_msg)", "click.echo(error_msg)", 2)
else:
    raise SystemExit(f"unknown variant {variant}")
