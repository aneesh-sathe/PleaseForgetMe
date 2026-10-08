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
else:
    raise SystemExit(f"unknown variant {variant}")
