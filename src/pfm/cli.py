"""`pfm` command-line interface (SPEC §4.1)."""

import typer

from pfm import __version__

app = typer.Typer(help="Forget-Me-Now experiment harness.", no_args_is_help=True)


@app.callback()
def main() -> None:
    """Forget-Me-Now experiment harness."""


@app.command()
def version() -> None:
    """Print the pfm version."""
    typer.echo(__version__)
