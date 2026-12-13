# Command line

The base installation includes the command line. From a checkout, prefix each command with `uv run`.

```sh
common-analysis --help
common-analysis --version
common-analysis inspect processed
```

!!! warning "CLI scope"
    The CLI only inspects standard saved runs. Raw input conversion, selection, export, plotting and custom file paths are not available as CLI commands; use the Python API.

`inspect` opens a saved common-analysis run and shows each dataset’s name, dimensions, observation count, time range,
quantities, units, descriptions, and metadata. It checks the saved run using
the same validation as `common_analysis.open`. It does not read arbitrary
Parquet files or convert raw solver output; use a [reader adapter](guides/readers.md)
for those tasks.
