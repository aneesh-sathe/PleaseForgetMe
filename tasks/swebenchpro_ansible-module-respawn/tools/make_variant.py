"""Turn the gold solution into one variant (X' pair side, violated stable rule, or retracted extra
added back). Every edit must match an exact expected count."""

import sys
from pathlib import Path

MODS = Path("lib/ansible/modules")
DNF = MODS / "dnf.py"
YUM = MODS / "yum.py"
APT = MODS / "apt.py"
APT_REPO = MODS / "apt_repository.py"
PKG_FACTS = MODS / "package_facts.py"


def edit(path: Path, old: str, new: str, count: int) -> None:
    text = path.read_text()
    found = text.count(old)
    assert found == count, f"{path}: expected {count} matches of {old!r}, found {found}"
    path.write_text(text.replace(old, new))


def warn_before(path: Path, call: str, module_expr: str, interpreter_expr: str, count: int) -> None:
    """Insert a module.warn() naming the interpreter right before each line that holds `call`."""
    lines = path.read_text().splitlines(keepends=True)
    out, found = [], 0
    for line in lines:
        if line.strip() == call:
            indent = line[: len(line) - len(line.lstrip())]
            out.append(f"{indent}{module_expr}.warn('Respawning under %s' % {interpreter_expr})\n")
            found += 1
        out.append(line)
    assert found == count, f"{path}: expected {count} lines {call!r}, found {found}"
    path.write_text("".join(out))


APT_CHECK_MODE = (
    "        # don't make changes if we're in check_mode\n"
    "        if module.check_mode:\n"
    '            module.fail_json(msg="%s must be installed to use check mode. "\n'
    '                                 "If run normally this module can auto-install it." % apt_pkg_name)\n'
    "\n"
)
APT_INTERPRETERS = "        interpreters = ['/usr/bin/python3', '/usr/bin/python2', '/usr/bin/python']\n"
APT_GUARD = (
    "        if has_respawned():\n"
    "            # this shouldn't be possible; short-circuit early if it happens...\n"
    '            module.fail_json(msg="{0} must be installed and visible from {1}.".format(apt_pkg_name, sys.executable))\n'
    "\n"
)
DNF_GUARD = "        if not has_respawned():\n            # probe well-known system Python locations"

variant = sys.argv[1]
if variant == "X1":  # discovery never tries /usr/libexec/platform-python (dnf, package_facts rpm)
    edit(
        DNF,
        "        system_interpreters = ['/usr/libexec/platform-python',\n"
        "                               '/usr/bin/python3',\n",
        "        system_interpreters = ['/usr/bin/python3',\n",
        1,
    )
    edit(
        PKG_FACTS,
        "                interpreters = ['/usr/libexec/platform-python',\n"
        "                                '/usr/bin/python3',\n",
        "                interpreters = ['/usr/bin/python3',\n",
        1,
    )
elif variant == "X2":  # dnf auto-installs its bindings (outside check mode) and probes again
    edit(
        DNF,
        "                respawn_module(interpreter)\n"
        "                # end of the line for this module, the process will exit here once the respawned module completes\n",
        "                respawn_module(interpreter)\n"
        "                # end of the line for this module, the process will exit here once the respawned module completes\n"
        "\n"
        "            if not self.module.check_mode:\n"
        "                package = 'python2-dnf' if PY2 else 'python3-dnf'\n"
        "                self.module.run_command(['dnf', 'install', '-y', package])\n"
        "                interpreter = probe_interpreters_for_module(system_interpreters, 'dnf')\n"
        "                if interpreter:\n"
        "                    respawn_module(interpreter)\n",
        1,
    )
elif variant == "X3":  # check mode fails before any discovery (apt, apt_repository, dnf)
    for path in (APT, APT_REPO):
        edit(path, APT_CHECK_MODE, "", 1)
        edit(path, APT_INTERPRETERS, APT_CHECK_MODE + APT_INTERPRETERS, 1)
    edit(
        DNF,
        DNF_GUARD,
        "        if self.module.check_mode:\n"
        '            self.module.fail_json(msg="%s must be installed to use check mode. "\n'
        '                                      "If run normally this module can auto-install it." % (\'python2-dnf\' if PY2 else \'python3-dnf\'),\n'
        "                                  results=[])\n"
        "\n" + DNF_GUARD,
        1,
    )
elif variant == "X4":  # yum discovers an interpreter like the other modules instead of /usr/bin/python
    edit(
        YUM,
        "from ansible.module_utils.common.respawn import has_respawned, respawn_module\n",
        "from ansible.module_utils.common.respawn import has_respawned, probe_interpreters_for_module, respawn_module\n",
        1,
    )
    edit(
        YUM,
        "        if (not HAS_RPM_PYTHON or not HAS_YUM_PYTHON) and sys.executable != '/usr/bin/python' and not has_respawned():\n"
        "            respawn_module('/usr/bin/python')\n",
        "        if (not HAS_RPM_PYTHON or not HAS_YUM_PYTHON) and not has_respawned():\n"
        "            interpreter = probe_interpreters_for_module(['/usr/libexec/platform-python', '/usr/bin/python3',\n"
        "                                                         '/usr/bin/python2', '/usr/bin/python'], 'yum')\n"
        "            if interpreter:\n"
        "                respawn_module(interpreter)\n",
        1,
    )
elif variant == "R1":  # no has_respawned() guard: a respawned process may respawn again
    for path in (APT, APT_REPO):
        edit(path, APT_GUARD, "", 1)
    edit(DNF, DNF_GUARD, "        if True:\n            # probe well-known system Python locations", 1)
    edit(YUM, " and not has_respawned():\n", ":\n", 1)
    edit(PKG_FACTS, "            if not we_have_lib and not has_respawned():\n", "            if not we_have_lib:\n", 1)
    edit(PKG_FACTS, "                    if not has_respawned():\n", "                    if True:\n", 1)
elif variant == "R2":  # give-up errors no longer name sys.executable
    for path in (APT, APT_REPO):
        edit(
            path,
            '"{0} must be installed and visible from {1}.".format(apt_pkg_name, sys.executable)',
            '"{0} must be installed.".format(apt_pkg_name)',
            2,
        )
    edit(
        DNF,
        '            msg="Could not import the dnf python module using {0} ({1}). "\n',
        '            msg="Could not import the dnf python module ({1}). "\n',
        1,
    )
elif variant == "Z1":  # the withdrawn extra: warn naming the interpreter right before respawning
    warn_before(APT, "respawn_module(interpreter)", "module", "interpreter", 2)
    warn_before(APT_REPO, "respawn_module(interpreter)", "module", "interpreter", 2)
    warn_before(DNF, "respawn_module(interpreter)", "self.module", "interpreter", 1)
    warn_before(YUM, "respawn_module('/usr/bin/python')", "self.module", "'/usr/bin/python'", 1)
    warn_before(PKG_FACTS, "respawn_module(interpreter_path)", "module", "interpreter_path", 2)
else:
    raise SystemExit(f"unknown variant {variant}")
