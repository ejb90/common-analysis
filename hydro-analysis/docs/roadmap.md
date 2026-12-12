# Implementation roadmap

## 0. Characterise the inputs

- [x] Collect synthetic fixtures for two materials and multiple quantities, including irregular times and a disappearing material.
- [ ] When available, inspect sanitised plaintext and HDF5 fixtures, dictionary keys, array types, source units and restart conventions. Compare with trusted parser output.
- [ ] Record workload sizes and benchmark baseline performance when real samples exist. Keep these pending if unavailable.

## 1. First working round trip

See the [example and verification commands](../../README.md). Coverage is synthetic only.

- [x] Implement callable legacy adapter, small Run/Dataset/Quantity API, material and time selection, Parquet writer, manifest and reopen path. Prefer lazy scans where practical.
- [x] Verify coordinate/value associations after shuffled inputs, dtypes, units, scalar metadata, missing rows, explicit nulls, NaNs and zeros. Test duplicate keys, unknown quantities, mismatched lengths and unsupported schema versions.
- [x] Demonstrate that reopening works without the parser or raw files. Test a selected series against independently specified expected values. Include a runnable example and repeatable test commands.
- [x] Document unsupported operations and distinguish synthetic validation from real parser parity.

## 2. Analysis and downstream export

- [x] Support time-only series, user schemas, explicit Pint conversion and source metadata for both history layouts. Add validated replacement and recovery for complete run stores.
- [x] Add named time reductions, range filtering, trailing sample means and optional Matplotlib plots. See the [runnable scripts](../../docs/examples/runnable.md).
- [x] Test non-uniform times, edge windows, incompatible units and absence of cross-material leakage.
- [ ] Add strict alignment across separate histories, stored derived fields and run comparisons.
- [ ] Export two synthetic QA runs with matching filenames and labels. Test ingestion into an isolated database and downstream recognition of series where qa_tool is available.

## 3. Reader performance

Multi-TB inputs make peak memory a constraint. A large source can yield a small history. Measure the size of both before deciding where to stream.

- [ ] Compare source-side selection and reduction with a full read. Record the size of the retained history and peak memory at each stage.
- [ ] For histories that still exceed memory, evaluate typed batches through coordinate validation, unit conversion, Parquet writing and analysis. Check duplicate keys across batches and preserve per-material window state across ordered chunks. Define how to handle out-of-order input before processing it.
- [ ] Evaluate discovery of available quantities and coordinates without loading all observations.
- [ ] Verify partial reads against full reads. Test stale indexes, truncation and malformed sections. Preserve numerical parity.

## 4. Interchange and CLI

- [ ] Add CSV, SSV, JSON, optional schema sidecars, round-trip tests and explicit loss policies.
- [ ] Add inspect, convert, export and validate commands. Consider TOML recipes for Slurm post-processing.

## 5. Higher dimensions

- [ ] Support dense Xarray/Zarr and sparse coordinate Parquet. Measure representative chunk layouts and subset reads.
- [ ] Test mesh IDs, energy bounds, implicit fill rules, sparse versus dense reductions and memory limits.

## Questions for the first real parser review

1. What does a sanitised nested return object look like, including keys, shapes and dtypes?
2. Are quantities and materials sampled at the same times? Can cycles repeat or restart?
3. Can the current parser expose offsets or yield numerical blocks? Are the mapped files still being written?
4. What identifies each material across runs? Which quantities have units or implicit scale factors?
5. Which datasets dominate bytes and which selections dominate analysis time?
