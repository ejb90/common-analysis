# Data structures beyond material histories

A run supports any combination of [time-only series and material histories](../concepts.md#choose-a-layout). Use the following examples to decide whether an input maps to either layout or needs a separate representation.

!!! warning "Supported layouts"
    Only time-only series and material histories are supported. General dense and sparse multidimensional datasets and spatial fields are not available.

## Dense low-dimensional grids

A parser may return `times = [0.0, 0.1]`, `materials = ["steel", "air"]` and a density array of shape `(2, 2)`. For a small fully observed grid, explicitly generate one row per pair, pairing each value with its own coordinates. Confirm the array's axis order and whether each entry is observed. This converts to the supported material history; it does not add a dense-array backend.

## Sparse high-dimensional records

A reaction tally might have coordinates `(time, cell, energy_bin, reaction)` and a value for only some combinations. Preserve observed coordinates, mesh identity, energy-bin edges and whether an absent entry means zero, missing or undefined. Do not expand to a Cartesian product or encode extra coordinates into material labels. General sparse coordinate tables and their fill semantics are not supported.

## Dense high-dimensional fields

A field such as `pressure(time, y, x)` has a different coordinate structure from a material history. Retain its labelled shape and units in the source system. A 1000 × 100000 × 100 float64 array alone occupies 80 GB (decimal); flattening it can add substantial coordinate overhead. There is no dense-array or chunked storage backend.

## Different sampling grids

A global time series and a material history, or two quantities sampled at different times, cannot safely share the current table without an explicit alignment policy. Store them as [separate histories within one run](runnable.md#multiple-histories-and-discovery). Joins and interpolation remain explicit work for the caller. See [reader development](../guides/readers.md) for validation and extension steps.
