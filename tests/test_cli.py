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
