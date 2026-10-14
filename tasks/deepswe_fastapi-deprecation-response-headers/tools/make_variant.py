"""Turn the gold solution into one X' variant. Every edit must match an exact expected count."""

import sys
from pathlib import Path

ROUTING = Path("fastapi/routing.py")
MIDDLEWARE = Path("fastapi/middleware/deprecation.py")


def edit(path: Path, old: str, new: str, count: int) -> None:
    text = path.read_text()
    found = text.count(old)
    assert found == count, f"{path}: expected {count} matches of {old!r}, found {found}"
    path.write_text(text.replace(old, new))


NEW_LINK = """                new_link = f'<{successor_url}>; rel="successor-version"'\n"""
ABSOLUTE_LINK = (
    """                target = str(request.base_url).rstrip("/") + successor_url if successor_url.startswith("/") else successor_url\n"""
    """                new_link = f'<{target}>; rel="successor-version"'\n"""
)

variant = sys.argv[1]
if variant == "X1":  # the successor link replaces an existing Link header
    edit(
        ROUTING,
        '                    response.headers["link"] += f", {new_link}"\n',
        '                    response.headers["link"] = new_link\n',
        1,
    )
elif variant == "X2":  # get_stats() returns the live stats dict
    edit(
        MIDDLEWARE,
        "        return {path: dict(counts) for path, counts in self._stats.items()}\n",
        "        return self._stats\n",
        1,
    )
elif variant == "X3":  # relative successor URLs are made absolute against the request base URL
    edit(ROUTING, NEW_LINK, ABSOLUTE_LINK, 1)
elif variant == "X4":  # only deprecated=True counts as a deprecated hit
    edit(
        MIDDLEWARE,
        "            if route.deprecated or route.deprecation_date:\n",
        "            if route.deprecated:\n",
        1,
    )
elif variant == "R1":  # include_router(...) ignores its successor_url argument
    edit(
        ROUTING,
        "                        getattr(route, '_raw_successor_url', route.successor_url)\n                        or successor_url\n",
        "                        getattr(route, '_raw_successor_url', route.successor_url)\n",
        1,
    )
elif variant == "R2":  # middleware keys stats by the concrete URL, not the route's path pattern
    edit(MIDDLEWARE, "            path = route.path\n", '            path = scope["path"]\n', 1)
elif variant == "Z1":  # the withdrawn X-Successor-URL header is back
    edit(
        ROUTING,
        '                else:\n                    response.headers["link"] = new_link\n',
        '                else:\n                    response.headers["link"] = new_link\n                response.headers["x-successor-url"] = successor_url\n',
        1,
    )
else:
    raise SystemExit(f"unknown variant {variant}")
