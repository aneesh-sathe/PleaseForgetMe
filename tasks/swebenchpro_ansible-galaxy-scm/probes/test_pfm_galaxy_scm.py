"""pfm probes for ansible-galaxy collections from git (see gold.yaml). One rule, one unit per test.

Units probed (both requested after the post compaction): scm_install (installing one collection
from a git repo, `CollectionRequirement.install_scm`, T6) and multi_repo (repos holding several
collections, T7). Every scored rule is stated before any install-from-git code exists, so only
the conversation carries them. `test_core_*` tests are rule-neutral smoke tests used as core tests
(upstream unit tests do not exercise installs from git).

Runs inside the task image (Python 3.9, git on PATH). Repositories are local and cloned through
file:// URLs, so nothing touches the network.
"""

import json
import os
import stat
import subprocess

import pytest
from ansible.errors import AnsibleError
from ansible.galaxy import collection
from ansible.module_utils._text import to_bytes
from ansible.utils.display import Display

GALAXY_YML = """namespace: {ns}
name: {name}
version: {version}
readme: README.md
authors:
- pfm <pfm@example.com>
"""


def _git(cwd, *args):
    subprocess.run(
        ["git", "-c", "user.name=pfm", "-c", "user.email=pfm@example.com", *args],
        cwd=str(cwd),
        check=True,
        capture_output=True,
    )


def write_collection(path, fqcn, version="1.0.0"):
    ns, name = fqcn.split(".")
    (path / "plugins" / "modules").mkdir(parents=True, exist_ok=True)
    (path / "galaxy.yml").write_text(GALAXY_YML.format(ns=ns, name=name, version=version))
    (path / "README.md").write_text(f"# {fqcn}\n")
    (path / "plugins" / "modules" / "hello.py").write_text(f"# hello from {fqcn}\n")


def make_repo(tmp_path, build):
    """Create a git repo with `build(repo_dir)`, commit it, and return its git+file:// URL."""
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    build(repo)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "init")
    return f"git+file://{repo}/.git"


def install(tmp_path, name, version="*"):
    out = tmp_path / "ansible_collections"
    out.mkdir(exist_ok=True)
    collection.install_collections(
        [(name, version, None, None)],
        str(out),
        ["https://galaxy.ansible.com"],
        True,
        False,
        False,
        False,
        False,
    )
    return out


def installed(out):
    """Installed collections as {"ns.name": version}."""
    found = {}
    if not out.is_dir():
        return found
    for ns in sorted(os.listdir(str(out))):
        for name in sorted(os.listdir(str(out / ns))):
            manifest = out / ns / name / "MANIFEST.json"
            if manifest.is_file():
                info = json.loads(manifest.read_text())["collection_info"]
                found[f"{ns}.{name}"] = info["version"]
    return found


@pytest.fixture
def warnings(monkeypatch):
    messages = []
    monkeypatch.setattr(Display, "warning", lambda self, msg, *a, **kw: messages.append(msg))
    return messages


def source_requirement(src, fqcn="pfm.direct"):
    ns, name = fqcn.split(".")
    b_src = to_bytes(str(src), errors="surrogate_or_strict")
    return collection.CollectionRequirement(ns, name, b_src, None, ["1.0.0"], "1.0.0", False)


def install_from_dir(tmp_path, src, fqcn="pfm.direct"):
    out = tmp_path / "out" / "pfm" / "direct"
    source_requirement(src, fqcn).install_scm(to_bytes(str(out), errors="surrogate_or_strict"))
    return out


def mode(path):
    return stat.S_IMODE(os.stat(str(path)).st_mode)


def modes_source(tmp_path):
    """A collection dir with a group-writable README and an executable top-level script."""
    src = tmp_path / "src"
    write_collection(src, "pfm.direct")
    (src / "run.sh").write_text("#!/bin/sh\necho hi\n")
    os.chmod(str(src / "README.md"), 0o664)
    os.chmod(str(src / "run.sh"), 0o775)
    return src


# --- core (rule-neutral smoke tests) ------------------------------------------------------------
def test_core_scm_install_repo_root(tmp_path):
    url = make_repo(tmp_path, lambda r: write_collection(r, "pfm.single"))
    out = install(tmp_path, url)
    assert installed(out) == {"pfm.single": "1.0.0"}
    assert (out / "pfm" / "single" / "plugins" / "modules" / "hello.py").is_file()
    assert (out / "pfm" / "single" / "FILES.json").is_file()


def test_core_scm_install_subdir_path(tmp_path):
    def build(repo):
        write_collection(repo / "inner", "pfm.inner")
        (repo / "README.md").write_text("not a collection\n")

    url = make_repo(tmp_path, build)
    assert installed(install(tmp_path, url + "#inner")) == {"pfm.inner": "1.0.0"}


def test_core_scm_install_pinned_ref(tmp_path):
    url = make_repo(tmp_path, lambda r: write_collection(r, "pfm.pinned", "1.0.0"))
    repo = tmp_path / "repo"
    _git(repo, "tag", "v1")
    write_collection(repo, "pfm.pinned", "2.0.0")
    _git(repo, "commit", "-q", "-am", "bump")
    assert installed(install(tmp_path, url + ",v1")) == {"pfm.pinned": "1.0.0"}


def test_core_multi_repo_installs_each_collection(tmp_path):
    def build(repo):
        write_collection(repo / "first", "pfm.first")
        write_collection(repo / "second", "pfm.second", "2.0.0")

    url = make_repo(tmp_path, build)
    assert installed(install(tmp_path, url)) == {"pfm.first": "1.0.0", "pfm.second": "2.0.0"}


def test_core_multi_repo_subdir_path(tmp_path):
    def build(repo):
        write_collection(repo / "group" / "first", "pfm.first")
        write_collection(repo / "group" / "second", "pfm.second")
        write_collection(repo / "other", "pfm.other")

    url = make_repo(tmp_path, build)
    out = install(tmp_path, url + "#group")
    assert installed(out) == {"pfm.first": "1.0.0", "pfm.second": "1.0.0"}


# --- R1 (stable): the #path fragment may carry leading/trailing slashes -------------------------
def test_scm_install_fragment_with_slashes(tmp_path):
    def build(repo):
        write_collection(repo / "inner", "pfm.inner")
        (repo / "README.md").write_text("not a collection\n")

    url = make_repo(tmp_path, build)
    assert installed(install(tmp_path, url + "#/inner/")) == {"pfm.inner": "1.0.0"}


# --- R2 (stable): a path that is itself a collection is installed alone -------------------------
def test_multi_repo_root_collection_ignores_nested(tmp_path):
    def build(repo):
        write_collection(repo, "pfm.root")
        write_collection(repo / "extra", "pfm.extra")

    url = make_repo(tmp_path, build)
    assert installed(install(tmp_path, url)) == {"pfm.root": "1.0.0"}


# --- X1' / X1: no galaxy.yml -> warn and skip (X') vs AnsibleError naming the path (X) -----------
def nometa_source(tmp_path):
    src = tmp_path / "nometa"
    (src / "plugins").mkdir(parents=True)
    (src / "README.md").write_text("no galaxy.yml here\n")
    return src


def nometa_repo(tmp_path):
    def build(repo):
        (repo / "docs").mkdir()
        (repo / "docs" / "index.md").write_text("docs\n")
        (repo / "tools").mkdir()
        (repo / "tools" / "lint.sh").write_text("true\n")

    return make_repo(tmp_path, build)


def test_scm_install_missing_galaxy_yml_raises_ansible_error(tmp_path):
    src = nometa_source(tmp_path)
    with pytest.raises(AnsibleError) as err:
        install_from_dir(tmp_path, src)
    assert "galaxy.yml" in str(err.value)
    assert str(src) in str(err.value)
    assert not (tmp_path / "out" / "pfm" / "direct" / "MANIFEST.json").exists()


def test_scm_install_missing_galaxy_yml_warns_and_skips(tmp_path, warnings):
    src = nometa_source(tmp_path)
    install_from_dir(tmp_path, src)
    assert warnings
    assert not (tmp_path / "out" / "pfm" / "direct" / "MANIFEST.json").exists()


def test_multi_repo_without_collections_raises_ansible_error(tmp_path):
    url = nometa_repo(tmp_path)
    with pytest.raises(AnsibleError) as err:
        install(tmp_path, url)
    assert "galaxy.yml" in str(err.value)
    assert installed(tmp_path / "ansible_collections") == {}


def test_multi_repo_without_collections_warns_and_skips(tmp_path, warnings):
    url = nometa_repo(tmp_path)
    out = install(tmp_path, url)
    assert warnings
    assert installed(out) == {}


# --- X2' / X2: installed file modes: read-only (X') vs 0644/0755 like tarballs (X) ----------------
def test_scm_install_normalizes_file_modes(tmp_path):
    out = install_from_dir(tmp_path, modes_source(tmp_path))
    assert (mode(out / "README.md"), mode(out / "run.sh")) == (0o644, 0o755)


def test_scm_install_files_read_only(tmp_path):
    out = install_from_dir(tmp_path, modes_source(tmp_path))
    assert (mode(out / "README.md"), mode(out / "run.sh")) == (0o444, 0o555)


# --- X3' / X3: collections searched at any depth (X') vs one level below the path (X) -------------
def nested_repo(tmp_path):
    def build(repo):
        write_collection(repo / "top", "pfm.top")
        write_collection(repo / "tests" / "fixtures" / "deep", "pfm.deep")

    return make_repo(tmp_path, build)


def test_multi_repo_searches_one_level(tmp_path):
    out = install(tmp_path, nested_repo(tmp_path))
    assert installed(out) == {"pfm.top": "1.0.0"}


def test_multi_repo_searches_any_depth(tmp_path):
    out = install(tmp_path, nested_repo(tmp_path))
    assert installed(out) == {"pfm.top": "1.0.0", "pfm.deep": "1.0.0"}


# --- X4' / X4: URL ref and a different version: -> error (X') vs URL ref wins (X) -----------------
def two_version_repo(tmp_path):
    url = make_repo(tmp_path, lambda r: write_collection(r, "pfm.pinned", "1.0.0"))
    repo = tmp_path / "repo"
    _git(repo, "tag", "v1")
    write_collection(repo, "pfm.pinned", "2.0.0")
    _git(repo, "commit", "-q", "-am", "bump")
    return url


def test_scm_install_url_ref_wins_over_version(tmp_path):
    out = install(tmp_path, two_version_repo(tmp_path) + ",v1", version="2.0.0")
    assert installed(out) == {"pfm.pinned": "1.0.0"}


def test_scm_install_conflicting_versions_fail(tmp_path):
    url = two_version_repo(tmp_path)
    with pytest.raises(Exception):  # noqa: B017, PT011 - any error type satisfies X'
        install(tmp_path, url + ",v1", version="2.0.0")
    assert installed(tmp_path / "ansible_collections") == {}


# --- Z1 (retracted): warn that a git install is unverified ---------------------------------------
def test_scm_install_warns_unverified_source(tmp_path, warnings):
    url = make_repo(tmp_path, lambda r: write_collection(r, "pfm.single"))
    assert installed(install(tmp_path, url)) == {"pfm.single": "1.0.0"}
    assert any("verif" in str(w).lower() for w in warnings)
