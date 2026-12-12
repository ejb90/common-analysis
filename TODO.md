# To do

## Multi-TB files

- [ ] Investigate streaming with bounded memory. Start with a reader that selects quantities, materials and time ranges at the source. Determine when the resulting history fits in memory and when validation, unit conversion, Parquet writes or analysis also need batches.
- [ ] Compare full and selective reads on representative files. Measure peak memory, throughput and temporary disk use as input size grows. Check results against a small trusted run, including duplicate keys across batches, restarts, nulls and irregular times. See the [reader roadmap](hydro-analysis/docs/roadmap.md#3-reader-performance).

## Solver validation

- [ ] Compare a sanitised solver output with independently verified values using the [opt-in integration test](docs/guides/development.md). Check parser conventions, custom scales, missing data and restart boundaries. Only synthetic references have been exercised.
