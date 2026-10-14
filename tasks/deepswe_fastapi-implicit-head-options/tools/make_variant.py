"""Turn the gold solution into one X' variant. Every edit must match an exact expected count."""

import sys
from pathlib import Path

ROUTING = Path("fastapi/routing.py")
MIDDLEWARE = Path("fastapi/middleware/methods.py")


def edit(path: Path, old: str, new: str, count: int) -> None:
    text = path.read_text()
    found = text.count(old)
    assert found == count, f"{path}: expected {count} matches of {old!r}, found {found}"
    path.write_text(text.replace(old, new))


variant = sys.argv[1]
if variant == "X1":  # OPTIONS methods (payload and Allow) are listed alphabetically
    edit(
        ROUTING,
        "    ordered_methods = [method for method in _METHOD_ORDER if method in normalized_methods]\n"
        "    remaining_methods = sorted(normalized_methods - set(_METHOD_ORDER))\n"
        "    return ordered_methods + remaining_methods\n",
        "    return sorted(normalized_methods)\n",
        1,
    )
elif variant == "X2":  # OPTIONS methods list only declared methods, not the implicit HEAD
    edit(
        ROUTING,
        "            self.routes.append(self._create_implicit_head_route(head_source_route))\n"
        '            explicit_methods.add("HEAD")\n',
        "            self.routes.append(self._create_implicit_head_route(head_source_route))\n",
        1,
    )
elif variant == "X3":  # OPTIONS operations are the OpenAPI path item as is (head/options kept)
    edit(
        ROUTING,
        "    operations = {\n"
        "        method: operation\n"
        "        for method, operation in path_item.items()\n"
        '        if method.lower() not in {"head", "options"}\n'
        "    }\n",
        "    operations = dict(path_item)\n",
        1,
    )
elif variant == "X4":  # the middleware counts every HEAD/OPTIONS request, explicit routes too
    edit(
        MIDDLEWARE,
        '        implicit_method = getattr(route, "implicit_method", None)\n',
        '        implicit_method = scope.get("method")\n',
        1,
    )
else:
    raise SystemExit(f"unknown variant {variant}")
