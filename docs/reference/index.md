# Python API

Import the package with `import common_analysis as ca`. Use `ca.read` for raw output and `ca.open` for an existing [Parquet run](../examples/files.md#parquet).

## Reading and storage

::: common_analysis.read

::: common_analysis.LegacyReader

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
