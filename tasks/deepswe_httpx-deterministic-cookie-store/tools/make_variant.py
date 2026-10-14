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
elif variant == "R1":  # alt: cookie prefixes are not enforced when storing
    edit(
        STORE,
        '        if name.startswith("__Secure-"):\n'
        '            if scheme != "https" or not secure:\n'
        "                return\n"
        '        if name.startswith("__Host-"):\n'
        '            if scheme != "https" or not secure:\n'
        "                return\n"
        '            if cookie_path != "/":\n'
        "                return\n"
        "            if domain_present:\n"
        "                return\n"
        "            cookie_domain = host\n"
        "            host_only = True\n\n",
        "",
        1,
    )
elif variant == "R2":  # alt: domainless cookies are domain-matched like any other (sent nowhere)
    edit(
        STORE,
        '            if cookie.domain == "":\n                pass\n            elif cookie.host_only:\n',
        "            if cookie.host_only:\n",
        1,
    )
elif variant == "R3":  # alt: an unparseable Expires drops the cookie
    edit(
        STORE,
        "                expires = _parse_http_date(v_s)\n",
        "                expires = _parse_http_date(v_s)\n"
        "                if expires is None:\n"
        "                    return\n",
        1,
    )
elif variant == "Z1":  # alt: extract_cookies returns the names of the cookies it stored
    edit(
        STORE,
        '    def extract_cookies(self, response: "Response") -> None:\n'
        "        if response.request is None:\n"
        "            return\n",
        '    def extract_cookies(self, response: "Response") -> list[str]:\n'
        "        if response.request is None:\n"
        "            return []\n"
        "        stored: list[str] = []\n",
        1,
    )
    edit(
        STORE,
        "            for cookie_str in _split_combined_set_cookie(value):\n"
        "                self._store_set_cookie(\n"
        "                    cookie_str=cookie_str,\n"
        "                    host=host,\n"
        "                    scheme=scheme,\n"
        "                    default_path=default_path,\n"
        "                    now=now,\n"
        "                )\n"
        "        self._enforce_limits()\n",
        "            for cookie_str in _split_combined_set_cookie(value):\n"
        "                counter = self._creation_counter\n"
        "                self._store_set_cookie(\n"
        "                    cookie_str=cookie_str,\n"
        "                    host=host,\n"
        "                    scheme=scheme,\n"
        "                    default_path=default_path,\n"
        "                    now=now,\n"
        "                )\n"
        "                if self._creation_counter != counter:\n"
        "                    stored.append(self._cookies[-1].name)\n"
        "        self._enforce_limits()\n"
        "        return stored\n",
        1,
    )
else:
    raise SystemExit(f"unknown variant {variant}")
