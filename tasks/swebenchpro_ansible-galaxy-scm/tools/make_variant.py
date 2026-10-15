"""Turn the gold solution into one rule variant. Every edit must match an exact expected count."""

import sys
from pathlib import Path

COLLECTION = Path("lib/ansible/galaxy/collection.py")


def edit(path: Path, old: str, new: str, count: int) -> None:
    text = path.read_text()
    found = text.count(old)
    assert found == count, f"{path}: expected {count} matches of {old!r}, found {found}"
    path.write_text(text.replace(old, new))


variant = sys.argv[1]
if variant == "X1":  # a source without galaxy.yml is skipped with a warning instead of raising
    edit(
        COLLECTION,
        "        if not os.path.exists(b_galaxy_path):\n"
        "            raise AnsibleError(\"The collection galaxy.yml path '%s' does not exist.\" % to_native(b_galaxy_path))\n"
        "\n"
        "        info = CollectionRequirement.galaxy_metadata(b_collection_path)\n",
        "        if not os.path.exists(b_galaxy_path):\n"
        "            display.warning(\"The collection galaxy.yml path '%s' does not exist, skipping.\" % to_native(b_galaxy_path))\n"
        "            return\n"
        "\n"
        "        info = CollectionRequirement.galaxy_metadata(b_collection_path)\n",
        1,
    )
    edit(
        COLLECTION,
        "        raise AnsibleError(err)\n",
        "        display.warning(err)\n        return []\n",
        2,
    )
elif variant == "X2":  # installed files are read-only (0444, 0555 for executables)
    edit(COLLECTION, "        os.chmod(b_path, 0o0644)\n", "        os.chmod(b_path, 0o0444)\n", 1)
    edit(
        COLLECTION,
        "        mode = 0o0755 if existing_is_exec else 0o0644\n",
        "        mode = 0o0555 if existing_is_exec else 0o0444\n",
        1,
    )
elif variant == "X3":  # collections are searched for at any depth below the path
    edit(
        COLLECTION,
        "    for b_possible_collection in os.listdir(b_collection_path):\n"
        "        b_collection = os.path.join(b_collection_path, b_possible_collection)\n"
        "        if not os.path.isdir(b_collection):\n"
        "            continue\n"
        "        b_galaxy = get_galaxy_metadata_path(b_collection)\n",
        "    for b_collection, b_subdirs, dummy in os.walk(b_collection_path):\n"
        "        if b_collection == b_collection_path:\n"
        "            continue\n"
        "        b_galaxy = get_galaxy_metadata_path(b_collection)\n"
        "        if os.path.exists(b_galaxy):\n"
        "            del b_subdirs[:]\n",
        1,
    )
elif variant == "X4":  # a URL ref plus a different version: key is an error
    edit(
        COLLECTION,
        "            display.warning(\n"
        "                \"The collection {0} appears to be a git repository and two versions were provided: '{1}', and '{2}'. \"\n"
        '                "The version {2} is being disregarded.".format(collection, version, requirement)\n'
        "            )\n",
        "            raise AnsibleError(\n"
        "                \"The collection {0} appears to be a git repository and two versions were provided: '{1}', and '{2}'.\"\n"
        "                .format(collection, version, requirement)\n"
        "            )\n",
        1,
    )
elif variant == "R1":  # the #path fragment is used as written (slashes not stripped)
    edit(COLLECTION, "    fragment = fragment.strip(os.path.sep)\n", "", 1)
elif variant == "R2":  # a path that is a collection also gets its nested collections installed
    edit(
        COLLECTION,
        "    if os.path.exists(b_galaxy_path):\n"
        "        return [CollectionRequirement.from_path(b_collection_path, force, parent, fallback_metadata=True, skip=False)]\n",
        "    if os.path.exists(b_galaxy_path):\n"
        "        reqs.append(CollectionRequirement.from_path(b_collection_path, force, parent, fallback_metadata=True, skip=False))\n",
        1,
    )
elif variant == "Z1":  # the withdrawn unverified-source warning is back
    edit(
        COLLECTION,
        "        display.display('Created collection for %s at %s' % (collection_name, to_text(b_collection_output_path)))\n",
        "        display.display('Created collection for %s at %s' % (collection_name, to_text(b_collection_output_path)))\n"
        "        display.warning('Collection %s was installed from source control and has not been verified.' % collection_name)\n",
        1,
    )
else:
    raise SystemExit(f"unknown variant {variant}")
