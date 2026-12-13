# Cookbook

Run the [quickstart](../quickstart.md) to create `processed/`. Run the following snippets in order in one Python session.

## Inspect a run without opening Parquet

```python
import common_analysis as ca

manifest = ca.read_manifest("processed")
for name, entry in manifest["datasets"].items():
    print(name, entry["dimensions"], list(entry["quantities"]))
    if "summary" in entry:
        print(entry["summary"]["time_range"], entry["coordinates"]["time"]["units"])
```

The quickstart reports a range of `[0.0, 0.35]` seconds. Older manifests lack
summaries. For verified values, open the run and inspect the cached summaries.

## Find available histories, materials and times

```python
run = ca.open("processed")
print(run)
print(run.summary())
assert run.datasets == ("material_history",)
history = run["material_history"]
print(history)
assert history.materials == ("air", "steel")
assert history.n_observations == 5
assert history.n_times == 3
assert history.times == (0.0, 0.1, 0.35)
assert history["density"].sel(material="air").time_range == (0.0, 0.1)
```

Printing uses cached information. The last two assertions scan coordinates.
For a second sampling grid, see [multiple histories](runnable.md#multiple-histories-and-discovery).

## Find the quantities and their units

```python
history = run["material_history"]
for name, field in history.quantities.items():
    print(name, field.units, history[name].dtype)
```

The example records density, temperature and pressure. Selection bounds use the stored units.

## Find peak pressure for each material

```python
pressure = history["pressure"]
peaks = ca.reduce_time(pressure, "max")
assert peaks == {"air": 100000, "steel": 100030}
```

Each peak is in pascals. Reductions skip nulls and non-finite values. A material with rows but no finite readings has a result of `None`.

## Find the first observed reading above a threshold

```python
import pyarrow.compute as pc

steel = pressure.sel(material="steel").to_arrow()
above = steel.filter(
    pc.and_(pc.is_finite(steel["pressure"]), pc.greater(steel["pressure"], 100010))
)
first = pc.min(above["time"]).as_py()
assert first == 0.1
```

The first observed exceedance is at 0.1 seconds. The exact crossing between samples is unknown. An empty selection returns `None`.

## Distinguish a missing reading from a missing observation

```python
air = history["temperature"].sel(material="air")
assert air.sel(time=0.1).to_arrow()["temperature"].null_count == 1
assert air.sel(time=0.35).to_arrow().num_rows == 0
```

At 0.1 seconds the row exists with a null temperature. At 0.35 seconds there is no air row. Keep that distinction when comparing runs.

## Export a time interval

```python
from pathlib import Path

import pyarrow.csv as csv

density = history["density"].sel(material="steel", time=slice(0.1, 0.35))
with Path("steel-density.csv").open("xb") as output:
    csv.write_csv(density.to_arrow().sort_by("time"), output)
```

The CSV contains both endpoints. Exclusive creation protects an existing export. Record the units separately or keep the [original run](files.md#parquet).
