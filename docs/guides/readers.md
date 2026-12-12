# Adding readers for simulation codes

A reader is currently an explicitly supplied `LegacyReader(parser, adapter)`. The parser receives a `pathlib.Path` and returns any Python object; the adapter maps that object to a validated `common_analysis.Run`. This boundary accommodates code-specific plaintext, HDF5 or existing mmap parsers without placing private code or simulation files in this repository. It is eager: there is no discovery, streaming, inspection or selection pushdown API yet.

## A complete CSV input example

This example uses the standard library to read a known, simple CSV schema. Save the input as `history.csv`:

```csv
time,material,density
0.0,steel,7800.0
0.1,steel,7799.0
0.0,air,1.2
```

```python
import csv
from pathlib import Path

import common_analysis
import pyarrow as pa
import pyarrow.dataset as ds


def parse_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


def adapt_csv(rows: list[dict[str, str]]) -> common_analysis.Run:
    table = pa.table(
        {
            "time": pa.array([float(row["time"]) for row in rows], type=pa.float64()),
            "material": pa.array([row["material"] for row in rows], type=pa.string()),
            "density": pa.array(
                [float(row["density"]) for row in rows], type=pa.float64()
            ),
        }
    )
    history = common_analysis.Dataset(
        ds.dataset(table),
        "s",
        {
            "density": common_analysis.Field("kg/m^3", "Material density"),
        },
    )
    return common_analysis.Run(history, {"model": "csv example"})


reader = common_analysis.LegacyReader(parser=parse_csv, adapter=adapt_csv)
run = common_analysis.read("history.csv", reader=reader)
print(run["material_history"]["density"].sel(material="steel").to_arrow())
```

This example assumes every value is present and units are known; production readers must define parsing errors, missing tokens, numeric precision and unit provenance. For HDF5, use your own library and parser to extract arrays and metadata, then apply the same adapter contract. Do not assume a generic HDF5 layout.

## Map and validate a new code

1. Inspect a sanitised parser result: names, shapes, types, units, material IDs, independent grids and restart boundaries. Compare with trusted source output.
2. Decide which observations share a coordinate structure. For the supported history, construct each row from its actual key and align every quantity by key. Equal array lengths do not establish alignment. Reject ambiguous joins and repeated `(time, material)` keys; split restart segments.
3. Build an Arrow table with exactly `time`, `material` and numeric quantity columns; use float64 times, string IDs and explicit source-appropriate numeric dtypes. Supply `Field` units and descriptions, time units and finite scalar metadata. Preserve null, NaN, zero and absent rows distinctly.
4. If a parser closes mmap or HDF5 resources, copy data into owned buffers before closing them. Keep the backing data valid for all subsequent scans and writes.
5. Compare selected values and keys with independent trusted output, including shuffled records, irregular times, missing values, precision and restarts. Test a Parquet round trip and reopening without the original parser. Synthetic tests do not establish real-code parity.

## Extending to different structures

Keep parsing, normalisation and storage separate. For dense low-dimensional arrays, map to material rows only when the dimensions really are time and material and observed values are known. For sparse or high-dimensional inputs, preserve coordinate identity and missing/fill semantics externally until an appropriate dataset type exists. Do not reshape unrelated dimensions into material IDs or silently densify. For future backends, define dataset identity, dimensions, coordinate types and units, resource lifetime, selection semantics, storage and round-trip tests first. Compare sparse and dense results on a small equivalent fixture and measure memory and access patterns before selecting chunks or streaming designs. See [structure examples](../examples/structures.md) and the design proposal in `hydro-analysis/docs/design.md`.

## Example: adding a UCNS3D reader

This example shows how an external UCNS3D reader could be connected to `common_analysis` and how its output can be exported. UCNS3D can write a parallel unstructured-grid snapshot as a `PAR_<step>.pvtu` manifest and `OUT_<step>_<partition>.vtu` pieces. A code-specific reader can parse those files into a snapshot time and separate pieces containing points, cell connectivity, VTK cell types, and point, cell and field arrays. It can also parse solver history and diagnostic tables. Keep those structures and their original field names intact at the parsing boundary.

The package does **not yet ship a UCNS3D reader or a spatial dataset type**. Its current extension point accepts an external parser and an adapter; `LegacyReader` does not discover UCNS3D files or transform their contents automatically. An adapter can produce a time-only series or a time-by-material history. Do not represent mesh cells or probe locations as material IDs merely to fit that model. Retain spatial fields in the reader's own data structure until the framework supports them.

### Read, standardise and export solver timestep history

The experimental external reader's `read_history` returns timestep records with `step`, `time` and `dt`. An adapter can pass these into `common_analysis.TimeSeries`, supplying the coordinate and quantity units and descriptions. The parser must be available on the Python import path. This example uses `unknown` units because the input alone does not establish them; replace those labels after checking the solver configuration.

```python
from pathlib import Path

import common_analysis as ca
import pyarrow as pa
import pyarrow.csv as csv
import pyarrow.dataset as ds
from ucns3d_reader import read_history


def parse_latest_segment(path):
    records = read_history(path)
    if not records:
        raise ValueError("No timestep records found")
    # Start a new segment when simulation time restarts or repeats.
    starts = [0] + [
        i
        for i in range(1, len(records))
        if records[i]["time"] <= records[i - 1]["time"]
    ]
    return records[starts[-1] :]


def adapt_history(records):
    table = pa.table(
        {
            "time": pa.array([r["time"] for r in records], type=pa.float64()),
            "step": pa.array([r["step"] for r in records], type=pa.int64()),
            "dt": pa.array([r["dt"] for r in records], type=pa.float64()),
        }
    )
    history = ca.TimeSeries(
        ds.dataset(table),
        time_units="unknown",
        quantities={
            "step": ca.Field("1", "Solver iteration number"),
            "dt": ca.Field("unknown", "Time step size"),
        },
    )
    return ca.Run(history, {"source": "UCNS3D history.txt", "segment": "last"})


reader = ca.LegacyReader(parser=parse_latest_segment, adapter=adapt_history)
run = ca.read(Path("/path/to/run/history.txt"), reader=reader)
run.write("processed-timesteps", format="parquet")

restored = ca.open("processed-timesteps")
timestep = restored["time_series"]["dt"]
print(restored["time_series"].time_units, timestep.units, timestep.description)
csv.write_csv(timestep.to_arrow(), "timestep-size.csv")
```

The framework Parquet store preserves the coordinate units, field labels and run metadata. The selected CSV is a flat export and does not carry those labels. `TimeSeries` requires finite, unique times. This example explicitly selects the last segment after a repeated or decreasing time; earlier segments are not included. Adapt this policy to preserve or separately export every segment when needed. Rows are not sorted or interpolated.

### Standardising a material history

For a UCNS3D result that has been reduced to genuine material-level observations, standardise each observation as one row with a float64 `time`, a stable string `material` ID and numeric quantity columns. Supply an explicit `Field` for each quantity, including its units and description, and time units for the dataset. Record relevant provenance and assumptions as scalar run metadata. The framework validates the schema and rejects duplicate `(time, material)` keys; an optional [schema](../examples/runnable.md) checks names and units and allows explicit conversion. The framework never interpolates or infers material identity. Verify the UCNS3D field meanings, units and material mapping from the solver configuration before constructing these rows.

The following adapter illustrates that boundary. It assumes a separately implemented `read_ucns3d_material_rows` function has parsed the files and produced aligned material observations with the stated units. It is an integration pattern, not an included UCNS3D parser or a claim that arbitrary UCNS3D cell fields are material histories.

```python
from pathlib import Path

import common_analysis as ca
import pyarrow as pa
import pyarrow.dataset as ds


def parse_ucns3d(path: Path):
    # Implement with a UCNS3D reader and a validated material-level reduction.
    # Return records such as {"time": 0.0, "material": "species_1",
    #                         "mass_per_depth": 0.25}.
    return read_ucns3d_material_rows(path)


def adapt_ucns3d(rows):
    table = pa.table(
        {
            "time": pa.array([row["time"] for row in rows], type=pa.float64()),
            "material": pa.array([row["material"] for row in rows], type=pa.string()),
            "mass_per_depth": pa.array(
                [row["mass_per_depth"] for row in rows], type=pa.float64()
            ),
        }
    )
    history = ca.Dataset(
        ds.dataset(table),
        time_units="s",  # only if verified for this run
        quantities={"mass_per_depth": ca.Field("kg/m", "Material mass per unit depth")},
    )
    return ca.Run(history, {"source": "UCNS3D", "reduction": "2D area integral"})


reader = ca.LegacyReader(parser=parse_ucns3d, adapter=adapt_ucns3d)
run = ca.read("/path/to/ucns3d/run", reader=reader)
run.write("processed-ucns3d", format="parquet")
```

One possible reduction for a two-dimensional simulation is to integrate each species' cell-average partial density over cell area, yielding mass per unit out-of-plane depth. This is valid only if the fields really are partial densities, the geometry and units are known, and partition cells do not overlap. For example, names such as `rho vf1` and `rho vf2` alone do not establish their meaning or physical species. Check those assumptions against UCNS3D and the run configuration, preserve piece timestamps, and reject duplicate or inconsistent times rather than silently combining them.

### Reopen and export standardised data

The framework's Parquet output is a directory containing a manifest, metadata and a material history table. It can be reopened without the original parser. A selected quantity can then be exported using Arrow; CSV is a flat export and does not retain units, while the framework's Parquet store retains them.

```python
import common_analysis as ca
import pyarrow.csv as csv

run = ca.open("processed-ucns3d")
quantity = run["material_history"]["mass_per_depth"].sel(material="species_1")
print(quantity.units)
selected = quantity.to_arrow().sort_by("time")
csv.write_csv(selected, "species-1.csv")
```

This export is performed by PyArrow, not by `Run.write`: the latter currently supports only the framework's Parquet layout. See [Files and formats](../examples/files.md) for the storage contract.
