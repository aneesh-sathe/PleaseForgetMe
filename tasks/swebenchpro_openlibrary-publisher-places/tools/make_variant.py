"""Turn the gold solution into one X' (or alt) variant. Every edit must match an exact expected count."""

import sys
from pathlib import Path

UTILS = Path("openlibrary/plugins/upstream/utils.py")


def edit(path: Path, old: str, new: str, count: int) -> None:
    text = path.read_text()
    found = text.count(old)
    assert found == count, f"{path}: expected {count} matches of {old!r}, found {found}"
    path.write_text(text.replace(old, new))


variant = sys.argv[1]
if variant == "X1":  # the pair splitter splits at the first colon; the rest is the publisher
    edit(UTILS, '    pairs = pair.split(":")\n', '    pairs = pair.split(":", 1)\n', 1)
elif variant == "X2":  # the pair splitter removes square brackets from both halves
    for i, name in ((0, "location"), (1, "publisher")):
        edit(
            UTILS,
            f"        {name} = pairs[{i}].strip(STRIP_CHARS)\n",
            f"        {name} = (\n            pairs[{i}]\n"
            "            .translate({ord(char): None for char in REPLACE_CHARS})\n"
            "            .strip(STRIP_CHARS)\n        )\n",
            1,
        )
elif variant == "X3":  # a segment with two colons is skipped; parsing continues after it
    edit(
        UTILS,
        '            if part.count(":") > 1:\n                break\n',
        '            if part.count(":") > 1:\n'
        "                last_placed_index = index + 1\n                continue\n",
        1,
    )
elif variant == "X4":  # without a colon, a comma separates place and publisher
    edit(
        UTILS,
        "    # Fall back to making the input a list returning that and an empty location.\n",
        '    if "," in loc_pub:\n'
        '        place, _, name = loc_pub.partition(",")\n'
        "        place, name = place.strip(STRIP_CHARS), name.strip(STRIP_CHARS)\n"
        "        if place and name:\n"
        "            return ([place], [name])\n\n"
        "    # Fall back to making the input a list returning that and an empty location.\n",
        1,
    )
elif variant == "R1":  # names are trimmed of whitespace only (commas and quotes stay)
    edit(UTILS, 'STRIP_CHARS = ",\'\\" "\n', 'STRIP_CHARS = " "\n', 1)
elif variant == "R2":  # the parser no longer removes square brackets
    edit(
        UTILS,
        "    loc_pub = loc_pub.translate({ord(char): None for char in REPLACE_CHARS})\n\n",
        "",
        1,
    )
elif variant == "R3":  # "Place of publication not identified" is not removed
    edit(
        UTILS,
        '    if "Place of publication not identified" in loc_pub:\n'
        '        loc_pub = loc_pub.replace("Place of publication not identified", "")\n\n',
        "",
        1,
    )
elif variant == "Z1":  # the withdrawn whitespace collapsing is back, in the splitter and the parser
    edit(
        UTILS,
        "        return (location, publisher)\n",
        '        return (" ".join(location.split()), " ".join(publisher.split()))\n',
        1,
    )
    edit(
        UTILS,
        '    return ("", pair.strip(STRIP_CHARS))\n',
        '    return ("", " ".join(pair.strip(STRIP_CHARS).split()))\n',
        1,
    )
    edit(
        UTILS,
        "                    locations.append(place.strip(STRIP_CHARS))\n",
        '                    locations.append(" ".join(place.strip(STRIP_CHARS).split()))\n',
        1,
    )
    edit(
        UTILS,
        "    return ([], [loc_pub.strip(STRIP_CHARS)])\n",
        '    return ([], [" ".join(loc_pub.strip(STRIP_CHARS).split())])\n',
        1,
    )
else:
    raise SystemExit(f"unknown variant {variant}")
