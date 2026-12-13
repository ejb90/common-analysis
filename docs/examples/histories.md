# Material histories

## Select a series

```python
import common_analysis
from common_analysis import synthetic

run = common_analysis.read(
    "unused", reader=common_analysis.LegacyReader(synthetic.parse, synthetic.adapt)
)
history = run["material_history"]
steel = history["density"].sel(material="steel")
window = steel.sel(time=slice(0.1, 0.35))
print(window.to_arrow().sort_by("time").to_pydict())
# {'time': [0.1, 0.35], 'material': ['steel', 'steel'],
#  'density': [7799.0, 7797.125]}
```

Scalar time selects exactly that value; slices have inclusive bounds and cannot have a step. An unknown material or unobserved key returns zero rows, while an unknown dataset or quantity raises `KeyError`. Chained selections intersect rather than replace earlier filters.

!!! warning "Selection scope"
    Selection filters existing observations. It does not interpolate, align separate histories or create missing rows.

## Build from aligned columns

```python
import pyarrow as pa
import pyarrow.dataset as ds
import common_analysis

table = pa.table(
    {
        "time": pa.array([0.0, 0.1, 0.0], type=pa.float64()),
        "material": ["steel", "steel", "air"],
        "density": [7800.0, 7799.0, 1.2],
        "temperature": pa.array([300.0, None, 305.0], type=pa.float32()),
    }
)
history = common_analysis.Dataset(
    ds.dataset(table),
    "s",
    {
        "density": common_analysis.Field("kg/m^3", "Material average density"),
        "temperature": common_analysis.Field("K", "Temperature"),
    },
)
run = common_analysis.Run(history, {"uid": "example", "complete": True})
print(run["material_history"]["temperature"].to_arrow())
```

This sparse set of observed **time/material pairs** is supported without generating a Cartesian product. It is not general sparse multidimensional support; see [other structures](structures.md).
