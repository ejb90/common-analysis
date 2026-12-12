"""Read shuffled material observations, convert units and reopen the result."""

from pathlib import Path
from tempfile import TemporaryDirectory

import pyarrow as pa

import common_analysis as ca
from common_analysis import synthetic

reader = ca.LegacyReader(synthetic.parse, synthetic.adapt)
schema = ca.Schema(
    "ms",
    {
        "rho": ca.Variable(
            "g/cm^3", pa.float64(), "Density", "Material average", aliases=("density",)
        ),
        "pressure": ca.Variable("Pa", pa.int32(), "Pressure"),
        "temperature": ca.Variable("K", pa.float32(), "Temperature"),
    },
)
run = ca.read("unused", reader=reader, schema=schema, convert=True)
with TemporaryDirectory() as folder:
    path = Path(folder) / "processed"
    run.write(path)
    density = ca.open(path)["material_history"]["rho"].sel(material="steel")
    print(ca.moving_average(density, 2).to_pydict())
    print(f"Peak density {ca.reduce_time(density, 'max')['steel']:.3f} {density.units}")
