import json
import math
import subprocess
import sys
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

import common_analysis
from common_analysis import synthetic


@pytest.fixture
def raw():
    return synthetic.parse(Path("unused"))


def test_round_trip(tmp_path, raw):
    source = tmp_path / "missing"
    output = tmp_path / "processed"
    raw["metadata"].update(scale=0.125, note=None)
    reader = common_analysis.LegacyReader(
        parser=lambda path: raw if path == source else None, adapter=synthetic.adapt
    )
    run = common_analysis.read(source, reader=reader)
    run.write(output)
    restored = common_analysis.open(output)
    assert restored.metadata == raw["metadata"]
    assert restored.metadata["complete"] is True
    for candidate in (run, restored):
        history = candidate["material_history"]
        assert history.time_units == "s"
        density = history["density"]
        assert density.units == "kg/m^3"
        assert density.description == "Material average density"
        assert density.dtype == pa.float64()
        assert density.dimensions == ("time", "material")
        steel = density.sel(material="steel")
        assert steel.to_arrow().sort_by("time").to_pydict() == {
            "time": [0.0, 0.1, 0.35],
            "material": ["steel"] * 3,
            "density": [7800.0, 7799.0, 7797.125],
        }
        assert steel.sel(time=slice(0.1, 0.35)).to_arrow()["density"].to_pylist() == [
            7797.125,
            7799.0,
        ]
        assert density.sel(material="air", time=0.35).to_arrow().num_rows == 0
        assert (
            density.sel(material="air", time=0.1).to_arrow()["density"][0].as_py()
            == 1.19
        )
        assert history["temperature"].dtype == pa.float32()
        assert (
            history["temperature"]
            .sel(material="air", time=0.1)
            .to_arrow()["temperature"]
            .null_count
            == 1
        )
        assert math.isnan(
            history["temperature"].sel(time=0.35).to_arrow()["temperature"][0].as_py()
        )
        assert history["pressure"].dtype == pa.int32()
        assert (
            history["pressure"]
            .sel(material="air", time=0.1)
            .to_arrow()["pressure"][0]
            .as_py()
            == 0
        )
        with pytest.raises(KeyError):
            history["unknown"]
        with pytest.raises(KeyError):
            candidate["unknown"]


def test_fresh_interpreter(tmp_path):
    output = tmp_path / "store"
    subprocess.run(
        [
            sys.executable,
            str(Path(__file__).resolve().parents[1] / "main.py"),
            str(output),
        ],
        check=True,
        cwd=tmp_path,
    )
    subprocess.run(
        [
            sys.executable,
            "-c",
            """
import common_analysis, sys
run = common_analysis.open('store')
assert 'common_analysis.synthetic' not in sys.modules
assert run['material_history']['density'].sel(material='steel', time=0.1).to_arrow()['density'].to_pylist() == [7799.]
""",
        ],
        check=True,
        cwd=tmp_path,
    )


@pytest.mark.parametrize(
    "key,values,message",
    [
        ("time", [0.0, 0.0, 0.35, 0.1, 0.0], "restart"),
        ("time", [-0.0, 0.0, 0.35, 0.1, 0.0], "restart"),
        ("time", [0.0, None, 1.0, 2.0, 3.0], "finite"),
        ("time", [0.0, math.nan, 1.0, 2.0, 3.0], "finite"),
        ("time", list(range(5)), "float64"),
        ("material", ["air"] * 4, "Length"),
        ("material", ["air", None, "steel", "steel", "air"], "Material"),
        ("material", ["air", " ", "steel", "steel", "air"], "Material"),
    ],
)
def test_coordinates(raw, key, values, message):
    raw[key] = pa.array(values)
    with pytest.raises(ValueError, match=message):
        synthetic.adapt(raw)


def test_measurements(raw):
    density = raw["measurements"]["density"]
    density["units"] = " "
    with pytest.raises(ValueError, match="units"):
        synthetic.adapt(raw)
    density["units"] = "kg/m^3"
    density["values"] = pa.array([1.0])
    with pytest.raises(ValueError, match="Length"):
        synthetic.adapt(raw)
    density["values"] = pa.array(["one"] * 5)
    with pytest.raises(ValueError, match="numeric"):
        synthetic.adapt(raw)


@pytest.mark.parametrize(
    "change,error",
    [("version", "version"), ("units", "embedded"), ("dtype", "columns")],
)
def test_schema(tmp_path, raw, change, error):
    output = tmp_path / "store"
    synthetic.adapt(raw).write(output)
    path = output / "manifest.json"
    manifest = json.loads(path.read_bytes())
    parquet = output / "material_history.parquet"
    table = pq.read_table(parquet)
    assert json.loads(table.schema.metadata[b"hydro.manifest"]) == manifest
    if change == "version":
        manifest["schema_version"] = "2.0"
    elif change == "units":
        manifest["datasets"]["material_history"]["coordinates"]["time"]["units"] = "ms"
    else:
        index = table.schema.get_field_index("pressure")
        pq.write_table(
            table.set_column(index, "pressure", table["pressure"].cast(pa.float64())),
            parquet,
        )
    path.write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match=error):
        common_analysis.open(output)


def test_safe_write(tmp_path, raw, monkeypatch):
    run = synthetic.adapt(raw)
    output = tmp_path / "store"
    run.write(output)
    with pytest.raises(FileExistsError):
        run.write(output)
    assert common_analysis.open(output).metadata == run.metadata

    def fail(*args):
        raise OSError("disk full")

    monkeypatch.setattr(pq, "write_table", fail)
    with pytest.raises(OSError, match="disk full"):
        run.write(tmp_path / "other")
    assert list(tmp_path.iterdir()) == [output]
