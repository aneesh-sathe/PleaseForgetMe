"""`pfm` command-line interface (SPEC §4.1). Paths default to the repo layout in CLAUDE.md."""

from pathlib import Path
from typing import Annotated

import typer

from pfm import __version__

app = typer.Typer(help="Forget-Me-Now experiment harness.", no_args_is_help=True)

TASKS_DIR = Path("tasks")
UPSTREAM_DIR = Path(".cache/swe-interact")
BUILD_DIR = Path("build/harbor")


@app.callback()
def main() -> None:
    """Forget-Me-Now experiment harness."""


@app.command()
def version() -> None:
    """Print the pfm version."""
    typer.echo(__version__)


@app.command("fetch-upstream")
def fetch_upstream_cmd(
    dest: Annotated[Path, typer.Option(help="Checkout location")] = UPSTREAM_DIR,
) -> None:
    """Fetch SWE-Interact at the pinned commit."""
    from pfm.convert import UPSTREAM_SHA, fetch_upstream

    typer.echo(f"{fetch_upstream(dest)} @ {UPSTREAM_SHA}")


@app.command()
def convert(
    task_id: str,
    tasks_dir: Annotated[Path, typer.Option()] = TASKS_DIR,
    upstream: Annotated[Path, typer.Option(help="Upstream checkout root")] = UPSTREAM_DIR,
    out: Annotated[Path, typer.Option()] = BUILD_DIR,
) -> None:
    """Build a single-step Harbor task from tasks/<task_id>."""
    from pfm.convert import convert_task

    typer.echo(convert_task(tasks_dir / task_id, upstream, out))


@app.command("validate-task")
def validate_task_cmd(
    task_id: str,
    tasks_dir: Annotated[Path, typer.Option()] = TASKS_DIR,
    upstream: Annotated[Path, typer.Option(help="Upstream checkout root")] = UPSTREAM_DIR,
    out: Annotated[Path, typer.Option()] = BUILD_DIR,
) -> None:
    """Check in Docker that probes discriminate gold from each xprime patch."""
    from pfm.validate import validate_task

    report = validate_task(tasks_dir / task_id, upstream, out)
    for unit, tests in report.core.items():
        typer.echo(f"core[{unit}]: {len(tests)} tests")
    typer.echo(f"variant rewards: {report.variants}")
    for w in report.warnings:
        typer.echo(f"WARNING: {w}")
    for e in report.errors:
        typer.echo(f"ERROR: {e}", err=True)
    typer.echo("OK" if report.ok else "FAILED")
    raise typer.Exit(0 if report.ok else 1)


@app.command()
def score(
    trial_dirs: list[Path],
    task_id: Annotated[str, typer.Option(help="Task id under tasks/")],
    tasks_dir: Annotated[Path, typer.Option()] = TASKS_DIR,
    build: Annotated[Path, typer.Option()] = BUILD_DIR,
    out: Annotated[Path, typer.Option(help="CSV output")] = Path("runs/events.csv"),
) -> None:
    """Score Harbor trial directories into an events CSV."""
    from pfm.scoring import CORE_FILE, score_trial, write_events

    core = build / task_id / CORE_FILE
    events = [e for t in trial_dirs for e in score_trial(t, tasks_dir / task_id, core)]
    write_events(events, out)
    typer.echo(f"{len(events)} events -> {out}")
