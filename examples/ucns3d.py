"""Map UCNS3D diagnostics and optional XY species integrals to named histories."""

import argparse
import tomllib
from dataclasses import dataclass
from html import escape
from importlib import import_module
from math import isfinite
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.dataset as ds
from rich.console import Console
from rich.table import Table
from rich.text import Text

import common_analysis as ca


@dataclass(frozen=True)
class Column:
    name: str
    dtype: str
    field: ca.Field

    def check(self, values: pa.Array | pa.ChunkedArray) -> None:
        actual = "float64" if values.type == pa.float64() else str(values.type)
        if actual != self.dtype:
            raise ca.SchemaTypeError(f"{self.name} requires {self.dtype}, got {actual}")


@dataclass(frozen=True)
class ReaderSchema:
    """User declarations for raw UCNS3D output. No unit conversion or inference."""

    time_units: str
    materials: tuple[str, str]
    columns: dict[str, Column]

    @classmethod
    def load(cls, path: Path) -> "ReaderSchema":
        with path.open("rb") as stream:
            spec = tomllib.load(stream)
        units = spec.pop("time_units", None)
        materials = spec.pop("materials", None)
        if not isinstance(units, str) or not units.strip():
            raise ca.ValidationError("Supply a nonblank time_units label")
        if (
            not isinstance(materials, list)
            or len(materials) != 2
            or not all(isinstance(m, str) and m.strip() for m in materials)
            or materials[0] == materials[1]
        ):
            raise ca.ValidationError(
                "Supply two distinct material labels in field order"
            )
        if set(spec) != {"step", "dt", "pieces", "integral"}:
            raise ca.ValidationError("Expected step, dt, pieces and integral tables")
        columns = {}
        for source, item in spec.items():
            if not isinstance(item, dict) or set(item) != {
                "name",
                "dtype",
                "units",
                "description",
            }:
                raise ca.ValidationError(
                    f"Expected name, dtype, units and description for {source}"
                )
            name = item["name"]
            if (
                not isinstance(name, str)
                or not name.strip()
                or name in ("time", "material")
            ):
                raise ca.ValidationError(f"Invalid name for {source}")
            if item["dtype"] not in ("int64", "float64"):
                raise ca.SchemaTypeError(f"Unsupported dtype for {source}")
            columns[source] = Column(
                name,
                item["dtype"],
                ca.Field(
                    item["units"],
                    item["description"],
                    source_name=source,
                    source_units=item["units"],
                ),
            )
        if columns["step"].name in (columns["dt"].name, columns["pieces"].name):
            raise ca.ValidationError("Duplicate quantity name in a time series")
        return cls(units, (materials[0], materials[1]), columns)


def demo():
    """Small reader-shaped input with one restart and two output snapshots."""
    return SimpleNamespace(
        history=[
            {"step": 0, "time": 0.0, "dt": 0.1},
            {"step": 1, "time": 0.1, "dt": 0.1},
            {"step": 0, "time": 0.0, "dt": 0.05},
            {"step": 1, "time": 0.05, "dt": 0.05},
            {"step": 2, "time": 0.1, "dt": 0.05},
        ],
        snapshots={
            step: SimpleNamespace(time=time, pieces=("a", "b"))
            for step, time in [(0, 0.0), (2, 0.1)]
        },
    )


def series(rows: list[dict], metric: str, schema: ReaderSchema) -> ca.TimeSeries:
    columns = {"time": pa.array([row["time"] for row in rows], type=pa.float64())}
    fields = {}
    for source in ("step", metric):
        column = schema.columns[source]
        values = pa.array([row[source] for row in rows])
        column.check(values)
        fields[column.name] = column.field
        columns[column.name] = values
    return ca.TimeSeries(ds.dataset(pa.table(columns)), schema.time_units, fields)


def adapt(
    raw,
    *,
    schema: ReaderSchema,
    species_steps: list[int] | None = None,
    synthetic: bool = False,
) -> ca.Run:
    """Preserve every timestep segment and keep snapshot times independent."""
    histories: dict[str, ca.Dataset | ca.TimeSeries] = {}
    segments: list[list[dict]] = []
    for row in raw.history:
        if not isfinite(row["time"]):
            raise ca.ValidationError("Non-finite solver time")
        if not segments or row["time"] <= segments[-1][-1]["time"]:
            segments.append([])
        segments[-1].append(row)
    for i, rows in enumerate(segments, 1):
        histories[f"timesteps_{i:03}"] = series(rows, "dt", schema)

    snapshots = []
    for step, snapshot in raw.snapshots.items():
        if snapshot.time is None or not isfinite(snapshot.time):
            raise ca.ValidationError(f"Snapshot {step} has no finite PVTU TimeValue")
        snapshots.append(
            {"step": step, "time": snapshot.time, "pieces": len(snapshot.pieces)}
        )
    if snapshots:
        histories["snapshot_index"] = series(snapshots, "pieces", schema)

    metadata: dict[str, str | int] = {
        "source": "synthetic UCNS3D example" if synthetic else "UCNS3D",
        "units_provenance": "User-declared reader schema, no conversion",
        "timestep_segments": len(segments),
        "snapshots": len(snapshots),
    }
    if species_steps is not None:
        if not species_steps or len(set(species_steps)) != len(species_steps):
            raise ca.ValidationError(
                "Select at least one distinct snapshot step without repeats"
            )
        missing = set(species_steps).difference(raw.snapshots)
        if missing:
            raise ca.ValidationError(f"Unknown snapshot steps: {sorted(missing)}")
        # Reuse the companion example's geometry checks and reduction.
        reduction = import_module("export_species_history")
        column = schema.columns["integral"]
        reduced = reduction.adapt(
            [raw.snapshots[step] for step in species_steps],
            time_units=schema.time_units,
            integral_units=column.field.units,
        )
        table = reduced["material_history"]["integral"].to_arrow()
        column.check(table["integral"])
        indices = pc.index_in(
            table["material"], value_set=pa.array(["species_1", "species_2"])
        )
        if indices.null_count:
            raise ca.ValidationError(
                "Unexpected species ID from the companion reduction"
            )
        mapped = pa.table(
            {
                "time": table["time"],
                "material": pc.take(pa.array(schema.materials), indices),
                column.name: table["integral"],
            }
        )
        histories["material_history"] = ca.Dataset(
            ds.dataset(mapped), schema.time_units, {column.name: column.field}
        )
        metadata["rho vf1"], metadata["rho vf2"] = schema.materials
        metadata["assumptions"] = reduced.metadata["assumptions"]
    if not histories:
        raise ca.ValidationError("No timestep records or parallel snapshots found")
    return ca.Run(histories, metadata)


def render(path: Path, console: Console) -> str:
    """Print a validated run schema and return a standalone HTML preview."""
    manifest = ca.read_manifest(path)
    run = ca.open(path)
    title = f"{run.metadata['source']} · manifest {manifest['schema_version']}"
    console.print(title, style="bold cyan")
    console.print(run.metadata["units_provenance"])
    html = [
        """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>UCNS3D · Run schema</title>
<style>
body{margin:0 auto;padding:32px 5%;max-width:960px;background:#f3f6f9;color:#182d44;
font:16px/1.55 system-ui,sans-serif}
header{border-top:4px solid #0b776e;padding-top:16px}
h1{font-size:32px;margin:0}h2{font-size:19px;margin:0}
small{font-weight:650;color:#07695f;letter-spacing:.06em}
section{background:white;border:1px solid #d3dfe8;border-radius:12px;padding:20px;
margin:18px 0;overflow:auto}
table{width:100%;border-collapse:collapse;text-align:left;font-size:14px}
td,th{padding:8px;border-top:1px solid #dce5ec}
td:first-child{color:#07695f}td:nth-child(2),td:nth-child(3),h2{font-family:monospace}
th,p{color:#495e71}p{margin:6px 0 14px}aside{border-left:4px solid #bf7615;padding:12px;background:#fff4df}
</style><body><header><small>COMMON ANALYSIS &nbsp; / &nbsp; RUN SCHEMA</small>""",
        f"<h1>{escape(title)}</h1><p>{len(run.datasets)} datasets · user-declared units · no conversion</p></header>",
    ]
    headers = ("Role", "Source", "Column", "Arrow dtype", "Units", "Meaning")
    for name, spec in manifest["datasets"].items():
        summary = spec["summary"]
        units = spec["coordinates"]["time"]["units"]
        first, last = summary["time_range"]
        detail = (
            f"{summary['n_observations']:,} rows · {summary['n_times']:,} times"
            f" · {first:.10g} … {last:.10g} ({units})"
        )
        if "materials" in summary:
            detail += " · " + ", ".join(summary["materials"])
        console.print()
        console.print(name, style="bold cyan")
        console.print(detail)
        html.append(
            f"<section><h2>{escape(name)}</h2><p>{escape(detail)}</p><table><tr>"
        )
        html.extend(f"<th>{label}</th>" for label in headers)
        html.append("</tr>")
        table = Table(*headers, header_style="bold", expand=True)
        for key, role in [("coordinates", "coordinate"), ("quantities", "quantity")]:
            for column, info in spec[key].items():
                cells = (
                    role,
                    info.get("source_name", column),
                    column,
                    info["dtype"],
                    info.get("units", "—"),
                    info.get("description", ""),
                )
                table.add_row(*(Text(cell) for cell in cells))
                html.append(
                    "<tr>"
                    + "".join(f"<td>{escape(cell)}</td>" for cell in cells)
                    + "</tr>"
                )
        console.print(table)
        html.append("</table></section>")
    if "assumptions" in run.metadata:
        note = "Reduction assumptions · " + str(run.metadata["assumptions"])
        console.print(note, style="yellow")
        html.append(f"<aside>{escape(note)}</aside>")
    return "\n".join([*html, "</body></html>"])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "source",
        type=Path,
        nargs="?",
        help="UCNS3D directory. Omit for synthetic data.",
    )
    parser.add_argument(
        "--output", type=Path, help="Fresh run directory. Default is temporary."
    )
    parser.add_argument(
        "--html", type=Path, help="Save a new standalone schema preview."
    )
    parser.add_argument(
        "--schema",
        type=Path,
        default=Path(__file__).with_suffix(".toml"),
        help="User-defined field labels and source units.",
    )
    parser.add_argument(
        "--assume-partial-density",
        action="store_true",
        help="Use the companion XY reduction on non-overlapping cells.",
    )
    parser.add_argument(
        "--steps",
        type=int,
        nargs="+",
        help="Limit the optional species reduction to these steps.",
    )
    args = parser.parse_args()
    if args.steps and not args.assume_partial_density:
        parser.error("Species options require --assume-partial-density")
    if args.assume_partial_density and args.source is None:
        parser.error("Species reduction needs a real run directory")

    if args.html and args.html.exists():
        parser.error(f"Schema preview already exists: {args.html}")

    def adapter(raw) -> ca.Run:
        steps = (
            (args.steps or list(raw.snapshots)) if args.assume_partial_density else None
        )
        return adapt(
            raw,
            schema=schema,
            species_steps=steps,
            synthetic=args.source is None,
        )

    try:
        schema = ReaderSchema.load(args.schema)
        if args.source is None:
            run = adapter(demo())
        else:
            reader = ca.LegacyReader(import_module("ucns3d_reader").read_run, adapter)
            run = ca.read(args.source, reader=reader)
        with TemporaryDirectory() as folder:
            path = args.output or Path(folder) / "run"
            run.write(path)
            html = render(path, Console(markup=False, highlight=False))
            if args.html:
                with args.html.open("x", encoding="utf8") as output:
                    output.write(html)
    except ModuleNotFoundError as exc:
        parser.error(
            f"{exc}. Put the external reader and required companion on PYTHONPATH."
        )
    except (OSError, ValueError, TypeError, KeyError, ca.AnalysisError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
