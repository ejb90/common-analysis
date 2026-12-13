# UCNS3D integration example

!!! warning "External integration required"
    These illustrative patterns require external parsers and have not been validated against real UCNS3D output. The package provides the [adapter interface](readers.md), but no UCNS3D parser or spatial dataset type. The example module names must be replaced with your own implementations.

A UCNS3D snapshot may consist of a `PAR_<step>.pvtu` manifest and `OUT_<step>_<partition>.vtu` pieces. Keep points, connectivity, cell types and arrays with their mesh in the external reader. Use a time series for solver diagnostics and a material history for validated material-level reductions. Mesh cells and probe locations are separate coordinate types.

## Read and export timestep history

The external reader’s `read_history` returns timestep records with `step`, `time` and `dt`. An adapter can pass these into `common_analysis.TimeSeries`, supplying the coordinate and quantity units and descriptions. The parser must be available on the Python import path. This example uses `unknown` units because the input alone does not establish them; replace those labels after checking the solver configuration.

```python
from pathlib import Path

import common_analysis as ca
import pyarrow as pa
import pyarrow.csv as csv
import pyarrow.dataset as ds
from ucns3d_reader import read_history


def parse_latest_segment(path):
    records = read_history(path)
    if not records:
        raise ValueError("No timestep records found")
    # Start a new segment when simulation time restarts or repeats.
    starts = [0] + [
        i
        for i in range(1, len(records))
        if records[i]["time"] <= records[i - 1]["time"]
    ]
    return records[starts[-1] :]


def adapt_history(records):
    table = pa.table(
        {
            "time": pa.array([r["time"] for r in records], type=pa.float64()),
            "step": pa.array([r["step"] for r in records], type=pa.int64()),
            "dt": pa.array([r["dt"] for r in records], type=pa.float64()),
        }
    )
    history = ca.TimeSeries(
        ds.dataset(table),
        time_units="unknown",
        quantities={
            "step": ca.Field("1", "Solver iteration number"),
            "dt": ca.Field("unknown", "Time step size"),
        },
    )
    return ca.Run(history, {"source": "UCNS3D history.txt", "segment": "last"})


reader = ca.LegacyReader(parser=parse_latest_segment, adapter=adapt_history)
run = ca.read(Path("/path/to/run/history.txt"), reader=reader)
run.write("processed-timesteps", format="parquet")

restored = ca.open("processed-timesteps")
timestep = restored["time_series"]["dt"]
print(restored["time_series"].time_units, timestep.units, timestep.description)
csv.write_csv(timestep.to_arrow(), "timestep-size.csv")
```

The framework Parquet store preserves the coordinate units, field labels and run metadata. The selected CSV is a flat export and does not carry those labels. `TimeSeries` requires finite, unique times. This example explicitly selects the last segment after a repeated or decreasing time; earlier segments are not included. Adapt this policy to preserve or separately export every segment when needed. Rows are not sorted or interpolated.

## Build a material history

Use this adapter only after reducing solver output to verified material observations. Supply your own `read_ucns3d_material_rows` function returning aligned records with `time`, `material` and `mass_per_depth`. The example assumes seconds and kg/m. Check the solver configuration and field definitions before applying these units.

```python
import common_analysis as ca
import pyarrow as pa
import pyarrow.dataset as ds
from my_adapter import read_ucns3d_material_rows


def adapt_ucns3d(rows):
    table = pa.table(
        {
            "time": pa.array([row["time"] for row in rows], type=pa.float64()),
            "material": pa.array([row["material"] for row in rows], type=pa.string()),
            "mass_per_depth": pa.array(
                [row["mass_per_depth"] for row in rows], type=pa.float64()
            ),
        }
    )
    history = ca.Dataset(
        ds.dataset(table),
        time_units="s",  # only if verified for this run
        quantities={"mass_per_depth": ca.Field("kg/m", "Material mass per unit depth")},
    )
    return ca.Run(history, {"source": "UCNS3D", "reduction": "2D area integral"})


reader = ca.LegacyReader(parser=read_ucns3d_material_rows, adapter=adapt_ucns3d)
run = ca.read("/path/to/ucns3d/run", reader=reader)
run.write("processed-ucns3d", format="parquet")
```

One possible reduction for a two-dimensional simulation is to integrate each species' cell-average partial density over cell area, yielding mass per unit out-of-plane depth. This is valid only if the fields really are partial densities, the geometry and units are known, and partition cells do not overlap. For example, names such as `rho vf1` and `rho vf2` alone do not establish their meaning or physical species. Check those assumptions against UCNS3D and the run configuration, preserve piece timestamps, and reject duplicate or inconsistent times rather than silently combining them.

## Reopen and export standardised data

Once the run is stored, reopen it without either external module. Export one selected material to CSV with PyArrow. Keep the Parquet run for its units and metadata.

```python
import common_analysis as ca
import pyarrow.csv as csv

run = ca.open("processed-ucns3d")
quantity = run["material_history"]["mass_per_depth"].sel(material="species_1")
print(quantity.units)
selected = quantity.to_arrow().sort_by("time")
csv.write_csv(selected, "species-1.csv")
```

See [files and formats](../examples/files.md) for storage and export options.
