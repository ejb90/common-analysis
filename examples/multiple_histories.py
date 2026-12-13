"""Store two independent sampling grids in one simulation run."""

from pathlib import Path
from tempfile import TemporaryDirectory

import pyarrow as pa
import pyarrow.dataset as ds

import common_analysis as ca
from common_analysis import synthetic

# The material history has five rows at three times in seconds.
sample = ca.read("unused", reader=ca.LegacyReader(synthetic.parse, synthetic.adapt))

# The solver also reports a global energy at two different times in milliseconds.
energy = ca.TimeSeries(
    ds.dataset(pa.table({"time": [0.0, 250.0], "energy": [42.0, 40.5]})),
    "ms",
    {"energy": ca.Field("J", "Total energy")},
)
run = ca.Run(
    datasets={"material_history": sample.history, "global_history": energy},
    metadata=sample.metadata,
)

with TemporaryDirectory() as folder:
    path = Path(folder) / "run"
    run.write(path)

    # This reads just manifest.json. No Parquet files are opened.
    for name, spec in ca.read_manifest(path)["datasets"].items():
        summary = spec["summary"]
        print(
            name,
            summary["n_observations"],
            summary["time_range"],
            spec["coordinates"]["time"]["units"],
        )

    # Opening the run validates every dataset against its stored summary.
    saved = ca.open(path)
    print(saved.datasets)
    materials = saved["material_history"]
    print(materials.materials)
    print(materials["density"].sel(material="air").time_range)
    print(ca.reduce_time(saved["global_history"]["energy"], "max"))
