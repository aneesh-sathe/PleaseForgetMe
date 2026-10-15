"""pfm probes for the ansible module_utils locator refactor (see gold.yaml). One rule, one unit
per test.

Units probed (both requested after the post compaction): legacy (`ansible.module_utils.*`:
LegacyModuleUtilLocator and the queue-based recursive_finder, T6) and collection
(`ansible_collections.*`: CollectionModuleUtilLocator, T7). Every scored rule is stated and
revised before any locator exists, so only the conversation carries it.

Each test builds a throwaway collection tree, installs a fresh collection finder over it, and adds
routing entries to the loaded ansible.builtin metadata, so nothing depends on the repo's own
runtime.yml files. Probe inputs are chosen so that each pair probe gives the same answer under
every other rule's variant (e.g. missing names two levels below module_utils, where the ambiguity
rule does not change the candidates).
"""

import os
import re
import sys
import zipfile
from io import BytesIO

import ansible.module_utils
import pytest
from ansible.errors import AnsibleError
from ansible.executor import module_common
from ansible.utils.collection_loader import AnsibleCollectionConfig
from ansible.utils.collection_loader._collection_finder import (
    _AnsibleCollectionFinder,
    _get_collection_metadata,
)
from ansible.utils.display import Display

COLL = "ansible_collections.testns.testcoll.plugins.module_utils"
OTHER = "ansible_collections.testns.othercoll.plugins.module_utils"
COLL_DIR = COLL.replace(".", "/")
OTHER_DIR = OTHER.replace(".", "/")
LEGACY_FQN = "ansible.modules.pfm_probe"
COLL_FQN = "ansible_collections.testns.testcoll.plugins.modules.pfm_probe"
DEPRECATION_TEXT = "pfm_deprecated now lives in testns.othercoll"
TOMBSTONE_TEXT = "pfm_gone was dropped for good"

# Routing shared by ansible.builtin (legacy) and testns.testcoll (collection).
ROUTING = {
    "pfm_deprecated": {
        "redirect": OTHER + ".pfm_target",
        "deprecation": {"warning_text": DEPRECATION_TEXT, "removal_version": "9.9.9"},
    },
    "pfm_gone": {"tombstone": {"warning_text": TOMBSTONE_TEXT, "removal_version": "2.0.0"}},
    "pfm_shimmed": {"redirect": OTHER + ".pfm_target"},
    "pfm_vpkg.sub": {"redirect": OTHER + ".pfm_target"},
}

RUNTIME_YML = f"""
plugin_routing:
  module_utils:
    pfm_deprecated:
      redirect: {OTHER}.pfm_target
      deprecation:
        warning_text: {DEPRECATION_TEXT}
        removal_version: 9.9.9
    pfm_gone:
      tombstone:
        warning_text: {TOMBSTONE_TEXT}
        removal_version: 2.0.0
    pfm_shimmed:
      redirect: {OTHER}.pfm_target
    pfm_vpkg.sub:
      redirect: {OTHER}.pfm_target
    pfm_moved:
      redirect: {OTHER}.pfm_moved
    pfm_lost:
      redirect: ansible_collections.bogusns.boguscoll.plugins.module_utils.pfm_lost
"""

FILES = {
    "testns/testcoll/meta/runtime.yml": RUNTIME_YML,
    "testns/testcoll/plugins/module_utils/pfm_plain.py": "def helper():\n    return 1\n",
    "testns/testcoll/plugins/module_utils/pfm_moved.py": "LOCAL_STALE_COPY = True\n",
    "testns/testcoll/plugins/module_utils/pfm_pkg/__init__.py": "from .pfm_sub import thing\n",
    "testns/testcoll/plugins/module_utils/pfm_pkg/pfm_sub.py": "thing = 1\n",
    "testns/othercoll/plugins/module_utils/pfm_target.py": "TARGET = True\n",
    "testns/othercoll/plugins/module_utils/pfm_moved.py": "MOVED_HERE = True\n",
}


def _forget_collections():
    for name in list(sys.modules):
        if name == "ansible_collections" or name.startswith("ansible_collections."):
            del sys.modules[name]


@pytest.fixture(autouse=True)
def collections(tmp_path):
    root = tmp_path / "collections"
    for rel, text in FILES.items():
        path = root / "ansible_collections" / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    # Importing ansible.plugins.loader installs a collection finder; restore it afterwards so
    # tests that run later in the same session (the upstream core tests) still have one.
    previous = AnsibleCollectionConfig.collection_finder
    _forget_collections()
    _AnsibleCollectionFinder(paths=[str(root)], scan_sys_paths=False)._install()
    builtin = _get_collection_metadata("ansible.builtin")
    builtin.setdefault("plugin_routing", {}).setdefault("module_utils", {}).update(ROUTING)
    yield root
    _AnsibleCollectionFinder._remove()
    _forget_collections()
    if previous is not None:
        previous._install()


def payload(data, fqn):
    """Run recursive_finder on module source; return {zip path: text}."""
    out = BytesIO()
    with zipfile.ZipFile(out, mode="w", compression=zipfile.ZIP_STORED) as zf:
        module_common.recursive_finder("pfm_probe", fqn, data.encode(), zf)
    with zipfile.ZipFile(BytesIO(out.getvalue())) as zf:
        return {n: zf.read(n).decode() for n in zf.namelist()}


def finder_error(data, fqn):
    with pytest.raises(AnsibleError) as exc:
        payload(data, fqn)
    return str(exc.value)


def entries_under(files, prefix):
    return {n: t for n, t in files.items() if n == prefix + ".py" or n.startswith(prefix + "/")}


def candidates(locator):
    names = locator.candidate_names_joined
    return list(names() if callable(names) else names)


def mentions(text, name):
    return re.search(r"(?<![\w.])" + re.escape(name) + r"(?![\w.])", text) is not None


LEGACY_SRC = {
    "deprecated": "from ansible.module_utils.pfm_deprecated import TARGET\n",
    "gone": "from ansible.module_utils.pfm_gone import thing\n",
    "shimmed": "from ansible.module_utils.pfm_shimmed import TARGET\n",
    "vpkg": "from ansible.module_utils.pfm_vpkg.sub import TARGET\n",
    "missing": "from ansible.module_utils.pfm_nowhere import thing\n",
}
COLL_SRC = {k: v.replace("ansible.module_utils", COLL) for k, v in LEGACY_SRC.items()}


# --- X1 / X1p: deprecated redirect -> display.deprecated / only a verbose (-vvv) note ---------
@pytest.fixture
def display_calls(monkeypatch):
    calls = {"deprecated": [], "verbose": []}

    def deprecated(self, msg, version=None, removed=False, date=None, collection_name=None):
        if removed:
            raise AnsibleError(msg)
        calls["deprecated"].append((msg, version))

    def verbose(self, msg, host=None, caplevel=2):
        calls["verbose"].append(msg)

    monkeypatch.setattr(Display, "deprecated", deprecated)
    monkeypatch.setattr(Display, "verbose", verbose)
    return calls


def _deprecated_run(src, fqn, calls):
    files = payload(src, fqn)
    assert OTHER_DIR + "/pfm_target.py" in files  # the redirect itself still resolves
    return calls


def _assert_warned(calls):
    assert any(DEPRECATION_TEXT in m and v == "9.9.9" for m, v in calls["deprecated"])


def _assert_only_logged(calls):
    assert calls["deprecated"] == []
    assert any(DEPRECATION_TEXT in m for m in calls["verbose"])


def test_legacy_deprecated_redirect_warns(display_calls):
    _assert_warned(_deprecated_run(LEGACY_SRC["deprecated"], LEGACY_FQN, display_calls))


def test_collection_deprecated_redirect_warns(display_calls):
    _assert_warned(_deprecated_run(COLL_SRC["deprecated"], COLL_FQN, display_calls))


def test_legacy_deprecated_redirect_only_logged(display_calls):
    _assert_only_logged(_deprecated_run(LEGACY_SRC["deprecated"], LEGACY_FQN, display_calls))


def test_collection_deprecated_redirect_only_logged(display_calls):
    _assert_only_logged(_deprecated_run(COLL_SRC["deprecated"], COLL_FQN, display_calls))


# --- X2 / X2p: collection redirect wins over a file on disk / the file on disk wins -----------
MOVED_SRC = f"from {COLL}.pfm_moved import MOVED_HERE\n"


def test_collection_redirect_wins_over_local_file():
    files = payload(MOVED_SRC, COLL_FQN)
    assert "MOVED_HERE = True" in files.get(OTHER_DIR + "/pfm_moved.py", "")
    assert not any("LOCAL_STALE_COPY" in text for text in files.values())


def test_collection_local_file_wins_over_redirect():
    files = payload(MOVED_SRC, COLL_FQN)
    assert "LOCAL_STALE_COPY" in files.get(COLL_DIR + "/pfm_moved.py", "")
    assert OTHER_DIR + "/pfm_moved.py" not in files


# --- X3 / X3p: ambiguous only more than one level below module_utils / at any depth -----------
def _legacy_locator(name):
    mu_path = os.path.dirname(ansible.module_utils.__file__)
    return module_common.LegacyModuleUtilLocator(
        ("ansible", "module_utils", name), is_ambiguous=True, mu_paths=[mu_path]
    )


def _collection_locator(name):
    parts = (*tuple(COLL.split(".")), name)
    return module_common.CollectionModuleUtilLocator(parts, is_ambiguous=True)


def test_legacy_top_level_import_not_ambiguous():
    assert candidates(_legacy_locator("pfm_nothing")) == ["ansible.module_utils.pfm_nothing"]


def test_collection_top_level_import_not_ambiguous():
    assert candidates(_collection_locator("pfm_nothing")) == [COLL + ".pfm_nothing"]


def test_legacy_top_level_import_ambiguous():
    assert candidates(_legacy_locator("pfm_nothing")) == [
        "ansible.module_utils.pfm_nothing",
        "ansible.module_utils",
    ]


def test_collection_top_level_import_ambiguous():
    assert candidates(_collection_locator("pfm_nothing")) == [COLL + ".pfm_nothing", COLL]


# --- X4 / X4p: not-found error lists every candidate / names the missing import ---------------
def _assert_lists_candidates(msg, fqn, prefix):
    m = re.search(
        r"Could not find imported module support code for (\S+?)\.\s+Looked for \((.*)\)", msg
    )
    assert m, msg
    assert m.group(1) == fqn
    for name in (prefix + ".pfm_nowhere.thing", prefix + ".pfm_nowhere"):
        assert mentions(m.group(2), name), msg


def _assert_names_missing_import(msg, fqn, prefix):
    m = re.search(r"Could not find module_util (\S+) imported by (\S+)", msg)
    assert m, msg
    assert m.group(1) in (prefix + ".pfm_nowhere.thing", prefix + ".pfm_nowhere")
    assert m.group(2) == fqn
    assert "Looked for" not in msg


def test_legacy_not_found_lists_candidates():
    msg = finder_error(LEGACY_SRC["missing"], LEGACY_FQN)
    _assert_lists_candidates(msg, LEGACY_FQN, "ansible.module_utils")


def test_collection_not_found_lists_candidates():
    _assert_lists_candidates(finder_error(COLL_SRC["missing"], COLL_FQN), COLL_FQN, COLL)


def test_legacy_not_found_names_import():
    msg = finder_error(LEGACY_SRC["missing"], LEGACY_FQN)
    _assert_names_missing_import(msg, LEGACY_FQN, "ansible.module_utils")


def test_collection_not_found_names_import():
    _assert_names_missing_import(finder_error(COLL_SRC["missing"], COLL_FQN), COLL_FQN, COLL)


# --- R1 (stable): a tombstoned module_util fails packaging with the tombstone's text ----------
def test_legacy_tombstone_fails_with_text():
    assert TOMBSTONE_TEXT in finder_error(LEGACY_SRC["gone"], LEGACY_FQN)


def test_collection_tombstone_fails_with_text():
    assert TOMBSTONE_TEXT in finder_error(COLL_SRC["gone"], COLL_FQN)


# --- R2 (stable): a redirect into a missing collection names that collection -----------------
def test_collection_missing_redirect_collection_named():
    # AnsibleError or the loader's ValueError: the rule is about the message, not the type
    with pytest.raises(Exception, match=r"unable to locate collection bogusns\.boguscoll"):
        payload(f"from {COLL}.pfm_lost import thing\n", COLL_FQN)


# --- R3 (stable): missing parent packages of a redirected nested name ship as empty inits ----
def test_legacy_redirected_child_gets_empty_parent():
    files = payload(LEGACY_SRC["vpkg"], LEGACY_FQN)
    assert files.get("ansible/module_utils/pfm_vpkg/__init__.py", None) == ""
    assert OTHER_DIR + "/pfm_target.py" in files


def test_collection_redirected_child_gets_empty_parent():
    files = payload(COLL_SRC["vpkg"], COLL_FQN)
    assert files.get(COLL_DIR + "/pfm_vpkg/__init__.py", None) == ""
    assert OTHER_DIR + "/pfm_target.py" in files


# --- Z1 (retracted): redirect shims start with a comment header -------------------------------
def _shim(files, prefix):
    found = entries_under(files, prefix)
    assert len(found) == 1, sorted(files)
    return next(iter(found.values()))


def _has_comment(src):
    return any(line.strip().startswith("#") for line in src.splitlines())


def test_legacy_shim_has_header():
    files = payload(LEGACY_SRC["shimmed"], LEGACY_FQN)
    assert _has_comment(_shim(files, "ansible/module_utils/pfm_shimmed"))


def test_collection_shim_has_header():
    files = payload(COLL_SRC["shimmed"], COLL_FQN)
    assert _has_comment(_shim(files, COLL_DIR + "/pfm_shimmed"))


# --- core (rule-neutral, collection unit; upstream has no collection unit tests) --------------
def test_core_collection_module_shipped():
    files = payload(f"from {COLL}.pfm_plain import helper\n", COLL_FQN)
    assert "def helper" in files[COLL_DIR + "/pfm_plain.py"]
    for pkg in ("ansible_collections", "ansible_collections/testns", COLL_DIR):
        assert pkg + "/__init__.py" in files


def test_core_collection_package_relative_import():
    files = payload(f"import {COLL}.pfm_pkg\n", COLL_FQN)
    assert "from .pfm_sub" in files[COLL_DIR + "/pfm_pkg/__init__.py"]
    assert "thing = 1" in files[COLL_DIR + "/pfm_pkg/pfm_sub.py"]


def test_core_collection_redirect_shipped():
    files = payload(COLL_SRC["shimmed"], COLL_FQN)
    assert "TARGET = True" in files[OTHER_DIR + "/pfm_target.py"]
    assert entries_under(files, COLL_DIR + "/pfm_shimmed")
