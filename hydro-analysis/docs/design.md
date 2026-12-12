# Hydrocode analysis framework

## User goals

A Python package for custom plaintext and HDF5 simulation output. The existing Python reader uses mmap across files and returns nested dictionaries. Users want to select data, export it in standard formats, reopen it without the parser, and filter, combine, smooth and reduce quantities. About 90% of use is one value per quantity, material and time. Dense multidimensional and sparse data also occur, including reaction values per energy bin per cell per time.

qa_tool is the final aggregator. This project produces files for it. Standalone Python use is equally important.

## Design status

Parquet first reflects the user's workload. Other details below are proposals to test. The real parser, example files, units and restart conventions were unavailable during planning. No parser performance claims have been verified. Assume “zar” means Zarr and SSV means space-separated values until confirmed.

## Logical model

A Run holds simulation metadata and named datasets. A Dataset groups quantities sharing a coordinate structure. A Quantity is a labelled view with units, description, dtype and dimensions. Start with simple wrappers and expose native objects. Prefer explicit dataset lookup. A run-level quantity shortcut should fail on ambiguous names.

Use one row per observed (time, material) pair and one typed column per quantity. Example synthetic table, with seconds, kg/m³, K and Pa respectively.

| time | material | density | temperature | pressure |
| ---: | --- | ---: | ---: | ---: |
| 0.0 | steel | 7800 | 300 | 100000 |
| 0.0 | air | 1.20 | 305 | 100000 |
| 0.1 | steel | 7799 | 302 | 100020 |
| 0.1 | air | 1.19 | 306 | 100010 |

Use stable material IDs where names are ambiguous. Preserve labels. Avoid encoding materials into column names or storing unlike quantities in a single value column by default. Keep global histories and quantities with different sampling grids separate. Represent absent rows, null observations, NaN and zero distinctly. When times repeat across restarts, add a segment or cycle key, or reject with an actionable diagnostic until supported.

## Proposed Python workflow

These are design examples, not existing library calls. The first task covers only the core round trip.

```python
import hydro

reader = hydro.LegacyReader(parser=existing_parser, adapter=normalise)
run = hydro.read("outputs/", reader=reader)
history = run["material_history"]
rho = history["density"].sel(material="steel")
run.write("processed/", format="parquet")
restored = hydro.open("processed/")
assert restored["material_history"]["density"].sel(material="steel").units == rho.units
```

Later additions, in approximate order of demand

```python
catalog = hydro.inspect("outputs/", reader=reader)
run = hydro.read(
    "outputs/",
    reader=reader,
    quantities=["density", "temperature"],
    materials=["steel", "air"],
    time=slice(0, 100),
)
history = run["material_history"]
temp = history["temperature"]
peak = temp.max(dim="time")
smooth = temp.smooth(dim="time", method="moving_average", window=5)
history["temperature_smoothed"] = smooth
history.write("materials.parquet", compression="zstd")
temp.sel(material="steel").write("steel.csv", metadata=True)
run.export("qa/run_001/", profile="qa_tool", quantities=["density", "temperature"])
```

Provide labelled sel, positional isel, where, native conversions and explicit computation boundaries. Consider concat along run, exact alignment by default, explicit inner joins, interpolation with tolerances, differentiation, integration and unit conversion. Never align unrelated records by row position. Report expensive conversions before densifying. Preserve derivation parameters, input identifiers and versions.

## Storage choices

| Format | Role | Trade-off |
| --- | --- | --- |
| Parquet | Default histories, diagnostics and sparse coordinate tables | Excellent column selection. Flattening full dense fields multiplies rows. |
| Zarr | Dense chunked arrays such as pressure(time,y,x) | Choose chunk shapes by measured access patterns and HPC file-count limits. |
| CSV / SSV | Human-readable exchange with configurable delimiter and quoting | Use schema sidecars for typed reload. Document precision and missing tokens. |
| JSON | Metadata and small datasets | Specify handling of nonfinite numbers and large integers. |
| HDF5 | Custom input via h5py | Consider standardised output only if needed. |

Offer explicit format overrides. Reject unsupported conversions clearly. A plain user-supplied CSV may need a mapping. Promise full round trips only for documented profiles. Never silently flatten an entire run across unrelated dimensions.

Proposed processed directory contains manifest.json, metadata.json and material_history.parquet. Add global_history.parquet, fields.zarr, spectra.parquet and derived products only when present. Make full-run writes safe against partial failure and accidental overwrites.

Example manifest fragment for a density-only run

```json
{
  "schema_version": "1.0",
  "datasets": {
    "material_history": {
      "path": "material_history.parquet",
      "format": "parquet",
      "dimensions": ["time", "material"],
      "coordinates": {
        "time": {"units": "s", "dtype": "float64"},
        "material": {"dtype": "string"}
      },
      "quantities": {
        "density": {"units": "kg/m^3", "dtype": "float64", "description": "Material average density"}
      }
    }
  }
}
```

Keep simulation metadata separate. Embed the dataset schema in Parquet metadata for standalone use. Define schema version handling and fail clearly if manifest and embedded schema disagree. Test preservation through the chosen writer.

## Reader design

Keep the mmap parser initially. Inject a callable and a format-specific mapping function. Validate coordinate lengths, key uniqueness, dtypes and units before assembling columns. A legacy adapter can filter after parsing but should disclose that it loads everything. Keep custom mappings outside the generic data model.

Proposed future reader protocol

```python
class Reader(Protocol):
    def probe(self, source: Path) -> bool: ...
    def inspect(self, source: Path) -> Catalog: ...
    def read_batches(
        self, source: Path, selection: Selection
    ) -> Iterator[DataBatch]: ...
```

Catalog describes datasets, fields, coordinates, units, files and cheap size estimates. Batches carry dataset identity and typed Arrow record batches or labelled array blocks. Define resource lifetimes so arrays never refer to closed mappings. Support explicit reader selection when discovery is ambiguous. Private readers can register through package entry points later.

Profile parsing, Python object construction, normalisation and writing separately. Compare current reader, typed NumPy block parsing, indexed mmap and buffered streaming. Cache offsets only with source invalidation. Account for changes to files and incomplete final records. Push selections down to h5py slices and text sections where possible. Benchmark full and selective reads, cold and warm caches, throughput, peak RSS, output size and repeatability. Consider parallelism or compiled code only after measurement.

## Analysis and backends

Provisional choices are Polars for lazy histories, PyArrow for Parquet metadata and batches, NumPy for numerical work. Expose pandas/Arrow conversions. Add Xarray with Zarr for dense fields, optional Dask for large workloads, SciPy for filters and Pint for unit conversions when needed. Avoid a universal dataframe reimplementation.

- Require compatible units before addition or comparison. Preserve original units and conversion history. Avoid per-element unit objects.
- Distinguish extensive totals from intensive quantities. For mixture density use total mass divided by total volume where physically appropriate. Require explicit weighting and handle zero denominators.
- Smooth independently by material and segment in time order. Define edge, missing-value and gap handling. Distinguish sample-count from physical-time windows on irregular grids.
- Sparse rows can use time, cell, energy_bin, reaction_id, value. Record the coordinate domain and whether absent values are zero, missing or undefined. Store energy bin edges and whether values are per bin or differential. Preserve mesh identity when cells change.
- A dense 1000 × 100000 × 100 float64 field is 80 GB before coordinates. Avoid implicit Cartesian products, especially for sparse tables. Check dense and sparse results on a small equivalent example.

## QA export contract

Repository git@github.com:ejb90/qa_tool.git. Check the intended downstream version against [ingestion](https://github.com/ejb90/qa_tool/blob/main/docs/ingestion.md) and [artifact plotting](https://github.com/ejb90/qa_tool/blob/main/qa_tool/webapp/artifacts.py) before integration tests.

Publish a small directory per run with metadata.json and material_history.parquet. Keep full scientific stores separate. Default ingestion expects uid, model, version and parseable date. Use stable scalar names, types and units for metrics. Example synthetic metadata

```json
{"uid":"run_001","model":"example","version":"v1.0","date":"2026-12-12T12:00:00Z","peak_temperature_K":306.0}
```

Use time, string material and numeric quantity columns. Exclude numeric identifiers that the dashboard might plot. Keep filenames, quantity names and material labels consistent across comparisons. Publish curated reductions for large fields. Treat bounded dashboard previews as visual aids. Compute metrics from complete data. Downstream command is qa-tool ingest qa/run_001. Use a temporary database for tests.
