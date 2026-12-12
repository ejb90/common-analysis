import subprocess
import sys
from pathlib import Path

import pyarrow as pa
import pyarrow.dataset as ds
import pytest

import common_analysis as ca
from common_analysis import synthetic


@pytest.fixture
def history(tmp_path):
    return synthetic.adapt(synthetic.parse(tmp_path))["material_history"]


def test_materials(history):
    q = history["pressure"]
    assert ca.moving_average(q, 2).to_pydict() == {
        "material": ["air", "air", "steel", "steel", "steel"],
        "time": [0.0, 0.1, 0.0, 0.1, 0.35],
        "pressure": [None, 50000.0, None, 100010.0, 100025.0],
    }
    assert ca.between(q, 0, 0)["material"].to_pylist() == ["air"]
    assert ca.reduce_time(q, "min") == {"air": 0, "steel": 100000}
    t = history["temperature"]
    assert ca.reduce_time(t, "mean") == {"air": 305.0, "steel": 301.0}
    assert ca.reduce_time(t.sel(time=0.35), "max") == {"steel": None}
    assert ca.moving_average(t, 2)["temperature"].to_pylist() == [
        None,
        None,
        None,
        301.0,
        None,
    ]
    assert ca.moving_average(t.sel(time=99), 2).num_rows == 0
    assert ca.reduce_time(t.sel(time=99), "max") == {}
    with pytest.raises(ValueError):
        ca.between(q, 1, 0)
    with pytest.raises(ValueError):
        ca.moving_average(q, 0)
    with pytest.raises(ValueError):
        ca.reduce_time(q, "sum")


def test_time_series():
    series = ca.TimeSeries(
        ds.dataset(pa.table({"time": [0.3, 0.0], "x": [2, 4]})),
        "ms",
        {"x": ca.Field("m")},
    )
    assert ca.reduce_time(series["x"], "max") == {None: 4}
    assert ca.moving_average(series["x"], 2).to_pydict() == {
        "time": [0.0, 0.3],
        "x": [None, 3.0],
    }
    assert ca.moving_average(series["x"], 3)["x"].null_count == 2


def test_plot(history, tmp_path, monkeypatch):
    monkeypatch.setenv("MPLCONFIGDIR", str(tmp_path))
    mpl = pytest.importorskip("matplotlib")
    mpl.use("Agg")
    ax = ca.plot(history["density"].sel(material="steel"))
    assert ax.get_xlabel() == "Time (s)"
    assert ax.get_ylabel() == "density (kg/m^3)"
    assert ax.get_legend_handles_labels()[1] == ["steel"]
    assert list(ax.collections[0].get_offsets()[:, 0]) == [0.0, 0.1, 0.35]
    ax.figure.savefig(tmp_path / "test.png")


@pytest.mark.parametrize(
    "script,output",
    [
        ("history", "Peak density 7.800 g/cm^3"),
        ("series", "{'time': [0.2], 'step': [2]}"),
    ],
)
def test_examples(tmp_path, script, output):
    path = Path(__file__).resolve().parents[1] / "examples" / f"{script}.py"
    result = subprocess.run(
        [sys.executable, str(path)],
        cwd=tmp_path,
        check=True,
        capture_output=True,
        text=True,
    )
    assert output in result.stdout
