"""Turn the gold solution into one variant (X' or alt). Every edit asserts its exact match count."""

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
# Alt patches (ADR-0012): gold with one stable rule violated, or the retracted extra added back.
elif variant == "R1":  # a send blocked by flow control raises EOFError instead of TimeoutError
    edit(
        MUX,
        'raise TimeoutError("Send blocked by flow control")',
        'raise EOFError("Send blocked by flow control")',
        2,
    )
elif variant == "R2":  # large sends are split into 16-bit frames, each counted in frames_sent
    edit(
        MUX,
        "            self._mux._send_frame(self._channel_id, OPCODE_DATA, data)\n"
        "            self._bytes_sent += len(data)\n"
        "            self._frames_sent += 1\n",
        "            for i in range(0, max(len(data), 1), 0xFFFF):  # b'' still sends one frame\n"
        "                chunk = data[i:i + 0xFFFF]\n"
        "                self._mux._send_frame(self._channel_id, OPCODE_DATA, chunk)\n"
        "                self._bytes_sent += len(chunk)\n"
        "                self._frames_sent += 1\n",
        1,
    )
elif variant == "R3":  # under_low_water only strictly below the low mark
    edit(
        BUFFER,
        "        return self.size <= self._low_water\n",
        "        return self.size < self._low_water\n",
        1,
    )
elif variant == "Z1":  # stats also carry an opened_at timestamp
    edit(MUX, "import threading\n", "import threading\nimport time\n", 1)
    edit(
        MUX,
        "        self._frames_received = 0\n",
        "        self._frames_received = 0\n        self._opened_at = time.time()\n",
        1,
    )
    edit(
        MUX,
        "            'frames_received': self._frames_received,\n        }",
        "            'frames_received': self._frames_received,\n"
        "            'opened_at': self._opened_at,\n        }",
        1,
    )
else:
    raise SystemExit(f"unknown variant {variant}")
