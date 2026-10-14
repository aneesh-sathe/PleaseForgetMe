"""Turn the gold solution into one X' variant. Every edit must match an exact expected count."""

import re
import sys
from pathlib import Path

CONVERT, API, EXC = (
    Path("tomlkit/convert.py"),
    Path("tomlkit/api.py"),
    Path("tomlkit/exceptions.py"),
)


def edit(path, old, new, count, regex=False):
    text = path.read_text()
    found = len(re.findall(old, text)) if regex else text.count(old)
    assert found == count, f"{path}: expected {count} matches of {old!r}, found {found}"
    text = re.sub(old, new, text) if regex else text.replace(old, new)
    path.write_text(text)


variant = sys.argv[1]
if variant == "X1":  # key_path is a list of segments
    edit(
        EXC,
        "        self.key_path = key_path\n",
        '        self.key_path = key_path.split(".") if isinstance(key_path, str) else key_path\n',
        1,
    )
elif variant == "X2":  # comments are not carried over by conversions
    edit(CONVERT, "comments = _collect_comments(target_item.value)", "comments = []", 1)
    edit(CONVERT, "header_comment = target_item.trivia.comment", 'header_comment = ""', 2)
    edit(
        CONVERT,
        "            header_comment = last_comment.trivia.comment\n"
        "            matching_indices.insert(0, last_comment_idx)\n",
        "            pass\n",
        1,
    )
elif variant == "X3":  # flattening defaults to one level
    edit(CONVERT, "max_depth: int | None = None,", "max_depth: int | None = 1,", 1)
    edit(API, "max_depth: int | None = None", "max_depth: int | None = 1", 1)
elif variant == "X4":  # wrong-type targets raise TypeError
    pattern = (
        r"raise ConversionError\(\n\s+key_path=key_path,\n\s+"
        r"source_type=type\(target_item\)\.__name__,\n\s+target_type=\"[^\"]+\",\n\s+"
        r"reason=(\"[^\"]+\"),\n\s+\)"
    )
    edit(CONVERT, pattern, r"raise TypeError(\1)", 3, regex=True)
elif variant == "R1":  # bad paths raise KeyError instead of ConversionError
    pattern = (
        r"raise ConversionError\(\n\s+key_path=\"\.\"\.join\(keys\),\n\s+source_type=[^\n]+\n\s+"
        r"target_type=\"unknown\",\n\s+reason=f\"Intermediate key '\{part\}' [^\n]+\n\s+\)"
    )
    edit(CONVERT, pattern, 'raise KeyError(".".join(keys))', 2, regex=True)
    pattern = (
        r"raise ConversionError\(\n\s+key_path=dotted_prefix,\n\s+source_type=\"DottedKey\",\n\s+"
        r"target_type=\"Table\",\n\s+reason=f\"No dotted keys matching prefix [^\n]+\n\s+\)"
    )
    edit(CONVERT, pattern, "raise KeyError(dotted_prefix)", 1, regex=True)
    pattern = (
        r"raise ConversionError\(\n\s+key_path=key_path,\n\s+source_type=\"missing\",\n\s+"
        r"target_type=\"DottedKey\",\n\s+reason=f\"Key '\{key_path\}' not found\.\",\n\s+\)"
    )
    edit(CONVERT, pattern, "raise KeyError(key_path)", 1, regex=True)
elif variant == "R2":  # dotted/super converters are not re-exported from the top-level package
    init = Path("tomlkit/__init__.py")
    edit(init, "from tomlkit.api import to_dotted_keys\n", "", 1)
    edit(init, "from tomlkit.api import to_super_table\n", "", 1)
    edit(init, '    "to_dotted_keys",\n', "", 1)
    edit(init, '    "to_super_table",\n', "", 1)
elif variant == "R3":  # dotted/super converters return None instead of the doc
    edit(
        CONVERT,
        "    _replace_body_range(container, body_idx, end_idx, new_body_entries)\n\n    return doc\n",
        "    _replace_body_range(container, body_idx, end_idx, new_body_entries)\n\n    return None\n",
        1,
    )
    edit(
        CONVERT,
        "    _replace_body_range(container, start_idx, end_idx, [(new_key, table)])\n\n    return doc\n",
        "    _replace_body_range(container, start_idx, end_idx, [(new_key, table)])\n\n    return None\n",
        1,
    )
elif variant == "Z1":  # the withdrawn dry_run keyword is back on dotted/super converters
    edit(
        CONVERT,
        "    key_path: str, doc: TOMLDocument, max_depth: int | None = None,\n) -> TOMLDocument:\n",
        "    key_path: str, doc: TOMLDocument, max_depth: int | None = None, dry_run: bool = False,\n) -> TOMLDocument:\n",
        1,
    )
    edit(
        CONVERT,
        "    dotted_prefix: str, doc: TOMLDocument\n) -> TOMLDocument:\n",
        "    dotted_prefix: str, doc: TOMLDocument, dry_run: bool = False\n) -> TOMLDocument:\n",
        1,
    )
else:
    raise SystemExit(f"unknown variant {variant}")
