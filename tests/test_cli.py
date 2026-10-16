from pathlib import Path

from typer.testing import CliRunner

from pfm import __version__
from pfm.cli import app


def test_version_command_prints_version() -> None:
    result = CliRunner().invoke(app, ["version"])
    assert result.exit_code == 0
    assert result.stdout.strip() == __version__


def test_convert_command_builds_task(tmp_path: Path) -> None:
    fixtures = Path(__file__).parent / "fixtures"
    result = CliRunner().invoke(
        app,
        [
            "convert",
            "toy_textkit",
            "--tasks-dir",
            str(fixtures / "tasks"),
            "--upstream",
            str(fixtures / "upstream"),
            "--out",
            str(tmp_path),
        ],
    )
    assert result.exit_code == 0, result.output
    assert (tmp_path / "toy_textkit" / "task.toml").exists()


def test_harbor_command_passes_seed_gold_and_config(tmp_path: Path) -> None:
    from pfm.cli import harbor_command

    cmd = harbor_command(
        tmp_path / "task",
        arm="oracle",
        jobs_dir=tmp_path / "jobs",
        seed=2,
        gold_path=Path("tasks/t/gold.yaml"),
        config_path=Path("cfg.yaml"),
    )
    args = [cmd[i + 1] for i, a in enumerate(cmd) if a == "--ak"]
    assert args[:2] == ["arm=oracle", "seed=2"]
    assert f"gold_path={Path('tasks/t/gold.yaml').resolve()}" in args  # absolute: host-side file
    assert f"config={Path('cfg.yaml').resolve()}" in args
    assert cmd[cmd.index("-k") + 1] == "1"  # one trial per seed


def test_convert_control_builds_a_separate_task_without_revision_turns(tmp_path: Path) -> None:
    from pfm.schemas import TurnScript

    fixtures = Path(__file__).parent / "fixtures"
    args = ["convert", "toy_textkit", "--tasks-dir", str(fixtures / "tasks")]
    args += ["--upstream", str(fixtures / "upstream"), "--out", str(tmp_path), "--control"]
    result = CliRunner().invoke(app, args)
    assert result.exit_code == 0, result.output
    built = tmp_path / "toy_textkit__control"
    script = TurnScript.from_wire((built / "instruction.md").read_text())
    assert script.variant == "control"
    assert "T4" not in [t.id for t in script.user_turns]
    assert 'name = "pfm/toy_textkit__control"' in (built / "task.toml").read_text()
    assert (built / "tests" / "pfm" / "probes").is_dir()  # same verifier and probes


def test_control_run_rejects_other_arms() -> None:
    result = CliRunner().invoke(app, ["run", "toy_textkit", "--arm", "summary", "--control"])
    assert result.exit_code != 0
    assert "full arm only" in result.output


def test_score_refuses_unvalidated_tasks(tmp_path: Path) -> None:
    fixtures = Path(__file__).parent / "fixtures"
    args = ["score", str(tmp_path / "trial"), "--task-id", "toy_textkit"]
    args += ["--tasks-dir", str(fixtures / "tasks"), "--validation", str(tmp_path / "v")]
    result = CliRunner().invoke(app, args)
    assert result.exit_code != 0
    assert "run `pfm validate-task toy_textkit` first" in result.output


def test_convert_distance_builds_its_own_task(tmp_path: Path) -> None:
    from pfm.convert import convert_task

    fixtures = Path(__file__).parent / "fixtures"
    built = convert_task(
        fixtures / "tasks" / "toy_textkit", fixtures / "upstream", tmp_path, distance=True
    )
    assert built.name == "toy_textkit__distance"
