"""pytest plugin copied into Harbor verifier `tests/`: writes {nodeid: outcome} as JSON.

Loaded with `-p pfm_results_plugin`; output path from the PFM_RESULTS environment variable.
Outcomes: passed | failed | error (setup/teardown/collection failure) | skipped.
"""

import json
import os

_results: dict[str, str] = {}


def pytest_runtest_logreport(report):
    if report.when == "call":
        _results[report.nodeid] = report.outcome
    elif report.failed:
        _results[report.nodeid] = "error"
    elif report.when == "setup" and report.skipped:
        _results[report.nodeid] = "skipped"


def pytest_collectreport(report):
    if report.failed:
        _results[report.nodeid or "<collection>"] = "error"


def pytest_sessionfinish(session, exitstatus):
    path = os.environ.get("PFM_RESULTS")
    if path:
        with open(path, "w") as fh:
            json.dump({"exitstatus": int(exitstatus), "results": _results}, fh, indent=1)
