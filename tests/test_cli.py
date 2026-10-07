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
