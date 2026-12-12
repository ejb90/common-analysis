# common-analysis

Use `common_analysis` to turn simulation output into a labelled history. Select observations, calculate a peak or moving average, and save a Parquet run you can reopen without the source files or parser.

[Get started](quickstart.md){ .md-button .md-button--primary }
[Connect a reader](guides/readers.md){ .md-button }

## Choose a starting point

| Goal | Guide |
| --- | --- |
| Select a material over a time range | [Material histories](examples/histories.md) |
| Read a time-only CSV | [Time series](examples/runnable.md#time-only-csv-adapter) |
| Convert units, smooth a series or plot observations | [Runnable examples](examples/runnable.md) |
| Reopen a run or export a selection | [Files and formats](examples/files.md) |
| Check a function signature | [Python API](reference/index.md) |

## Scope and limits

Each run contains one material history or one time-only series. Keep [spatial fields and separate sampling grids](examples/structures.md) in their original structures until you can map them to a supported history.

For multi-TB inputs, start with [memory use](concepts.md#memory-use). The current API expects the retained history to fit in memory during conversion and writing. The [test suite](guides/development.md) uses synthetic data. Validation against real solver output is still pending.
