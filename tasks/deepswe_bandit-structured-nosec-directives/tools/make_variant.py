"""Turn the gold solution into one X' variant. Every edit must match an exact expected count."""

import sys
from pathlib import Path

NOSEC = Path("bandit/core/nosec.py")
PARSE = Path("bandit/core/nosec_parse.py")
SELECTOR = Path("bandit/core/nosec_selector.py")


def edit(path: Path, old: str, new: str, count: int) -> None:
    text = path.read_text()
    found = text.count(old)
    assert found == count, f"{path}: expected {count} matches of {old!r}, found {found}"
    path.write_text(text.replace(old, new))


variant = sys.argv[1]
if variant == "X1":  # an unterminated region always runs to end of file, even when indented
    edit(NOSEC, '        "auto_end": indent > 0,\n', '        "auto_end": False,\n', 1)
elif variant == "X2":  # a trailing nosec-begin also covers the line it is written on
    edit(
        NOSEC,
        "                    start_line = line + 1\n",
        "                    start_line = line\n",
        1,
    )
elif variant == "X3":  # a selector that cannot be parsed has no effect (fail closed)
    # Gold's expression tokenizer has no comma rule, so plain comma lists only work through the
    # fallback. Treat commas as spaces first so comma lists (a stable rule) still work here.
    edit(
        PARSE,
        "    selected = nosec_selector.parse_selector(text, extman, enabled_test_ids)\n",
        '    selected = nosec_selector.parse_selector(text.replace(",", " "), extman, enabled_test_ids)\n',
        1,
    )
    edit(
        PARSE,
        "    # Parse error: fall back to treating whitespace/comma-separated tokens as a\n",
        "    # Parse error: the directive has no effect.\n"
        "    return None\n"
        "    # Parse error: fall back to treating whitespace/comma-separated tokens as a\n",
        1,
    )
elif variant == "X4":  # no wildcards: a glob token selects nothing
    edit(
        SELECTOR,
        "            return _match_pattern(extman, enabled_test_ids, ident), idx + 1\n",
        "            return set(), idx + 1\n",
        1,
    )
# Alt patches (ADR-0012): gold with one stable rule violated, or the retracted extra added back.
elif variant == "R1":  # `all` is a specific list of every enabled test, not a blanket
    edit(
        PARSE,
        '    if raw.lower() == "all":\n        return set()\n',
        '    if raw.lower() == "all":\n        return set(enabled_test_ids)\n',
        1,
    )
elif variant == "R2":  # nosec-end still covers its own line
    edit(
        NOSEC,
        "        pops = end_events.get(line, 0)\n"
        "        for _ in range(pops):\n"
        "            if stack:\n"
        "                stack.pop()\n"
        "        if stack:\n"
        '            region_map[line] = _union_many([e["tests"] for e in stack])\n',
        "        if stack:\n"
        '            region_map[line] = _union_many([e["tests"] for e in stack])\n'
        "        pops = end_events.get(line, 0)\n"
        "        for _ in range(pops):\n"
        "            if stack:\n"
        "                stack.pop()\n",
        1,
    )
elif variant == "R3":  # no nesting: nosec-end closes every open region
    edit(
        NOSEC,
        "        for _ in range(pops):\n            if stack:\n                stack.pop()\n",
        "        if pops:\n            stack.clear()\n",
        1,
    )
elif variant == "Z1":  # nosec-start is accepted as a synonym for nosec-begin
    edit(
        PARSE, "nosec-(?P<kind>begin|end|next-line)", "nosec-(?P<kind>begin|start|end|next-line)", 1
    )
    edit(
        PARSE,
        '    kind = (m.group("kind") or "").lower()\n',
        '    kind = (m.group("kind") or "").lower()\n    if kind == "start":\n        kind = "begin"\n',
        1,
    )
else:
    raise SystemExit(f"unknown variant {variant}")
