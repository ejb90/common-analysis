# Concepts and data contract

## Choose a layout

A `Run` pairs scalar simulation metadata with one history. Choose the layout by the keys that uniquely identify each observation.

| Observations | Access | Type | Unique key |
| --- | --- | --- | --- |
| One row per material at each observed time | `run["material_history"]` | `Dataset` | `(time, material)` |
| One row per observed time, such as solver step size | `run["time_series"]` | `TimeSeries` | `time` |

Both layouts store each quantity in a numeric column. For example, `history["density"]` returns a view with a name, units, description, Arrow dtype and dimensions. Calling `to_arrow()` returns the coordinate columns and the selected quantity.

!!! warning "One history per run"
    Multiple datasets, spatial fields, general multidimensional arrays, joins and interpolation are not supported. See [other data structures](examples/structures.md).

## Coordinates and missing data

- Use finite, non-null Arrow `float64` times. Positive and negative zero identify the same time. Use nonblank Arrow strings for stable material IDs.
- Split restart segments into separate runs if keys repeat. Input rows may be shuffled. Sort explicitly for chronological output.
- Align every quantity by its observed keys before constructing a table. Equal column lengths alone cannot establish alignment. Keep [different sampling grids](examples/structures.md#different-sampling-grids) separate.
- Preserve absent rows, nulls, NaNs and zeros separately. If a material disappears, leave its later rows absent. A null measurement still belongs to an observed row.

## Units and metadata

Supply a nonblank unit label for time and each quantity. A `Field` describes one quantity. An optional [schema](examples/runnable.md#how-a-reader-and-schema-work-together) validates dimensions, maps aliases and enables explicit conversion. Select in the units of the resulting history.

Run metadata uses nonblank string keys and JSON scalar values. These can be strings, integers, finite floats, booleans or `None`. Keep nested structures outside the metadata.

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
| Call `write()` | The complete table. [Forced replacement](examples/files.md#replacing-a-processed-run) also reads the staged output for validation. |

Selecting after `read()` cannot reduce the original parser's memory use. A memory-mapped input can still lead to large allocations in the adapter or writer. Measure peak memory across the workflow before scaling up.
