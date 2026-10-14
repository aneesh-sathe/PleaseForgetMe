"""Turn the gold solution into one X' variant. Every edit must match an exact expected count."""

import re
import sys
from pathlib import Path

MUX, BUFFER = Path("pwnlib/tubes/mux.py"), Path("pwnlib/tubes/buffer.py")


def edit(path, old, new, count, regex=False):
    text = path.read_text()
    found = len(re.findall(old, text)) if regex else text.count(old)
    assert found == count, f"{path}: expected {count} matches of {old!r}, found {found}"
    text = re.sub(old, new, text) if regex else text.replace(old, new)
    path.write_text(text)


variant = sys.argv[1]
if variant == "X1":  # default water marks are 64 KiB high, 16 KiB low
    edit(
        MUX, "DEFAULT_HIGH_WATER = 1 << 20   # 1 MiB", "DEFAULT_HIGH_WATER = 1 << 16   # 64 KiB", 1
    )
    edit(
        MUX,
        "DEFAULT_LOW_WATER = 1 << 18    # 256 KiB",
        "DEFAULT_LOW_WATER = 1 << 14    # 16 KiB",
        1,
    )
    edit(MUX, "pause (default 1 MiB).", "pause (default 64 KiB).", 1)
    edit(MUX, "resume (default 256 KiB).", "resume (default 16 KiB).", 1)
elif variant == "X2":  # the low mark must be strictly below the high mark (equal is rejected)
    edit(
        MUX,
        "        if low_water_mark > high_water_mark:\n",
        "        if low_water_mark >= high_water_mark:\n",
        1,
    )
    edit(
        MUX,
        '"low_water_mark (%d) must not exceed high_water_mark (%d)"',
        '"low_water_mark (%d) must be below high_water_mark (%d)"',
        1,
    )
    edit(
        BUFFER,
        "if high is not None and low is not None and low > high:",
        "if high is not None and low is not None and low >= high:",
        1,
    )
    edit(
        BUFFER,
        '"low water mark (%d) must not exceed high water mark (%d)"',
        '"low water mark (%d) must be below high water mark (%d)"',
        1,
    )
elif variant == "X3":  # over the high mark means strictly more than high bytes buffered
    edit(
        BUFFER,
        "        return self.size >= self._high_water\n",
        "        return self.size > self._high_water\n",
        1,
    )
    edit(
        BUFFER,
        "True if the buffer size meets or exceeds the high water mark.",
        "True if the buffer size exceeds the high water mark.",
        1,
    )
elif variant == "X4":  # bytes_received counts bytes the caller has read, not bytes delivered
    edit(MUX, "            self._bytes_received += len(data)\n", "", 1)
    edit(
        MUX,
        r"( +)data = self\._chan_buffer\.get\(numb\)\n",
        r"\1data = self._chan_buffer.get(numb)\n\1self._bytes_received += len(data)\n",
        2,
        regex=True,
    )
else:
    raise SystemExit(f"unknown variant {variant}")
