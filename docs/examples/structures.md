# Data structures beyond material histories

The current API supports irregular, low-dimensional observed `(time, material)` rows, with aligned numeric columns. The following examples describe input shapes and extension decisions; they are not supported `analysis` dataset types today.

## Dense low-dimensional grids

A parser may return `times = [0.0, 0.1]`, `materials = ["steel", "air"]` and a density array of shape `(2, 2)`. For a small fully observed grid, explicitly generate one row per pair, pairing each value with its own coordinates. Confirm the array's axis order and whether each entry is observed. This converts to the supported material history; it does not add a dense-array backend.

## Sparse high-dimensional records

A reaction tally might have coordinates `(time, cell, energy_bin, reaction)` and a value for only some combinations. Preserve observed coordinates, mesh identity, energy-bin edges and whether an absent entry means zero, missing or undefined. Do not expand to a Cartesian product or encode extra coordinates into material labels. General sparse coordinate tables and their fill semantics require a future dataset type.

## Dense high-dimensional fields

A field such as `pressure(time, y, x)` has a different coordinate structure from a material history. Retain its labelled shape and units in the source system until a dense backend is available. A 1000 × 100000 × 100 float64 array alone occupies 80 GB; flattening it can add substantial coordinate overhead. Xarray/Zarr and chunking are design options, not implemented APIs. Select chunk layouts only after measuring access patterns and storage constraints.

## Different sampling grids

A global time series and a material history, or two quantities sampled at different times, cannot safely share the current table without an explicit alignment policy. Keep them separate; interpolation, joins, and multiple dataset types within a run are future work. See [reader development](../guides/readers.md) for validation and extension steps.
