"""Adapt a synthetic CSV with time in seconds and step counts."""

from pathlib import Path
from tempfile import TemporaryDirectory

import pyarrow as pa
import pyarrow.csv as csv
import pyarrow.dataset as ds

import common_analysis as ca


def adapt(table: pa.Table) -> ca.Run:
    series = ca.TimeSeries(ds.dataset(table), "s", {"step": ca.Field("1", "Cycle")})
    return ca.Run(series, {"source": "synthetic CSV"})


with TemporaryDirectory() as folder:
    path = Path(folder) / "steps.csv"
    path.write_text("time,step\n0.2,2\n0.1,1\n")
    run = ca.read(path, reader=ca.LegacyReader(csv.read_csv, adapt))
    step = run["time_series"]["step"].sel(time=slice(0.1, 0.2))
    print(ca.between(step, 2, 2).to_pydict())
