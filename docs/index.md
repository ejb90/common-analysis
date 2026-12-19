# common-analysis

Part of the Common Tools suite. [common-tools](https://ejb90.github.io/common-tools/) · [common-analysis](https://ejb90.github.io/common-analysis/) · [common-models](https://ejb90.github.io/common-models/) · [common-qa](https://ejb90.github.io/common-qa/) · [common-workflows](https://ejb90.github.io/common-workflows/)

Use `common_analysis` to turn simulation output into a labelled history. Select observations, calculate a peak or moving average, and save a Parquet run you can reopen without the source files or parser.

[Get started](quickstart.md){ .md-button .md-button--primary }
[Connect a reader](guides/readers.md){ .md-button }

## Choose a starting point

| Goal | Guide |
| --- | --- |
| Explore independent sampling grids | [Multiple histories](examples/runnable.md#multiple-histories-and-discovery) |
| Explore declared links and recorded pairs | [ALE materials and regions](examples/ale.md) |
| Select a material over a time range | [Material histories](examples/histories.md) |
| Map solver fields and render a schema | [UCNS3D example](examples/ucns3d.md) |
| Read a time-only CSV | [Time series](examples/runnable.md#time-only-csv-adapter) |
| Convert units, smooth a series or plot observations | [Runnable examples](examples/runnable.md) |
| Reopen a run or export a selection | [Files and formats](examples/files.md) |
| Check a function signature | [Python API](reference/index.md) |
| Inspect a saved run in a terminal | [Command line](cli.md) |

## Scope and limits

A run groups named labelled histories and time-only series. You provide a parser and adapter for raw simulation output; the package stores processed runs in its own Parquet layout.

!!! warning "Unsupported data and operations"
    Spatial fields, dense multidimensional arrays, time joins and interpolation are not supported. Keep [spatial fields and separate sampling grids](examples/structures.md) in their original structures.

!!! warning "Memory and validation"
    End-to-end streaming is not supported. The retained history must fit in memory for conversion and writing; see [memory use](concepts.md#memory-use). Tests use synthetic data; real solver output and multi-TB performance have not been verified.
