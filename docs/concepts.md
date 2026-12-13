# Concepts and data contract

## Choose a layout

A `Run` pairs scalar simulation metadata with one or more named histories. Choose the layout by the keys that uniquely identify each observation.

| Observations | Access | Type | Unique key |
| --- | --- | --- | --- |
| One row per material at each observed time | `run["material_history"]` | `Dataset` | `(time, material)` |
| One row per observed time, such as solver step size | `run["time_series"]` | `TimeSeries` | `time` |
| One row per recorded region and material at each time | `run["region_material_history"]` | `Dataset` | `(time, region, material)` |
| One row per probe at each time | `run["probe_history"]` | `Dataset` | `(time, probe)` |

All layouts store each quantity in a numeric column. For example, `history["density"]` returns a view with a name, units, description, Arrow dtype and dimensions. Calling `to_arrow()` returns the coordinate columns and the selected quantity.

These are the default names for `Run(history, metadata)`. To choose your own
names or combine multiple histories of different layouts, pass
`Run(datasets={"material_history": materials, "global_history": energy}, metadata=metadata)`.
Names may contain ASCII letters, digits, underscores and hyphens, cannot start
with a hyphen and must be distinct ignoring case. The names `material_history` and `time_series` are
reserved for their respective layouts.

Use `run.datasets` for the names, `run.histories` for the read-only mapping and
`run[name]` for a specific history. The shortcut `run.history` requires exactly
one dataset. See [a complete example](examples/runnable.md#multiple-histories-and-discovery).

## Discovery costs

| Query | Work performed |
| --- | --- |
| `ca.read_manifest(path)` | Reads only the JSON manifest and checks its basic structure. No verification against Parquet or metadata. |
| `ca.open(path)` | Checks all files, scans each history’s coordinates and verifies saved summaries. |
| `print(run)`, `print(history)`, `print(quantity)`, `run.summary()`, `history.summary()` | Uses cached counts, names and schema information. No data scan. |
| `history.quantity_names`, `n_quantities`, `n_times`, `n_observations`, `time_range` | Cached for all layouts. Material histories also cache `materials` and `n_materials`. |
| `history.times`, `quantity.times`, `quantity.time_range` | Reads coordinates on demand, respecting any selection. Times are sorted and unique. An empty selection has range `None`. |

Ranges describe observed rows, including null measurements. The Python range
is a tuple in stored units. Structured summaries use JSON-compatible lists.
Printed previews show at most six entries per collection.

## Coordinates and missing data

- Use finite, non-null Arrow `float64` times. Positive and negative zero identify the same time. Use nonblank Arrow strings for stable IDs on every non-time dimension.
- Split restart segments into separate runs if keys repeat. Input rows may be shuffled. Sort explicitly for chronological output.
- Align every quantity by its observed keys before constructing a table. Equal column lengths alone cannot establish alignment. Keep [different sampling grids](examples/structures.md#different-sampling-grids) separate.
- Preserve absent rows, nulls, NaNs and zeros separately. If a material disappears, leave its later rows absent. A null measurement still belongs to an observed row.

Declare categorical dimensions with `Dataset(..., dimensions=("time", "region", "material"))`.
Use `history.labels` for observed IDs and `run.catalogue.entities` for all
definitions. The [ALE example](examples/ale.md) separates static links from
time-dependent observations.

## Units and metadata

Supply a nonblank unit label for time and each quantity. A `Field` describes one quantity. An optional [schema](examples/runnable.md#how-a-reader-and-schema-work-together) validates dimensions, maps aliases and enables explicit conversion. Select in the units of the resulting history.

Run metadata uses nonblank string keys and JSON scalar values. These can be strings, integers, finite floats, booleans or `None`. Keep nested structures outside the metadata.

## Numerical precision

Histories accept signed and unsigned 8, 16, 32 and 64-bit integers and
`float16`, `float32` and `float64`. Selection, `between`, Arrow tables and
Parquet round trips preserve the stored dtype. Text exports such as CSV do
not record dtypes.

| Operation | Precision and missing values |
| --- | --- |
| `between` | Compares integers in their original type, rounding fractional bounds inward. Floating comparisons use double precision. Only finite values inside the inclusive interval pass. |
| `min` and `max` | Preserve exact integer extrema. Half-precision values widen to single precision for comparison. Results are Python integers or floats. |
| `mean` | Sums finite samples exactly, then rounds the quotient once to a Python float (binary64). Each observation has equal weight. |
| `moving_average` | Uses exact running sums and returns an Arrow `float64` column. Incomplete windows and windows containing null, NaN or infinity yield null. |

All three reductions ignore nulls, NaNs and infinities. A group without finite
samples returns `None`. Absent observations contribute no rows. Arithmetic
operates on the values actually stored, so earlier rounding in a solver or
parser cannot be undone.

For example, the mean of `[1e16, 1.0, -1e16]` is approximately `0.3333333333333333`,
and the mean of `[1e308, 1e308]` is `1e308`. The final binary64 result can
still round, including to zero for very small magnitudes. Above `2**53`, pass
integer thresholds as integers to distinguish consecutive counts. A mean
can round to a neighbouring representable value even for a single count.

Unit conversions that change scale or offset use float64 and Arrow's safe
cast. Large integer inputs outside the guaranteed exact range can be rejected
even if a particular integer is representable. Unsafe casts and unexpected
non-finite conversion results raise [`NumericalError`](reference/index.md#handling-errors).

## Memory use

!!! warning "No end-to-end streaming"
    Validation, schema conversion and writing can require the retained history to fit in memory. Multi-TB performance has not been verified.

A multi-TB source can contain a small history. If the source format allows it, have the [reader](guides/readers.md#large-inputs) extract only the required observations.

| Operation | What enters memory |
| --- | --- |
| `read(..., reader=...)` | The parser returns its result before the adapter runs. The parser controls how much source data it reads. |
| Construct a history or call `open()` | All coordinate columns and the data needed to check uniqueness, even for a later narrow selection. |
| Apply a `Schema` | The full history and any converted columns. |
| Call `sel()` | A filter expression. This step defers the quantity scan. |
| Call `to_arrow()` | The selected rows and projected columns as an Arrow table. |
| Reduce, filter, smooth or plot | The selected table and working data such as sorted rows. |
| Call `write()` | One complete history table at a time. [Forced replacement](examples/files.md#replacing-a-processed-run) also reads the staged output for validation. |

Means use Python integers for exact accumulation, which costs more CPU than a native floating-point sum. Moving windows add and remove each sample at most once. For wide windows, a second cursor reads outgoing values from the selected table to bound temporary storage.

Selecting after `read()` cannot reduce the original parser's memory use. A memory-mapped input can still lead to large allocations in the adapter or writer. Measure peak memory across the workflow before scaling up.
