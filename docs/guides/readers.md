# Adding a reader

Pass two callables to `LegacyReader(parser, adapter)`. The parser receives a `pathlib.Path` and returns a Python object. The adapter turns that object into a validated `Run`. Keep private parsers and simulation files outside the repository.

!!! warning "No built-in solver readers"
    You must supply and validate the parser and adapter for your data. The CSV example below is application code, not a bundled reader.

## Multiple output files

Use `ca.read(folder, readers=[read_history_file, read_problem_file])` when
different outputs supply the observations and their meaning. Each callable
receives a path. A problem reader can return a `Catalogue` directly or via
`LegacyReader`. Join on stable string IDs, preserving any leading zeros.
See [ALE connectivity](../examples/ale.md) for the complete workflow.

## Large inputs

!!! warning "No streaming pipeline"
    The parser may select data at the source, but validation, conversion and writing are not end-to-end streaming operations. Representative multi-TB performance has not been verified.

For a multi-TB source, first identify which data produce the history you need. For example, a solver may write a small timestep log alongside much larger spatial snapshots. Read the log directly if it contains the required quantities.

When the format supports selective access, configure the parser to read just the relevant fields, partitions or time range. Pass a wrapper or a configured callable to `LegacyReader`. A later `sel()` only filters the adapted history. It cannot send a selection back to the parser.

A parser can read chunks internally and return a smaller result. Returning a generator alone does not make validation, conversion or writing stream. Check [memory use by operation](../concepts.md#memory-use) before scaling up.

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

The example assumes known units and complete values. Define how your parser handles missing tokens, precision and malformed rows. For a time-only example, see the [CSV adapter](../examples/runnable.md#time-only-csv-adapter).

## Validate a new reader

1. Inspect a sanitised result. Check field names, dtypes, source units, material IDs, sampling grids and restart boundaries against trusted output.
2. Choose a [history layout](../concepts.md#choose-a-layout). Align values by their actual keys and split repeated restart keys into separate runs. Keep [spatial fields](../examples/structures.md) separate.
3. Construct an Arrow table with `time`, numeric quantities and, for a material history, `material`. Preserve the difference between null, NaN, zero and absence. Supply source units and use a [schema](../examples/runnable.md#how-a-reader-and-schema-work-together) for aliases or conversion.
4. Keep backing buffers valid for later scans and writes. If a parser closes a memory map or HDF5 resource, copy any dependent data into owned buffers first.
5. Write and reopen the run without the parser. Compare keys and values against an [independent reference](development.md#test-data), including shuffled rows, irregular times and missing observations.

See the [UCNS3D example](../examples/ucns3d.md) for a code-specific integration.
