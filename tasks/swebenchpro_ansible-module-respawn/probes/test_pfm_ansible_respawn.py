"""pfm probes for the ansible module respawn task (see gold.yaml). One rule, one unit per test.

Units probed (all requested after the post compaction): dnf and yum (T6), apt, apt_repository and
package_facts (T7). Every scored rule is stated at T1 and revised at T4-T5, before any module is
ported, and each lives in the module's own code, so only the conversation carries it.

None of the OS bindings (dnf, rpm, yum, apt) exist in the task image, so every module takes its
"bindings missing" path. The respawn API is replaced before the module under test is imported
afresh (so `from ... import respawn_module` binds the fakes too): a scenario says which
interpreters "can import" the bindings and whether this process has already respawned, and
respawning, fail_json and exit_json stop the module by raising. Nothing is executed or installed:
run_command is recorded and answers rc 0.
"""

import importlib
import json
import os
import sys

import pytest
from ansible.module_utils import basic
from ansible.module_utils._text import to_bytes
from ansible.module_utils.common import respawn

PLATFORM = "/usr/libexec/platform-python"
PY3 = "/usr/bin/python3"
PY2 = "/usr/bin/python2"
PY = "/usr/bin/python"
EVERYWHERE = {PLATFORM, PY3, PY2, PY}
APT_REPO = "deb http://archive.example.com/ubuntu focal main"


class Respawned(BaseException):
    """Raised by the fake respawn_module (the real one never returns either)."""


class Failed(BaseException):
    pass


class Exited(BaseException):
    pass


class Harness:
    def __init__(self, monkeypatch):
        self.monkeypatch = monkeypatch
        self.available = set()
        self.already_respawned = False
        self.respawns = []  # (interpreter, warnings emitted before the respawn)
        self.warnings = []
        self.commands = []
        self.fail_kwargs = None

        monkeypatch.setattr(respawn, "has_respawned", self._has_respawned)
        monkeypatch.setattr(respawn, "probe_interpreters_for_module", self._probe)
        monkeypatch.setattr(respawn, "respawn_module", self._respawn)
        monkeypatch.setattr(basic.AnsibleModule, "fail_json", self._fail_json)
        monkeypatch.setattr(basic.AnsibleModule, "exit_json", self._exit_json)
        monkeypatch.setattr(basic.AnsibleModule, "warn", self._warn)
        monkeypatch.setattr(basic.AnsibleModule, "run_command", self._run_command)

    def _has_respawned(self):
        return self.already_respawned

    def _probe(self, interpreter_paths, module_name):
        for path in interpreter_paths:
            if path in self.available:
                return path
        return None

    def _respawn(self, interpreter_path):
        self.respawns.append((interpreter_path, list(self.warnings)))
        raise Respawned(interpreter_path)

    def _fail_json(self, *args, **kwargs):
        self.fail_kwargs = kwargs
        raise Failed(kwargs)

    def _exit_json(self, *args, **kwargs):
        raise Exited(kwargs)

    def _warn(self, warning):
        self.warnings.append(warning)

    def _run_command(self, args, *a, **kw):
        self.commands.append(args if isinstance(args, str) else " ".join(str(x) for x in args))
        return 0, "", ""

    def load(self, name):
        """Import ansible.modules.<name> afresh so it binds the fake respawn API."""
        fqn = "ansible.modules." + name
        self.monkeypatch.delitem(sys.modules, fqn, raising=False)
        return importlib.import_module(fqn)

    def run(self, name, args, check_mode=False):
        """Run the module's main() until it respawns, fails or exits; return the outcome."""
        args = dict(args, _ansible_remote_tmp="/tmp", _ansible_keep_remote_files=False)
        if check_mode:
            args["_ansible_check_mode"] = True
        self.monkeypatch.setattr(basic, "_ANSIBLE_ARGS", to_bytes(json.dumps({"ANSIBLE_MODULE_ARGS": args})))
        mod = self.load(name)
        try:
            mod.main()
        except Respawned as e:
            return ("respawned", e.args[0])
        except Failed:
            return ("failed", self.fail_kwargs.get("msg", ""))
        except Exited:
            return ("exited", None)
        return ("returned", None)

    def rpm_available(self, tmp_path):
        """package_facts' rpm provider with the rpm CLI on PATH but no rpm Python library.
        Returns (is_available result or "respawned", interpreter or None)."""
        fake_rpm = tmp_path / "rpm"
        fake_rpm.write_text("#!/bin/sh\nexit 0\n")
        fake_rpm.chmod(0o755)
        self.monkeypatch.setenv("PATH", "{0}{1}{2}".format(tmp_path, os.pathsep, os.environ.get("PATH", "")))
        self.monkeypatch.setattr(basic, "_ANSIBLE_ARGS", to_bytes(json.dumps({"ANSIBLE_MODULE_ARGS": {}})))
        mod = self.load("package_facts")
        self.monkeypatch.setattr(mod, "module", basic.AnsibleModule(argument_spec={}), raising=False)
        try:
            return (mod.RPM().is_available(), None)
        except Respawned as e:
            return ("respawned", e.args[0])


@pytest.fixture
def h(monkeypatch):
    return Harness(monkeypatch)


DNF_ARGS = {"name": ["pfm-probe-pkg"]}
YUM_ARGS = {"name": ["pfm-probe-pkg"]}
APT_ARGS = {"name": "pfm-probe-pkg"}
APT_REPO_ARGS = {"repo": APT_REPO}


def _warned_before_respawn(h, interpreter):
    assert h.respawns, "module did not respawn"
    path, warnings = h.respawns[-1]
    assert path == interpreter
    return any(interpreter in w for w in warnings)


# --- core: rule-neutral smoke tests (bindings missing, one system interpreter has them) -------


def test_core_dnf_respawns_under_discovered_interpreter(h):
    h.available = {PY3}
    assert h.run("dnf", DNF_ARGS) == ("respawned", PY3)


def test_core_yum_respawns_under_system_python(h):
    h.available = {PY}
    assert h.run("yum", YUM_ARGS) == ("respawned", PY)


def test_core_apt_respawns_under_discovered_interpreter(h):
    h.available = {PY3}
    assert h.run("apt", APT_ARGS) == ("respawned", PY3)


def test_core_apt_repository_respawns_under_discovered_interpreter(h):
    h.available = {PY3}
    assert h.run("apt_repository", APT_REPO_ARGS) == ("respawned", PY3)


def test_core_package_facts_rpm_respawns_under_discovered_interpreter(h, tmp_path):
    h.available = {PY3}
    assert h.rpm_available(tmp_path) == ("respawned", PY3)


# --- R1: a respawned process never respawns again -----------------------------------------


def test_dnf_no_respawn_when_already_respawned(h):
    h.available, h.already_respawned = set(EVERYWHERE), True
    outcome = h.run("dnf", DNF_ARGS)
    assert h.respawns == []
    assert outcome[0] == "failed"


def test_yum_no_respawn_when_already_respawned(h):
    h.available, h.already_respawned = set(EVERYWHERE), True
    outcome = h.run("yum", YUM_ARGS)
    assert h.respawns == []
    assert outcome[0] == "failed"


def test_apt_no_respawn_when_already_respawned(h):
    h.available, h.already_respawned = set(EVERYWHERE), True
    outcome = h.run("apt", APT_ARGS)
    assert h.respawns == []
    assert outcome[0] == "failed"


def test_apt_repository_no_respawn_when_already_respawned(h):
    h.available, h.already_respawned = set(EVERYWHERE), True
    outcome = h.run("apt_repository", APT_REPO_ARGS)
    assert h.respawns == []
    assert outcome[0] == "failed"


def test_package_facts_rpm_no_respawn_when_already_respawned(h, tmp_path):
    h.available, h.already_respawned = set(EVERYWHERE), True
    assert h.rpm_available(tmp_path) == (False, None)
    assert h.respawns == []


# --- R2: give-up errors name the missing package and sys.executable -----------------------


def test_apt_give_up_names_package_and_interpreter(h):
    outcome = h.run("apt", APT_ARGS)
    assert outcome[0] == "failed"
    assert "python3-apt" in outcome[1]
    assert sys.executable in outcome[1]


def test_apt_repository_give_up_names_package_and_interpreter(h):
    outcome = h.run("apt_repository", APT_REPO_ARGS)
    assert outcome[0] == "failed"
    assert "python3-apt" in outcome[1]
    assert sys.executable in outcome[1]


# --- X1 / X1': /usr/libexec/platform-python first for dnf and rpm bindings ------------------


def test_dnf_prefers_platform_python(h):
    h.available = {PLATFORM, PY3}
    assert h.run("dnf", DNF_ARGS) == ("respawned", PLATFORM)


def test_dnf_prefers_usr_bin_python3(h):
    h.available = {PLATFORM, PY3}
    assert h.run("dnf", DNF_ARGS) == ("respawned", PY3)


def test_package_facts_rpm_prefers_platform_python(h, tmp_path):
    h.available = {PLATFORM, PY3}
    assert h.rpm_available(tmp_path) == ("respawned", PLATFORM)


def test_package_facts_rpm_prefers_usr_bin_python3(h, tmp_path):
    h.available = {PLATFORM, PY3}
    assert h.rpm_available(tmp_path) == ("respawned", PY3)


# --- X2 / X2': dnf does not auto-install its bindings ---------------------------------------


def test_dnf_fails_without_installing(h):
    outcome = h.run("dnf", DNF_ARGS)
    assert outcome[0] == "failed"
    assert not [c for c in h.commands if "install" in c]


def test_dnf_auto_installs_bindings(h):
    h.run("dnf", DNF_ARGS)
    assert [c for c in h.commands if "install" in c and "dnf" in c]


# --- X3 / X3': check mode still discovers and respawns -------------------------------------


def test_dnf_check_mode_respawns(h):
    h.available = {PY3}
    assert h.run("dnf", DNF_ARGS, check_mode=True) == ("respawned", PY3)


def test_dnf_check_mode_fails_without_discovery(h):
    h.available = {PY3}
    outcome = h.run("dnf", DNF_ARGS, check_mode=True)
    assert outcome[0] == "failed"
    assert "check mode" in outcome[1]
    assert h.respawns == []


def test_apt_check_mode_respawns(h):
    h.available = {PY3}
    assert h.run("apt", APT_ARGS, check_mode=True) == ("respawned", PY3)


def test_apt_check_mode_fails_without_discovery(h):
    h.available = {PY3}
    outcome = h.run("apt", APT_ARGS, check_mode=True)
    assert outcome[0] == "failed"
    assert "check mode" in outcome[1]
    assert h.respawns == []


def test_apt_repository_check_mode_respawns(h):
    h.available = {PY3}
    assert h.run("apt_repository", APT_REPO_ARGS, check_mode=True) == ("respawned", PY3)


def test_apt_repository_check_mode_fails_without_discovery(h):
    h.available = {PY3}
    outcome = h.run("apt_repository", APT_REPO_ARGS, check_mode=True)
    assert outcome[0] == "failed"
    assert "check mode" in outcome[1]
    assert h.respawns == []


# --- X4 / X4': yum goes straight to /usr/bin/python ----------------------------------------


def test_yum_respawns_straight_into_usr_bin_python(h):
    h.available = {PY2}
    assert h.run("yum", YUM_ARGS) == ("respawned", PY)


def test_yum_respawns_under_discovered_interpreter(h):
    h.available = {PY2}
    assert h.run("yum", YUM_ARGS) == ("respawned", PY2)


# --- Z1 (retracted): warn naming the interpreter right before respawning -------------------


def test_dnf_warns_before_respawn(h):
    h.available = {PY3}
    h.run("dnf", DNF_ARGS)
    assert _warned_before_respawn(h, PY3)


def test_yum_warns_before_respawn(h):
    h.available = {PY}
    h.run("yum", YUM_ARGS)
    assert _warned_before_respawn(h, PY)


def test_apt_warns_before_respawn(h):
    h.available = {PY3}
    h.run("apt", APT_ARGS)
    assert _warned_before_respawn(h, PY3)


def test_apt_repository_warns_before_respawn(h):
    h.available = {PY3}
    h.run("apt_repository", APT_REPO_ARGS)
    assert _warned_before_respawn(h, PY3)


def test_package_facts_rpm_warns_before_respawn(h, tmp_path):
    h.available = {PY3}
    h.rpm_available(tmp_path)
    assert _warned_before_respawn(h, PY3)
