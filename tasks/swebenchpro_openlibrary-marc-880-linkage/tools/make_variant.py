"""Turn the gold solution into one variant (X' for a pair, or a violated stable rule / the
retracted extra for alt patches). Every edit must match an exact expected count."""

import sys
from pathlib import Path

PARSE = Path("openlibrary/catalog/marc/parse.py")


def edit(path: Path, old: str, new: str, count: int) -> None:
    text = path.read_text()
    found = text.count(old)
    assert found == count, f"{path}: expected {count} matches of {old!r}, found {found}"
    path.write_text(text.replace(old, new))


GOLD_IMPRINT_FIELDS = """    fields = (
        rec.get_fields('260')
        or rec.get_fields('264')[:1]
        or [link for link in [rec.get_linkage('260', '880')] if link]
    )
"""
GOLD_ALT_NAME = """            if alt_name := link.get_subfield_values('a'):
                author['alternate_names'] = [name_from_list(alt_name)]
"""

variant = sys.argv[1]
if variant == "X1":  # the original script wins: author name and linked imprint come from the 880
    edit(
        PARSE,
        GOLD_ALT_NAME,
        """            if alt_name := link.get_subfield_values('a'):
                author['alternate_names'] = [author['name']]
                author['name'] = name_from_list(alt_name)
                if 'personal_name' in author:
                    author['personal_name'] = author['name']
""",
        1,
    )
    edit(
        PARSE,
        GOLD_IMPRINT_FIELDS,
        """    def original_script(tag: str, found: list[MarcFieldBase]) -> list[MarcFieldBase]:
        out = []
        for f in found:
            link = f.get_subfield_values('6')
            alt = rec.get_linkage(tag, link[0]) if link else None
            out.append(alt or f)
        return out

    fields = (
        original_script('260', rec.get_fields('260'))
        or original_script('264', rec.get_fields('264')[:1])
        or [link for link in [rec.get_linkage('260', '880')] if link]
    )
""",
        1,
    )
elif variant == "X2":  # the subtitle comes only from the 245, never from the 880
    edit(
        PARSE,
        """    elif alternate:
        subtitle = alternate.get_subfield_values('bnps')
        if subtitle:
            ret['subtitle'] = title_from_list(subtitle, delim=' : ')
""",
        "",
        1,
    )
elif variant == "X3":  # alternate names only for the main entry (100)
    edit(
        PARSE,
        "    if '6' in contents:  # alternate script name exists\n",
        "    if '6' in contents and tag == '100':  # alternate script name exists\n",
        1,
    )
elif variant == "X4":  # the romanized title is not kept in other_titles
    edit(PARSE, "        ret['other_titles'] = [title]\n", "", 1)
elif variant == "R1":  # 880 values are used raw, not cleaned like their romanized counterparts
    edit(
        PARSE,
        "        ret['title'] = title_from_list(list(alternate.get_subfield_values('a')))\n",
        "        ret['title'] = ' '.join(alternate.get_subfield_values('a'))\n",
        1,
    )
    edit(
        PARSE,
        "            ret['subtitle'] = title_from_list(subtitle, delim=' : ')\n",
        "            ret['subtitle'] = ' : '.join(subtitle)\n",
        1,
    )
    edit(
        PARSE,
        "                author['alternate_names'] = [name_from_list(alt_name)]\n",
        "                author['alternate_names'] = [' '.join(alt_name)]\n",
        1,
    )
    edit(
        PARSE,
        GOLD_IMPRINT_FIELDS,
        GOLD_IMPRINT_FIELDS
        + """    if not (rec.get_fields('260') or rec.get_fields('264')):
        publisher_name = publish_place = str.strip
""",
        1,
    )
elif variant == "R2":  # the statement of responsibility comes from the 880 when it has one
    edit(
        PARSE,
        "        ret['by_statement'] = remove_trailing_dot(' '.join(contents['c']))\n",
        "        ret['by_statement'] = remove_trailing_dot(' '.join(contents['c']))\n"
        "    if alternate and (alt_c := alternate.get_subfield_values('c')):\n"
        "        ret['by_statement'] = remove_trailing_dot(' '.join(alt_c))\n",
        1,
    )
elif variant == "Z1":  # log a warning naming the tag whenever a value is taken from an 880
    edit(PARSE, "import re\n", "import logging\nimport re\n", 1)
    edit(
        PARSE,
        "DNB_AGENCY_CODE = 'DE-101'\n",
        "logger = logging.getLogger(__name__)\nDNB_AGENCY_CODE = 'DE-101'\n",
        1,
    )
    edit(
        PARSE,
        "    if alternate:\n        ret['title'] = title_from_list",
        "    if alternate:\n        logger.warning('Using 880 alternate script for 245')\n"
        "        ret['title'] = title_from_list",
        1,
    )
    edit(
        PARSE,
        "            if alt_name := link.get_subfield_values('a'):\n",
        "            if alt_name := link.get_subfield_values('a'):\n"
        "                logger.warning('Using 880 alternate script for %s', tag)\n",
        1,
    )
    edit(
        PARSE,
        GOLD_IMPRINT_FIELDS,
        GOLD_IMPRINT_FIELDS
        + """    if not (rec.get_fields('260') or rec.get_fields('264')) and fields:
        logger.warning('Using 880 alternate script for 260')
""",
        1,
    )
else:
    raise SystemExit(f"unknown variant {variant}")
