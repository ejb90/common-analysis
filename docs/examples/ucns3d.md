# UCNS3D reader and schema

Start with a synthetic restart, then use the same adapter with an external
UCNS3D reader. The example writes a run, reopens it for validation and renders
the stored columns, dtypes, units and observation counts.

## Try the example

From a checkout, choose fresh output paths.

```sh
uv run python examples/ucns3d.py --output demo-run --html schema.html
```

Open `schema.html` in a browser. The terminal shows the same information.
Omit `--output` for a temporary run or `--html` for terminal output alone.

| Synthetic dataset | Rows | Time range | Stored quantities |
| --- | ---: | --- | --- |
| `timesteps_001` | 2 | 0 to 0.1 | `step` (int64), `dt` (float64) |
| `timesteps_002` | 3 | 0 to 0.1 | `step` (int64), `dt` (float64) |
| `snapshot_index` | 2 | 0 to 0.1 | `step` (int64), `pieces` (int64) |

Time restarts at zero in the example. Both segments survive. Every dataset
has its own float64 time coordinate. Snapshot times stay independent of the solver log.

## Declare the reader schema

Copy `examples/ucns3d.toml` to a case-specific file outside the repository.
This is the complete template used by the example.

```toml
--8<-- "examples/ucns3d.toml"
```

The table heading identifies the reader field. Edit `name` to rename the stored
quantity. The adapter retains the source name and source units in the manifest.
It checks the declared dtype against the reader output before writing.
Material IDs come from the companion reduction for the selected problem.

**Your schema supplies the units.** The adapter accepts any nonblank label,
including solver-specific units. A declaration leaves every number unchanged.
For a case recorded in seconds, set `time_units = "s"` and `units = "s"`
under `[dt]`. To rename the timestep quantity, replace the entire `[dt]` section with

```toml
[dt]
dtype = "float64"
name = "timestep_size"
units = "s"
description = "Solver timestep size"
```

Run with `--schema /path/to/case.toml`. For the synthetic example the first
segment now renders as follows.

| Role | Source | Column | Arrow dtype | Units | Meaning |
| --- | --- | --- | --- | --- | --- |
| coordinate | time | time | float64 | s | |
| quantity | step | step | int64 | 1 | Solver iteration |
| quantity | dt | timestep_size | float64 | s | Solver timestep size |

To convert actual values, use [Schema.apply](runnable.md#convert-one-history-independently)
after reading. For example, converting 0.1 s to milliseconds gives 100 ms.
Changing only the TOML label to `ms` would declare the original value to be 0.1 ms.

## Read a solver run

Put the directory containing your external `ucns3d_reader.py` on the Python
import path. Supply the run directory containing `history.txt` and/or
`PAR_*.pvtu` manifests. These commands assume a POSIX shell.

```sh
export PYTHONPATH=/path/to/ucns3d-reader
uv run python examples/ucns3d.py /path/to/run \
    --schema /path/to/case.toml --output processed-ucns3d --html run-schema.html
```

By default the example indexes the snapshots without reading each VTU piece.
For an optional 2D species history, place the companion
`export_species_history.py` beside the reader. For a case where you interpret
the fields as partial densities in kg/m³ and coordinates in metres, set
`[integral]` to `name = "mass_per_depth"` and `units = "kg/m"` in your copy.
Keep its dtype and description. Choose snapshot steps present in your run.

```sh
uv run python examples/ucns3d.py /path/to/run \
    --schema /path/to/case.toml --assume-partial-density --steps 0 100 \
    --output with-species --html species-schema.html
```

Omit `--steps` to reduce all snapshots. The flag only limits the material
history. The snapshot index and timestep histories remain complete.
See the [reader contract and reduction assumptions](../guides/ucns3d.md).

## Label materials for one problem

If the reduction reports `species_1` and you know this is the bubble,
save the following in `labels.toml` and add `--overrides labels.toml` to the
species command. The preview shows `species_1 (Bubble)`. The original ID
stays in Parquet. Unknown IDs raise an error. Remove any old `materials`
array from the reader schema.

```toml
[materials.species_1]
display_name = "Bubble"
```

For names and properties from a second output file, see the
[ALE reader example](ale.md).

## Inspect the result without the reader

```python
import common_analysis as ca

run = ca.open("with-species")
print(run.datasets)
print(run["material_history"].materials)
print(run["material_history"]["mass_per_depth"].to_arrow())
print(ca.read_manifest("with-species")["datasets"]["material_history"]["summary"])
```

The input TOML belongs to this example. The generated `manifest.json`
describes the actual saved datasets and is sufficient for schema previews.
The standard Parquet run can be reopened without the TOML or external modules.
