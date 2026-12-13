# To do

## Command-line interface

Design the CLI around runs already saved in the standard common-analysis format.
Decide separately whether and how a future CLI should load raw solver readers.

- [x] Inspect saved metadata, dataset type, quantities and units.
- [ ] Show dimensions and time range. Render bracketed unit labels literally.
- [ ] Validate a saved run and report structural errors and missing optional dependencies clearly.
- [ ] Convert a saved run to a selected output format, with explicit destination and overwrite options. Install format-specific dependencies through extras.
- [ ] Select quantities, materials and time ranges; calculate summaries or export selections.
- [ ] Plot selected data, with plotting dependencies installed through an extra.
- [ ] Consider configuration inspection and validation if CLI configuration becomes necessary.
- [ ] Align shared conventions across the Common Tools suite: help and version flags, path handling, errors, explicit output formats and optional machine-readable output.

## Multi-TB files

- [ ] Investigate streaming with bounded memory. Start with a reader that selects quantities, materials and time ranges at the source. Determine when the resulting history fits in memory and when validation, unit conversion, Parquet writes or analysis also need batches.
- [ ] Compare full and selective reads on representative files. Measure peak memory, throughput and temporary disk use as input size grows. Check results against a small trusted run, including duplicate keys across batches, restarts, nulls and irregular times.

## Solver validation

- [ ] Compare a sanitised solver output with independently verified values using the [opt-in integration test](docs/guides/development.md). Check parser conventions, custom scales, missing data and restart boundaries. Only synthetic references have been exercised.

## Analysis and interchange

- [x] Test dtype limits, overflow and precision in reductions and moving windows.
- [ ] Define strict coordinate alignment for comparisons and derived fields.
- [ ] Test common-qa ingestion against two synthetic runs with matching labels.
- [ ] Evaluate CSV, SSV and JSON exports with documented metadata loss.
- [ ] Assess dense and sparse spatial data separately, including mesh IDs, fill rules and subset reads.
