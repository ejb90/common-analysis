import pyarrow as pa
import pyarrow.dataset as ds
import pytest

import common_analysis as ca


def test_time_series_round_trip(tmp_path):
    table = pa.table({"time": [0.2, 0.1], "step": [2, 1], "dt": [0.02, 0.01]})
    series = ca.TimeSeries(
        ds.dataset(table),
        "s",
        {"step": ca.Field("1", "Iteration"), "dt": ca.Field("s", "Step size")},
    )
    run = ca.read(
        "unused",
        reader=ca.LegacyReader(
            lambda _: table, lambda _: ca.Run(series, {"source": "test"})
        ),
    )
    run.write(tmp_path / "result")
    restored = ca.open(tmp_path / "result")
    assert restored["time_series"].time_units == "s"
    dt = restored["time_series"]["dt"]
    assert (dt.units, dt.description, dt.dimensions) == ("s", "Step size", ("time",))
    assert dt.sel(time=slice(0.1, 0.1)).to_arrow().to_pydict() == {
        "time": [0.1],
        "dt": [0.01],
    }
    assert restored["time_series"].source.to_table().equals(table)


def test_reject_duplicate_times():
    table = pa.table({"time": [0.0, -0.0], "dt": [1.0, 2.0]})
    with pytest.raises(ValueError, match="Duplicate time"):
        ca.TimeSeries(ds.dataset(table), "s", {"dt": ca.Field("s")})
