# To do

Both checks need representative simulation data. See the [roadmap](hydro-analysis/docs/roadmap.md) for longer-term work.

- [ ] Compare a sanitised solver output with independently verified values using the [opt-in integration test](docs/guides/development.md). Check parser conventions, custom scales, missing data and restart boundaries. Only synthetic references have been exercised.
- [ ] Measure throughput and memory on representative workloads before choosing larger-scale processing or streaming changes.
