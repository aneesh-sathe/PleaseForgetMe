"""Turn the gold solution into one X' (or alt) variant. Every edit must match an exact expected count."""

import sys
from pathlib import Path

LOAD_BOOK = Path("openlibrary/catalog/add_book/load_book.py")
MODELS = Path("openlibrary/core/models.py")

KEY_BLOCK = (
    "    # Look for OL ID first.\n"
    '    if (key := author.get("key")) and (record := web.ctx.site.get(key)):\n'
    "        # Always match on OL ID, even if remote identifiers don't match.\n"
    "        return get_redirected_authors([record])\n"
    "\n"
)
FALLBACK = "    # Fall back to name/date matching, which we did before introducing identifiers.\n"


def edit(path: Path, old: str, new: str, count: int) -> None:
    text = path.read_text()
    found = text.count(old)
    assert found == count, f"{path}: expected {count} matches of {old!r}, found {found}"
    path.write_text(text.replace(old, new))


variant = sys.argv[1]
if variant == "X1":  # identifiers are tried before the OL key
    edit(
        LOAD_BOOK,
        KEY_BLOCK + "    # Try other identifiers next.\n",
        "    # Try identifiers first.\n",
        1,
    )
    edit(
        LOAD_BOOK,
        FALLBACK,
        "    # Then the OL ID.\n"
        '    if (key := author.get("key")) and (record := web.ctx.site.get(key)):\n'
        "        return get_redirected_authors([record])\n"
        "\n" + FALLBACK,
        1,
    )
elif variant == "X2":  # an identifier tie goes to the newest record (highest OL number)
    edit(
        LOAD_BOOK,
        "# If there's a tie, prioritize lower OL ID",
        "# If there's a tie, prioritize higher OL ID",
        1,
    )
    edit(
        LOAD_BOOK,
        "                    extract_numeric_id_from_olid(a.key),\n",
        "                    -int(extract_numeric_id_from_olid(a.key)),\n",
        1,
    )
elif variant == "X3":  # an OL key we don't have raises a ValueError naming the key
    edit(
        LOAD_BOOK,
        '    if (key := author.get("key")) and (record := web.ctx.site.get(key)):\n'
        "        # Always match on OL ID, even if remote identifiers don't match.\n",
        '    if key := author.get("key"):\n'
        "        if not (record := web.ctx.site.get(key)):\n"
        '            raise ValueError(f"Unknown Open Library author key: {key}")\n'
        "        # Always match on OL ID, even if remote identifiers don't match.\n",
        1,
    )
elif variant == "X4":  # new author candidates do not carry remote_ids
    edit(
        LOAD_BOOK,
        "        'date',\n        'remote_ids',\n    ):\n",
        "        'date',\n    ):\n",
        1,
    )
elif variant == "R1":  # a conflicting identifier is skipped instead of raising
    edit(
        MODELS,
        "                    # For now, cause an error so we can see when/how often this happens\n"
        "                    raise AuthorRemoteIdConflictError(\n"
        '                        f"Conflicting remote IDs for author {self.key}: {output[identifier]} vs {incoming_ids[identifier]}"\n'
        "                    )\n",
        "                    # Keep the existing value and skip the conflicting one.\n"
        "                    continue\n",
        1,
    )
elif variant == "R2":  # identifier matches are ranked by OL number only, not by shared identifiers
    edit(
        LOAD_BOOK,
        "                    # First sort by number of matches desc\n"
        "                    -1 * a.merge_remote_ids(remote_ids)[1],\n",
        "",
        1,
    )
elif variant == "R3":  # identifiers that match nobody end the search (no name/date fallback)
    edit(
        LOAD_BOOK,
        "            return [selected_match]\n\n" + FALLBACK,
        "            return [selected_match]\n        return []\n\n" + FALLBACK,
        1,
    )
elif variant == "Z1":  # the withdrawn case/whitespace normalization of identifier values is back
    edit(
        MODELS,
        "                if output[identifier] != incoming_ids[identifier]:\n",
        "                if (\n"
        "                    output[identifier].strip().casefold()\n"
        "                    != incoming_ids[identifier].strip().casefold()\n"
        "                ):\n",
        1,
    )
else:
    raise SystemExit(f"unknown variant {variant}")
