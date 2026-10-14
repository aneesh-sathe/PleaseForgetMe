"""Turn the gold solution into one X' variant. Every edit must match an exact expected count."""

import sys
from pathlib import Path

STORE = Path("httpx/_cookie_store.py")


def edit(path: Path, old: str, new: str, count: int) -> None:
    text = path.read_text()
    found = text.count(old)
    assert found == count, f"{path}: expected {count} matches of {old!r}, found {found}"
    path.write_text(text.replace(old, new))


variant = sys.argv[1]
if variant == "X1":  # valueless Domain/Max-Age/Expires: ignore the attribute only
    edit(
        STORE,
        '            if k_l == "domain":\n                domain_present = True\n                if not v_s:\n                    return\n',
        '            if k_l == "domain":\n                if not v_s:\n                    continue\n                domain_present = True\n',
        1,
    )
    edit(
        STORE,
        '                if v_s == "":\n                    return\n',
        '                if v_s == "":\n                    continue\n',
        2,
    )
elif variant == "X2":  # a Set-Cookie with an empty value deletes the cookie instead of storing it
    edit(
        STORE,
        "        else:\n            expires_at = None\n\n        self._set_cookie(\n",
        "        else:\n            expires_at = None\n\n"
        '        if value == "":\n'
        "            self._delete_exact(name=name, domain=cookie_domain, path=cookie_path)\n"
        "            return\n\n"
        "        self._set_cookie(\n",
        1,
    )
elif variant == "X3":  # cookies are sent in the order they were stored, oldest first
    edit(
        STORE,
        "        candidates.sort(key=lambda c: (-len(c.path), c.creation_index))\n",
        "        candidates.sort(key=lambda c: c.creation_index)\n",
        1,
    )
elif variant == "X4":  # Secure cookies also go over plain http to localhost
    edit(
        STORE,
        '            if cookie.secure and scheme != "https":\n',
        '            if cookie.secure and scheme != "https" and host != "localhost":\n',
        1,
    )
else:
    raise SystemExit(f"unknown variant {variant}")
