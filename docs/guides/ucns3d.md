# UCNS3D adapter contract

The [runnable example](../examples/ucns3d.md) pairs `ucns3d_reader.read_run`
with the `adapt` function in `examples/ucns3d.py` using `ca.LegacyReader`.
The simulation reader and optional reduction remain external to the package.

## Inputs and outputs

| Reader output | Saved history | Rules |
| --- | --- | --- |
| `raw.history` | `timesteps_001`, `timesteps_002`, … | Preserve input order. A repeated or decreasing time starts a new segment. Each row supplies `time`, `step` and `dt`. |
| `raw.snapshots` | `snapshot_index` | Map each step to the PVTU `TimeValue` and number of referenced pieces. Missing, non-finite or duplicate snapshot times fail validation. |
| Selected snapshots, opt-in | `material_history` | The companion adapter reduces each step to two observations using the VTU piece times. |

Empty input collections produce no dataset. The example needs at least one
history or snapshot. The reader can also return probe tables, reduced data,
error rows and timings. The example leaves those out because it has no mapping
for their columns. Coordinates, connectivity and cell arrays stay with the
mesh. A material ID does not identify an individual cell or a probe.

## Declare units and meanings

The [TOML schema](../examples/ucns3d.md#declare-the-reader-schema) is the
authority for names, labels and descriptions. It has no dependency on solver
input files. Structural checks cover the field layout, dtypes and valid
coordinates. They cannot determine a physical unit or the identity of a gas.
Use `unknown` for an unspecified unit. The optional Pint conversion layer
requires interpretable, compatible units.

## Optional area integral

The companion `export_species_history.adapt(snapshots, time_units=..., integral_units=...)`
returns a material history with an `integral` quantity, `species_1` and
`species_2` IDs, and an `assumptions` metadata string. The adapter keeps the IDs supplied by the reduction.
Use [problem overrides](../examples/ucns3d.md#label-materials-for-one-problem) for display names.

Use this reduction only for non-overlapping triangular or quadrilateral
cells in the XY plane when `rho vf1` and `rho vf2` are cell-average partial
densities. Each result is the sum of cell area times the corresponding
field, without a second volume-fraction factor. If your fields represent
intrinsic densities, use a different reduction. The companion checks
geometry and consistent piece timestamps. A check that the fields sum to
total density can support the interpretation, but cannot establish units.

PVTU manifest and VTU piece times may have different printed precision.
The adapter keeps these grids separate and performs no nearest-time join.

## Test against a local run

```sh
PYTHONPATH=/path/to/ucns3d-reader UCNS3D_RUN=/path/to/run \
    uv run pytest -q -m integration tests/test_ucns3d.py
```

This compares the reopened rows with the external reader's original log and
snapshot index. It checks transport and segmentation. Independent scientific
validation requires a separate reference for the case.
