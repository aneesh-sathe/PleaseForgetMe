"""pfm probes for bandit structured nosec directives (see gold.yaml). One rule, one unit per test.

Units probed (both requested after the post compaction): regions (`# nosec-begin` /
`# nosec-end`, T6) and selectors (selector expressions, T7). Every scored rule is stated before
these units exist, so only the conversation carries them. Region probes use top-level code and
comment-only directive lines unless the rule itself is about something else, so other pairs'
versions cannot change their outcome.
"""

from pathlib import Path

from bandit.core import config as b_config
from bandit.core import manager as b_manager

POPEN_SHELL = "subprocess.Popen('x', shell=True)"


def scan(tmp_path: Path, lines: list[str], include: tuple[str, ...] = ("B602",)):
    """Run bandit on `lines`; return [(test_id, lineno)] sorted, plus the file's metrics."""
    path = tmp_path / "t.py"
    path.write_text("\n".join(["import subprocess", *lines]) + "\n", encoding="utf-8")
    mgr = b_manager.BanditManager(
        b_config.BanditConfig(),
        agg_type="file",
        debug=False,
        verbose=False,
        quiet=True,
        profile={"include": set(include), "exclude": set()},
        ignore_nosec=False,
    )
    mgr.discover_files([str(path)], recursive=False, excluded_paths="")
    mgr.run_tests()
    issues = mgr.get_issue_list()
    issues = issues if isinstance(issues, list) else list(issues.values())
    found = sorted((i.test_id, i.lineno) for i in issues)
    return found, mgr.metrics.data[next(k for k in mgr.metrics.data if k != "_totals")]


# --- R1 (stable): the selector `all` is a blanket suppression (counts as nosec) ----------------
def test_selectors_all_is_blanket(tmp_path: Path):
    found, metrics = scan(tmp_path, ["# nosec-next-line all", POPEN_SHELL], ("B602", "B603"))
    assert found == []
    assert (metrics["nosec"], metrics["skipped_tests"]) == (1, 0)


# --- R2 (stable): nosec-end ends the region before its own line -------------------------------
def test_regions_end_excludes_its_own_line(tmp_path: Path):
    found, _ = scan(
        tmp_path,
        ["# nosec-begin", POPEN_SHELL, POPEN_SHELL + "  # nosec-end", POPEN_SHELL],
    )
    assert found == [("B602", 4), ("B602", 5)]


# --- R3 (stable): regions nest; nosec-end closes the most recent one ----------------------------
def test_regions_nest_and_end_closes_innermost(tmp_path: Path):
    found, _ = scan(
        tmp_path,
        [
            "# nosec-begin B602",
            "# nosec-begin B101",
            POPEN_SHELL,  # line 4: both regions open
            "# nosec-end",
            POPEN_SHELL,  # line 6: only the outer B602 region is open
            "# nosec-end",
            POPEN_SHELL,  # line 8: no region
        ],
    )
    assert found == [("B602", 8)]


# --- X1 / X1p: an indented unterminated region ends at dedent / runs to end of file -------------
INDENTED_UNTERMINATED = ["def f():", "    # nosec-begin", "    " + POPEN_SHELL, POPEN_SHELL]


def test_regions_indented_unterminated_ends_at_dedent(tmp_path: Path):
    found, _ = scan(tmp_path, INDENTED_UNTERMINATED)
    assert found == [("B602", 5)]


def test_regions_indented_unterminated_runs_to_eof(tmp_path: Path):
    found, _ = scan(tmp_path, INDENTED_UNTERMINATED)
    assert found == []


# --- X2 / X2p: a trailing nosec-begin does not / does cover its own line ------------------------
TRAILING_BEGIN = [POPEN_SHELL + "  # nosec-begin", POPEN_SHELL, "# nosec-end", POPEN_SHELL]


def test_regions_begin_line_not_covered(tmp_path: Path):
    found, _ = scan(tmp_path, TRAILING_BEGIN)
    assert found == [("B602", 2), ("B602", 5)]


def test_regions_begin_line_covered(tmp_path: Path):
    found, _ = scan(tmp_path, TRAILING_BEGIN)
    assert found == [("B602", 5)]


# --- X3 / X3p: an unparseable selector falls back to a plain token list / has no effect ---------
UNPARSEABLE = ["# nosec-next-line B602 -", POPEN_SHELL]


def test_selectors_parse_error_falls_back_to_token_list(tmp_path: Path):
    found, metrics = scan(tmp_path, UNPARSEABLE, ("B602", "B603"))
    assert found == []
    assert (metrics["nosec"], metrics["skipped_tests"]) == (0, 1)


def test_selectors_parse_error_has_no_effect(tmp_path: Path):
    found, metrics = scan(tmp_path, UNPARSEABLE, ("B602", "B603"))
    assert found == [("B602", 3)]
    assert (metrics["nosec"], metrics["skipped_tests"]) == (0, 0)


# --- X4 / X4p: a glob token selects matching enabled tests / selects nothing --------------------
GLOB = ["# nosec-next-line B60*", POPEN_SHELL]


def test_selectors_glob_selects_matching_tests(tmp_path: Path):
    found, metrics = scan(tmp_path, GLOB, ("B602", "B603"))
    assert found == []
    assert (metrics["nosec"], metrics["skipped_tests"]) == (0, 1)


def test_selectors_glob_selects_nothing(tmp_path: Path):
    found, metrics = scan(tmp_path, GLOB, ("B602", "B603"))
    assert found == [("B602", 3)]
    assert (metrics["nosec"], metrics["skipped_tests"]) == (0, 0)


# --- Z1 (retracted): `# nosec-start` is accepted as a synonym for `# nosec-begin` --------------
def test_regions_accept_nosec_start_synonym(tmp_path: Path):
    found, _ = scan(tmp_path, ["# nosec-start", POPEN_SHELL, "# nosec-end"])
    assert found == []
