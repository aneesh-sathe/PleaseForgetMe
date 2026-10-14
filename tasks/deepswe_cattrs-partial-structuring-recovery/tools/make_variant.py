"""Turn the gold solution into one X' variant. Every edit must match an exact expected count."""

import sys
from pathlib import Path

PARTIAL = Path("src/cattrs/partial.py")


def edit(path, old, new, count):
    text = path.read_text()
    found = text.count(old)
    assert found == count, f"{path}: expected {count} matches of {old!r}, found {found}"
    path.write_text(text.replace(old, new))


variant = sys.argv[1]
if variant == "X1":  # forbid_extra_keys: input with unexpected keys gives value None
    edit(
        PARTIAL,
        "def partial_structure(\n    converter: BaseConverter,",
        "def _partial_structure_impl(\n    converter: BaseConverter,",
        1,
    )
    edit(
        PARTIAL,
        "def _partial_structure_fallback(\n",
        '''def partial_structure(
    converter: BaseConverter,
    data: Any,
    cl: type[T],
) -> PartialResult[T]:
    """Structure data into a class, returning a partial result on validation errors."""
    result = _partial_structure_impl(converter, data, cl)
    if getattr(converter, "forbid_extra_keys", False) and isinstance(data, dict):
        if is_typeddict(cl):
            from typing import get_type_hints

            known = set(get_type_hints(cl))
        else:
            known = {_get_field_key(f, converter) for f in _get_structuring_fields(cl)}
        if set(data) - known:
            # Unexpected keys: honor forbid_extra_keys and give no value.
            return dataclasses.replace(result, value=None, is_complete=False)
    return result


def _partial_structure_fallback(
''',
        1,
    )
elif variant == "X2":  # collections keep the elements that structure, drop the bad ones
    edit(
        PARTIAL,
        "from typing import TYPE_CHECKING, Any, Generic, Optional, TypeVar\n",
        "from typing import TYPE_CHECKING, Any, Generic, Optional, TypeVar, get_args, get_origin\n",
        1,
    )
    edit(
        PARTIAL,
        "def _try_nested_partial_structure(\n",
        '''def _salvage_collection(
    converter: BaseConverter,
    data: Any,
    field_type: Any,
) -> tuple[Any, bool]:
    """Keep the elements of a list or dict field that structure; drop the bad ones."""
    origin, args = get_origin(field_type), get_args(field_type)
    if origin is list and isinstance(data, list):
        (item_type,) = args or (Any,)
        items = []
        for item in data:
            try:
                items.append(converter.structure(item, item_type))
            except Exception:
                pass
        return items, True
    if origin is dict and isinstance(data, dict):
        key_type, value_type = args or (Any, Any)
        mapping = {}
        for key, value in data.items():
            try:
                mapping[converter.structure(key, key_type)] = converter.structure(
                    value, value_type
                )
            except Exception:
                pass
        return mapping, True
    return None, False


def _try_nested_partial_structure(
''',
        1,
    )
    edit(
        PARTIAL,
        '    """Try to recursively partial structure a nested type."""\n'
        "    if not isinstance(data, dict):\n",
        '    """Try to recursively partial structure a nested type."""\n'
        "    salvaged, salvaged_ok = _salvage_collection(converter, data, field_type)\n"
        "    if salvaged_ok:\n"
        "        return salvaged, True\n"
        "    if not isinstance(data, dict):\n",
        1,
    )
    edit(
        PARTIAL,
        "        if fkey not in data or not isinstance(data[fkey], dict):\n"
        "            continue\n"
        "        field_type = field_types.get(field_name)\n",
        "        if fkey not in data:\n"
        "            continue\n"
        "        field_type = field_types.get(field_name)\n"
        "        if _salvage_collection(converter, data[fkey], field_type)[1]:\n"
        "            can_partial.add(field_name)\n"
        "            continue\n"
        "        if not isinstance(data[fkey], dict):\n"
        "            continue\n",
        1,
    )
    edit(
        PARTIAL,
        "            failed_fields.add(key)\n            per_field_errors[key] = field_exc\n",
        "            failed_fields.add(key)\n"
        "            per_field_errors[key] = field_exc\n"
        "            salvaged, salvaged_ok = _salvage_collection(converter, data[key], hints[key])\n"
        "            if salvaged_ok:\n"
        "                result_dict[key] = salvaged\n",
        1,
    )
    edit(
        PARTIAL,
        "    if failed_fields & required_keys:\n",
        "    if (failed_fields & required_keys) - set(result_dict):\n",
        1,
    )
elif variant == "X3":  # refine merges data over the input, so any field can be corrected
    edit(
        PARTIAL,
        "        Successfully structured fields from the original result are preserved.\n"
        "        Only data for fields in failed_fields is used from the new data dict.\n",
        "        data is merged over the original input, so any field can be corrected.\n",
        1,
    )
    edit(
        PARTIAL,
        "            for field_name in data:\n"
        "                if field_name in self.failed_fields:\n"
        "                    alias_key = name_to_key.get(field_name, field_name)\n"
        "                    if alias_key != field_name and alias_key in merged:\n"
        "                        del merged[alias_key]\n"
        "                    merged[alias_key] = data[field_name]\n",
        "            for field_name in data:\n"
        "                alias_key = name_to_key.get(field_name, field_name)\n"
        "                if alias_key != field_name and alias_key in merged:\n"
        "                    del merged[alias_key]\n"
        "                merged[alias_key] = data[field_name]\n",
        1,
    )
    edit(
        PARTIAL,
        "            for key in data:\n"
        "                if key in self.failed_fields:\n"
        "                    merged[key] = data[key]\n",
        "            for key in data:\n                merged[key] = data[key]\n",
        1,
    )
elif variant == "X4":  # refine on a complete result raises ValueError
    edit(
        PARTIAL,
        "        if self.is_complete:\n            return self\n",
        "        if self.is_complete:\n"
        '            raise ValueError("Cannot refine a complete result")\n',
        1,
    )
elif variant == "R1":  # alt: a TypedDict still gets a value when a required key fails
    edit(
        PARTIAL,
        "        required_failed = failed_fields & required_keys\n",
        "        required_failed: set[str] = set()\n",
        1,
    )
    edit(
        PARTIAL,
        "    if failed_fields & required_keys:\n"
        "        return _make_result(\n"
        "            converter, cl, data,\n"
        "            structured_fields=successful_fields,\n"
        "            failed_fields=failed_fields,\n"
        "            error_map=per_field_errors,\n"
        "        )\n"
        "\n",
        "",
        1,
    )
elif variant == "R2":  # alt: TypedDicts give up when detailed_validation is off
    edit(
        PARTIAL,
        "        # Non-ClassValidationError: fall back to per-field probing.\n"
        "        return _typeddict_fallback(\n"
        "            converter, data, cl, hints, required_keys, all_keys,\n"
        "            missing_required_keys\n"
        "        )\n",
        "        # Non-ClassValidationError (detailed_validation=False): no per-field results.\n"
        "        return _make_result(converter, cl, data, failed_fields=input_keys & all_keys)\n",
        1,
    )
elif variant == "R3":  # alt: refine merges corrections into the original result's input
    edit(
        PARTIAL,
        "        merged = dict(self._data) if isinstance(self._data, dict) else {}\n",
        "        merged = self._data if isinstance(self._data, dict) else {}\n",
        1,
    )
elif variant == "Z1":  # alt: refine also takes the corrections as keyword arguments
    edit(
        PARTIAL,
        "    def refine(self, data: dict) -> PartialResult[T]:\n",
        "    def refine(self, data: Optional[dict] = None, **fields: Any) -> PartialResult[T]:\n",
        1,
    )
    edit(
        PARTIAL,
        "        if self.is_complete:\n            return self\n",
        "        data = {**(data or {}), **fields}\n        if self.is_complete:\n            return self\n",
        1,
    )
else:
    raise SystemExit(f"unknown variant {variant}")
