# Python API

Import the package with `import common_analysis as ca`. Use `ca.read` for raw output and `ca.open` for an existing [Parquet run](../examples/files.md#parquet).

!!! warning "API scope"
    Raw input requires a caller-supplied parser. Runs contain named time-only series or labelled histories, and `Run.write` supports the framework Parquet layout only. See [scope and limits](../index.md#scope-and-limits).

## Reading and storage

::: common_analysis.read

::: common_analysis.LegacyReader

::: common_analysis.read_history

::: common_analysis.Entity

::: common_analysis.Catalogue

See [discovery costs](../concepts.md#discovery-costs) and the [multi-history example](../examples/runnable.md#multiple-histories-and-discovery).

::: common_analysis.read_manifest

::: common_analysis.open

::: common_analysis.Run

## History layouts and selections

Use `sel()` to build a filtered view and `to_arrow()` to execute the scan.

::: common_analysis.Dataset

::: common_analysis.Field

::: common_analysis.Quantity

::: common_analysis.TimeSeries

::: common_analysis.TimeSeriesQuantity

## Schemas and conversion

::: common_analysis.Variable

::: common_analysis.Schema

## Processing and plotting

::: common_analysis.between

::: common_analysis.reduce_time

::: common_analysis.moving_average

::: common_analysis.plot

## Handling errors

Catch `ca.AnalysisError` for package-defined failures. To distinguish user input from a damaged run, catch the specific error first.

| Exception | When to catch it | Also caught by |
| --- | --- | --- |
| `ca.ValidationError` | Invalid coordinates, metadata or selection arguments | `ValueError` |
| `ca.UnitConversionError` | Unknown or incompatible units, or conversion without opt-in | `ca.ValidationError` |
| `ca.SchemaTypeError` | Wrong declared or actual field type | `TypeError` |
| `ca.NumericalError` | Unsafe numeric conversion, unrepresentable floating range bound or non-finite arithmetic result from finite inputs | `ArithmeticError` |
| `ca.StorageError` | Invalid saved layout, file type or content | `ValueError` |

Filesystem failures such as `FileNotFoundError`, `FileExistsError` and `PermissionError` retain their standard types. Missing dataset and quantity keys raise `KeyError`. External parsers and numerical libraries can raise their own exceptions.
