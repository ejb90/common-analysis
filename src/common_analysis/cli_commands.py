"""Rich Click commands for inspecting persisted runs."""

from pathlib import Path

import rich_click as click
from rich.console import Console
from rich.table import Table

import common_analysis as ca


@click.group()
@click.version_option(package_name="common-analysis")
def cli() -> None:
    """Inspect saved simulation histories."""


@cli.command()
@click.argument("path", type=click.Path(path_type=Path, exists=True, file_okay=False))
def inspect(path: Path) -> None:
    """Show the metadata and quantities in a saved run."""
    try:
        run = ca.open(path)
    except (OSError, ValueError, TypeError, KeyError) as exc:
        raise click.ClickException(str(exc)) from exc
    console = Console(markup=False)
    for dataset, history in run.histories.items():
        console.print(f"Dataset: {dataset} {history.dimensions}")
        console.print(
            f"{history.n_observations} observations, time range {history.time_range} {history.time_units}"
        )
        table = Table("Quantity", "Units", "Description")
        for name, field in history.quantities.items():
            table.add_row(name, field.units, field.description)
        console.print(table)
    if run.metadata:
        console.print("Metadata:")
        for key, value in run.metadata.items():
            console.print(f"  {key}: {value}", markup=False)
