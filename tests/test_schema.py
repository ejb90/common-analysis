import math
from pathlib import Path

import pyarrow as pa
import pyarrow.dataset as ds
import pytest

import common_analysis as ca
from common_analysis import synthetic


def series(name="temp", units="degC", time="ms"):
    table = pa.table({"time": [1.0, 2.0, 3.0], name: [0.0, None, math.nan]})
    return ca.Run(
        ca.TimeSeries(ds.dataset(table), time, {name: ca.Field(units)}), {"id": 1}
    )


@pytest.fixture
def schema():
    return ca.Schema(
        "s",
        {
            "temperature": ca.Variable(
                "K", pa.float64(), "Temperature", "Sensor", ("temp", "T")
            )
        },
    )


@pytest.mark.parametrize(
    "name,units,expected", [("temp", "degC", 273.15), ("T", "K", 0.0)]
)
def test_reader(schema, tmp_path, name, units, expected):
    reader = ca.LegacyReader(lambda _: name, lambda key: series(key, units))
    with pytest.raises(ValueError, match="convert=True"):
        ca.read("unused", reader=reader, schema=schema)
    run = ca.read("unused", reader=reader, schema=schema, convert=True)
    run.write(tmp_path / "run")
    saved = ca.open(tmp_path / "run")
    assert saved.metadata == {"id": 1}
    h = saved["time_series"]
    assert (h.time_units, h.source_time_units) == ("s", "ms")
    assert h.quantities["temperature"] == ca.Field(
        "K", "Sensor", "Temperature", name, units
    )
    result = h["temperature"].to_arrow().to_pydict()
    assert result["time"] == pytest.approx([0.001, 0.002, 0.003])
    assert result["temperature"][:2] == [expected, None]
    assert math.isnan(result["temperature"][2])
    with pytest.raises(ValueError, match="only once"):
        schema.apply(saved)


@pytest.mark.parametrize("units", ["unknown", "invalid_thing", "kg", "1"])
def test_units(schema, units):
    with pytest.raises(ValueError, match="units"):
        schema.apply(series(units=units), convert=True)
    with pytest.raises(ValueError, match="units"):
        ca.Schema(units, schema.variables)


def test_schema_contract(schema):
    with pytest.raises(ValueError, match="one source"):
        schema.apply(series("other"), convert=True)
    with pytest.raises(ValueError, match="conflicting"):
        ca.Schema("s", {"temp": schema.variables["temperature"]})
    with pytest.raises(TypeError, match="requires"):
        ca.Schema("ms", {"temp": ca.Variable("K", pa.int32(), "T")}).apply(
            series(units="K")
        )
    with pytest.raises(ValueError, match="Unmapped"):
        ca.Schema(
            "s", {"density": ca.Variable("kg/m^3", pa.float64(), "Density")}
        ).apply(synthetic.adapt(synthetic.parse(Path("unused"))))
    with pytest.raises(ValueError, match="requires a schema"):
        ca.read(
            "unused",
            reader=ca.LegacyReader(synthetic.parse, synthetic.adapt),
            convert=True,
        )
    with pytest.raises(ValueError, match="units"):
        ca.Field("")
    dimensionless = ca.Schema("ms", {"temp": ca.Variable("1", pa.float64(), "Ratio")})
    assert (
        dimensionless.apply(series(units="dimensionless")).history["temp"].units == "1"
    )


def test_material_conversion_keeps_keys_and_missing_values(tmp_path):
    raw = synthetic.parse(tmp_path)
    run = synthetic.adapt(raw)
    schema = ca.Schema(
        "ms",
        {
            "rho": ca.Variable("g/cm^3", pa.float64(), "Density", aliases=("density",)),
            "pressure": ca.Variable("kPa", pa.float64(), "Pressure"),
            "temperature": ca.Variable("degC", pa.float64(), "Temperature"),
        },
    )
    path = tmp_path / "converted"
    schema.apply(run, convert=True).write(path)
    h = ca.open(path)["material_history"]
    assert h["rho"].display_name == "Density"
    assert h["rho"].sel(material="steel", time=100).to_arrow()[
        "rho"
    ].to_pylist() == pytest.approx([7.799])
    assert h["pressure"].to_arrow()["pressure"].to_pylist() == pytest.approx(
        [0, 100, 100.03, 100.02, 100]
    )
    temperatures = h["temperature"].to_arrow()["temperature"].to_pylist()
    assert temperatures[0] is None
    assert math.isnan(temperatures[2])
    assert temperatures[1] == pytest.approx(26.85)
    assert run.history.time_units == "s"
    assert run.history["pressure"].dtype == pa.int32()


def test_reject_ambiguous_source(schema):
    table = pa.table({"time": [0.0], "T": [1.0], "temp": [2.0]})
    history = ca.TimeSeries(
        ds.dataset(table), "s", {"T": ca.Field("K"), "temp": ca.Field("K")}
    )
    with pytest.raises(ValueError, match="one source"):
        schema.apply(ca.Run(history, {}))
