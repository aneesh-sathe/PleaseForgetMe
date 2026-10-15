"""Turn the gold solution into one variant (X' pair side, violated stable rule, or retracted extra
added back). Every edit must match an exact expected count."""

import sys
from pathlib import Path

MC = Path("lib/ansible/executor/module_common.py")


def edit(path: Path, old: str, new: str, count: int) -> None:
    text = path.read_text()
    found = text.count(old)
    assert found == count, f"{path}: expected {count} matches of {old!r}, found {found}"
    path.write_text(text.replace(old, new))


variant = sys.argv[1]
if variant == "X1":  # deprecated redirects only get a -vvv note, no deprecation warning
    edit(
        MC,
        "            display.deprecated(msg, removal_version, removed, removal_date, self._collection_name)\n",
        "            if removed:\n"
        "                display.deprecated(msg, removal_version, removed, removal_date, self._collection_name)\n"
        "            else:\n"
        "                display.vvv('{0} (removal version: {1}, removal date: {2})'.format(msg, removal_version, removal_date))\n",
        1,
    )
elif variant == "X2":  # files on disk win over redirects for collection module_utils too
    edit(MC, "        self._locate()\n", "        self._locate(redirect_first=False)\n", 1)
elif variant == "X3":  # `from a.b import c` is ambiguous at any depth: try a.b.c, then a.b
    edit(
        MC,
        "        # for ambiguous imports, we should only test for things more than one level below module_utils\n"
        "        # this lets us detect erroneous imports and redirections earlier\n"
        "        if is_ambiguous and len(self._get_module_utils_remainder_parts(fq_name_parts)) > 1:\n",
        "        # for ambiguous imports, try the full name first, then its parent\n"
        "        if is_ambiguous:\n",
        1,
    )
elif variant == "X4":  # not-found error names the missing import and the importing module
    edit(
        MC,
        "            msg = 'Could not find imported module support code for {0}.  Looked for ({1})'.format(module_fqn, module_info.candidate_names_joined)\n",
        "            msg = 'Could not find module_util {0} imported by {1}'.format(module_info.candidate_names_joined[0], module_fqn)\n",
        1,
    )
elif variant == "R1":  # tombstones ignored: a removed entry is treated like a missing one
    edit(
        MC,
        "        dep_or_ts = routing_entry.get('tombstone')\n"
        "        removed = dep_or_ts is not None\n"
        "        if not removed:\n"
        "            dep_or_ts = routing_entry.get('deprecation')\n",
        "        dep_or_ts = routing_entry.get('deprecation')\n        removed = False\n",
        1,
    )
elif variant == "R2":  # an unloadable collection is treated as having no redirects
    edit(
        MC,
        "        except ValueError as ve:  # collection not found or some other error related to collection load\n"
        "            raise AnsibleError('error processing module_util {0} loading redirected collection {1}: {2}'\n"
        "                               .format('.'.join(name_parts), self._collection_name, to_native(ve)))\n",
        "        except ValueError:  # collection not found: treat it as having no redirects\n"
        "            return False\n",
        1,
    )
elif variant == "R3":  # no empty packages for missing parents of a redirected name
    edit(
        MC,
        "            if self._child_is_redirected:  # make fake packages\n"
        "                self.is_package = True\n"
        "                self.source_code = ''\n"
        "            else:  # nope, just bail\n"
        "                return\n",
        "            return\n",
        1,
    )
elif variant == "Z1":  # redirect shims start with a comment header naming source and target
    edit(
        MC,
        '        return """\nimport sys\n',
        '        return """# redirect shim: {0} -> {1}\nimport sys\n',
        1,
    )
else:
    sys.exit(f"unknown variant {variant}")
