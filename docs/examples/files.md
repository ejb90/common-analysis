# Files and formats

| Format | Input | Output | Units and metadata |
| --- | --- | --- | --- |
| [Parquet](#parquet) | Reopen a framework run; other Parquet inputs need a parser | Framework run via `Run.write` | Preserved in the framework run's manifest and Parquet schema |
| [CSV](#csv) | External parser | Export an Arrow table with PyArrow | Not retained by plain CSV |
| [SSV](#ssv) | External parser | No built-in exporter | Depends on the parser or external exporter |
| [JSON](#json) | External parser | Framework manifest and metadata sidecars | Sidecars describe a framework run; arbitrary JSON is not a run store |
| [HDF5](#hdf5) | External parser | No built-in exporter | Depends on the parser or external exporter |
| [Zarr](#zarr) | External parser | No built-in exporter | Depends on the parser or external exporter |
| [Arrow IPC](#arrow-ipc) | External parser | Export an Arrow table with PyArrow | Include schema metadata explicitly when needed |

Input formats are supplied by a caller's parser; `common_analysis` does not discover or automatically decode them. See [adding readers](../guides/readers.md) for the parser and adapter interface. `Run.write` currently supports only the framework's Parquet layout.

## Parquet

The framework uses [PyArrow’s Parquet support](https://arrow.apache.org/docs/python/parquet.html) to write and read the data file. Use a fresh destination for this example.

```python
import common_analysis
from common_analysis import synthetic

run = common_analysis.read(
    "unused", reader=common_analysis.LegacyReader(synthetic.parse, synthetic.adapt)
)
run.write("parquet-example", format="parquet")
restored = common_analysis.open("parquet-example")
print(restored.metadata)
print(restored["material_history"]["density"].to_arrow())
```

The output directory contains `manifest.json`, `metadata.json` and either `material_history.parquet` or `time_series.parquet`. Version 1.0 covers plain runs. Version 1.1 adds display names and source provenance. Each embeds the manifest in the Parquet schema under `hydro.manifest`; reopening checks it against the sidecar and physical schema. Keep the directory intact. `common_analysis.open` reads this layout, not arbitrary Parquet files.

To inspect the embedded manifest without loading the observation columns, read the Parquet schema.

```python
import pyarrow.parquet as pq

schema = pq.read_schema("parquet-example/material_history.parquet")
print(schema.metadata[b"hydro.manifest"].decode())
```

## CSV

For input, see the [CSV reader](../guides/readers.md#a-complete-csv-input-example). To export a selection from the run above, use [PyArrow’s CSV module](https://arrow.apache.org/docs/python/csv.html).

```python
import pyarrow.csv as csv

selection = restored["material_history"]["density"].sel(material="steel")
csv.write_csv(selection.to_arrow(), "density.csv")
```

The CSV contains coordinate and value columns, but does not preserve units, descriptions or run metadata. It is not a framework run store.

## SSV

Space-separated values can be read by a caller-supplied parser. The package has no built-in SSV reader or exporter; define column names, units and missing-value handling in the adapter.

## JSON

The framework uses Python’s standard-library [`json` module](https://docs.python.org/3/library/json.html) to write `manifest.json` and `metadata.json` as sidecars in a Parquet run directory. The manifest describes datasets, coordinates, units and quantities; metadata contains the run's scalar metadata. They are part of the store and are not a standalone JSON export of the observations. Other JSON input requires a caller-supplied parser.

## HDF5

Read code-specific HDF5 files with a caller-supplied parser and map their contents through an adapter. The package does not provide a generic HDF5 reader or exporter. A custom reader could use [h5py](https://docs.h5py.org/), which is not a package dependency.

## Zarr

Read code-specific Zarr data with a caller-supplied parser and adapter. The package has no built-in Zarr reader or exporter. A custom reader could use [Zarr-Python](https://zarr.readthedocs.io/), which is not a package dependency.

## Arrow IPC

Quantity selections expose Arrow tables through `to_arrow()`, which can be exported using [PyArrow’s IPC writer](https://arrow.apache.org/docs/python/ipc.html). Set metadata explicitly for the exported selection. A reopened table can carry the original run manifest, which describes the full dataset. Arrow IPC is not a `Run.write` format.

## Replacing a processed run

By default, writing to any existing path raises `FileExistsError`. Pass `run.write(path, force=True)` or use `uv run python main.py processed --force` to replace a complete, readable run. Files, symlinks, unrelated directories and runs with extra entries are refused. The option applies only to framework run directories. Third-party exporters have their own overwrite rules.

The writer stages a sibling directory, reopens and validates the replacement, moves the original to a sibling backup, then renames the replacement into place. A failed rename triggers rollback. If rollback also fails, the exception identifies the retained backup. The two renames leave a brief gap. Use exclusive access, close readers and reopen the path afterwards. Following a process interruption, check for a sibling `.NAME.backup-*` directory before retrying.
