"""Turn the gold solution into one X' variant. Every edit must match an exact expected count."""

import sys
from pathlib import Path

STREAM = Path("httpx/_json_stream.py")


def edit(path: Path, old: str, new: str, count: int) -> None:
    text = path.read_text()
    found = text.count(old)
    assert found == count, f"{path}: expected {count} matches of {old!r}, found {found}"
    path.write_text(text.replace(old, new))


MALFORMED = '            raise DecodingError("Malformed JSON.")\n        if stripped[end:].strip():\n            raise DecodingError("Malformed JSON.")\n'
SEQ_MALFORMED = '            raise DecodingError("Malformed JSON.")\n        if left[end:].strip():\n            raise DecodingError("Malformed JSON.")\n'

variant = sys.argv[1]
if variant == "X1":  # skip records that are not valid JSON
    edit(
        STREAM,
        MALFORMED,
        "            return iter(())\n        if stripped[end:].strip():\n            return iter(())\n",
        1,
    )
    edit(
        STREAM,
        SEQ_MALFORMED,
        "            return iter(())\n        if left[end:].strip():\n            return iter(())\n",
        1,
    )
elif variant == "X2":  # blank lines / empty records are malformed
    edit(
        STREAM,
        "        stripped = line.strip()\n        if not stripped:\n            return iter(())\n",
        '        stripped = line.strip()\n        if not stripped:\n            raise DecodingError("Malformed JSON.")\n',
        1,
    )
    edit(
        STREAM,
        '        record = record.rstrip("\\n")\n        if not record.strip():\n            return iter(())\n',
        '        record = record.rstrip("\\n")\n        if not record.strip():\n            raise DecodingError("Malformed JSON.")\n',
        1,
    )
elif variant == "X3":  # strip a BOM wherever it appears
    edit(
        STREAM,
        "        stripped = line.strip()\n",
        '        stripped = line.strip().lstrip("\\ufeff").strip()\n',
        1,
    )
    edit(
        STREAM,
        "        left = record.lstrip()\n",
        '        left = record.lstrip().lstrip("\\ufeff").lstrip()\n',
        1,
    )
    edit(
        STREAM,
        '            if self._allow_bom and self._pos < len(self._buffer) and self._buffer[self._pos] == "\\ufeff":\n                self._allow_bom = False\n',
        '            if self._pos < len(self._buffer) and self._buffer[self._pos] == "\\ufeff":\n',
        1,
    )
elif variant == "X4":  # drop a final NDJSON line that has no newline
    edit(
        STREAM,
        "        if self._buffer:\n            yield from self._flush_line(self._buffer)\n",
        "        return\n        yield\n",
        1,
    )
elif variant == "R1":  # read the whole body before parsing (not incremental)
    edit(
        STREAM,
        "            text_chunks = _iter_text_chunks(response, encoding_hint)\n",
        "            text_chunks = list(_iter_text_chunks(response, encoding_hint))\n",
        1,
    )
elif variant == "R2":  # aiter_json supports only application/json, not the record formats
    edit(
        STREAM,
        "            async with contextlib.aclosing(_aiter_text_chunks(response, encoding_hint)) as text_chunks:\n",
        "            async with contextlib.aclosing(_aiter_text_chunks(response, encoding_hint)) as text_chunks:\n"
        '                if mode != "json":\n                    raise DecodingError("Malformed JSON.")\n',
        1,
    )
elif variant == "Z1":  # the withdrawn application/jsonl alias is back
    edit(
        STREAM,
        'if media_type in ("application/x-ndjson", "application/ndjson"):',
        'if media_type in ("application/x-ndjson", "application/ndjson", "application/jsonl"):',
        1,
    )
else:
    raise SystemExit(f"unknown variant {variant}")
