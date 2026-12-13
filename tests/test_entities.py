from pathlib import Path
from runpy import run_path

import pyarrow as pa
import pyarrow.dataset as ds
import pytest

import common_analysis as ca

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
ale = run_path(str(EXAMPLES / "ale.py"))


@pytest.fixture
def run(tmp_path):
    return ale["example"](tmp_path)


def test_sparse_connectivity(run):
    h = run.history
    assert run.connections == (("10", "1"), ("10", "2"), ("20", "1"))
    assert run.materials_in("Inlet") == ("1", "2")
    assert run.regions_for("GAS") == run.regions_for("Air") == ("10", "20")
    assert run.materials["1"].source_name == "GAS"
    assert run.regions["20"].label == "Outlet"
    assert h.regions == ("10", "20")
    assert h.connections(time=0) == run.connections
    assert h.connections(time=1) == (("10", "1"), ("20", "1"))
    assert h.connections(time=5) == ()
    assert h.connections(time=slice(0, 1)) == h.connections() == run.connections
    assert h["mass"].sel(region="Outlet", material="Air").to_arrow()[
        "mass"
    ].to_pylist() == [0.0, 1.0]
    assert h["mass"].sel(region="10", material="2", time=1).to_arrow().num_rows == 0
    assert h["mass"].sel(region="20", material="2").to_arrow().num_rows == 0
    assert ca.reduce_time(h["mass"], "mean") == {
        ("10", "1"): 2.5,
        ("10", "2"): 5.0,
        ("20", "1"): 0.5,
    }
    assert ca.moving_average(h["mass"], 2)["mass"].to_pylist() == [
        None,
        2.5,
        None,
        None,
        0.5,
    ]
    with pytest.raises(ca.ValidationError, match="Unknown coordinate"):
        h["mass"].sel(probe="P")


def test_declarations_independent_of_rows(run):
    cat = ca.Catalogue(materials=[ca.Entity("3", "Other")], connections=[("10", "3")])
    second = ca.Run(run.history, catalogue=cat)
    assert second.materials_in("10") == ("3",)
    assert ("10", "3") not in second.history.connections()
    assert second.materials["1"].label == "1"
    assert run.materials["1"].label == "Air"
    with pytest.raises(ca.ValidationError, match="Unknown region"):
        ca.Run(run.history, catalogue=ca.Catalogue(connections=[("99", "1")]))


@pytest.mark.parametrize("custom", [False, True])
def test_storage(run, tmp_path, custom):
    paths = {"entities_path": "other/catalogue.json"} if custom else {}
    out = tmp_path / "out"
    run.write(out, **paths)
    run.write(out, force=True, **paths)
    manifest = ca.read_manifest(out)
    assert manifest["schema_version"] == "1.4"
    assert manifest["datasets"]["mass_history"]["coordinates"]["region"] == {
        "dtype": "string"
    }
    restored = ca.open(out, **paths)
    assert restored.catalogue == run.catalogue
    assert restored.history["mass"].sel(material="Air").times == (0.0, 1.0)
    file = out / manifest["entities_path"]
    file.write_text("{}")
    with pytest.raises(ca.StorageError, match="digest"):
        ca.open(out, **paths)
    with pytest.raises(ca.StorageError, match="digest"):
        run.write(out, force=True, **paths)
    assert file.read_text() == "{}"


def test_properties(run, tmp_path):
    path = tmp_path / "edit.toml"
    path.write_text('[materials."1".properties]\ndensity_kg_m3=1.25')
    with pytest.raises(ca.ValidationError, match="allow_property"):
        run.with_overrides(path)
    changed = run.with_overrides(path, allow_property_overrides=True)
    changed.write(tmp_path / "out")
    entity = ca.open(tmp_path / "out").materials["1"]
    assert entity.properties["density_kg_m3"] == 1.25
    assert (
        entity.source_properties
        == run.materials["1"].properties
        == {"density_kg_m3": 1.2}
    )
    with pytest.raises(TypeError):
        entity.properties["density_kg_m3"] = 1


@pytest.mark.parametrize(
    "text",
    [
        '[materials."7"]',
        "[unknown]",
        '[regions."20"]\nid="30"',
        '[materials."1"]\ndisplay_name=" "',
    ],
)
def test_bad_overrides(run, tmp_path, text):
    path = tmp_path / "edit.toml"
    path.write_text(text)
    with pytest.raises(ca.ValidationError):
        run.with_overrides(path)


def test_alias_resolution(run, tmp_path):
    path = tmp_path / "edit.toml"
    path.write_text('[materials."2"]\ndisplay_name="Air"')
    q = run.with_overrides(path).history["mass"]
    with pytest.raises(ca.ValidationError, match="Ambiguous"):
        q.sel(material="Air")
    assert q.sel(material="2").times == (0.0,)


def test_composition(run, tmp_path):
    reader = ca.LegacyReader(ale["read_problem"], lambda x: x)
    combined = ca.read(tmp_path, readers=[reader, ale["read_mass"]])
    assert combined.materials["1"].label == "GAS"
    with pytest.raises(ca.ValidationError, match="Duplicate dataset"):
        ca.read(tmp_path, readers=[ale["read_mass"]] * 2)
    with pytest.raises(ca.ValidationError, match="Conflicting material"):
        ca.read(
            tmp_path,
            readers=[
                reader,
                lambda _: ca.Catalogue(materials=[ca.Entity("1", "Other")]),
            ],
        )
    with pytest.raises(ca.ValidationError, match="Conflicting metadata"):
        ca.read(
            tmp_path,
            readers=[
                lambda _: ca.Run({"a": run.history}, {"n": True}),
                lambda _: ca.Run({"b": run.history}, {"n": 1}),
            ],
        )
    with pytest.raises(ca.ValidationError, match="either"):
        ca.read(tmp_path, reader=reader, readers=[reader])
    with pytest.raises(ca.ValidationError, match="single"):
        ca.read(tmp_path, reader=reader)


def test_convert(run):
    schema = ca.Schema("ms", {"mass": ca.Variable("g", pa.float64(), "Mass")})
    result = schema.apply(run, convert=True)
    assert result.catalogue == run.catalogue
    assert result.history.dimensions == run.history.dimensions
    assert result.history["mass"].sel(region="Outlet", time=1000).to_arrow()[
        "mass"
    ].to_pylist() == [1000.0]


def test_probe(tmp_path):
    t = pa.table({"time": [0.0, 0.0], "probe": ["p", "q"], "v": [1.0, None]})
    fields = {"v": ca.Field("V")}
    dims = ("time", "probe")
    h = ca.Dataset(ds.dataset(t), "s", fields, dimensions=dims)
    run = ca.Run(
        h, catalogue=ca.Catalogue(entities={"probe": [ca.Entity("p", "Left")]})
    )
    run.write(tmp_path / "out")
    assert ca.open(tmp_path / "out")["probe_history"]["v"].sel(probe="Left").times == (
        0.0,
    )
    with pytest.raises(ca.ValidationError, match="Connections require"):
        h.connections()
    with pytest.raises(ca.ValidationError, match="Duplicate"):
        ca.Dataset(ds.dataset(pa.concat_tables([t, t])), "s", fields, dimensions=dims)
    for bad in [("probe", "time"), ("time", "probe", "probe"), ("time", "v")]:
        with pytest.raises(ca.ValidationError):
            ca.Dataset(ds.dataset(t), "s", fields, dimensions=bad)


@pytest.mark.parametrize(
    "change",
    [
        ("float64", "float32"),
        ("units =", "bad ="),
        ("quantities.mass", "quantities.volume"),
        ("dimensions", "materials"),
    ],
)
def test_declarations(run, tmp_path, change):
    schema = tmp_path / "history.toml"
    schema.write_text((EXAMPLES / "ale.toml").read_text().replace(*change))
    with pytest.raises(ca.AnalysisError):
        ca.read_history(run.history.source, schema)


def test_time_declaration(tmp_path):
    schema = tmp_path / "time.toml"
    schema.write_text(
        'dimensions=["time"]\ntime_units="code"\n[quantities.n]\ndtype="int64"\nunits="1"'
    )
    assert isinstance(
        ca.read_history(ds.dataset(pa.table({"time": [0.0], "n": [1]})), schema),
        ca.TimeSeries,
    )


def test_duplicate_ids():
    with pytest.raises(ca.ValidationError, match="Duplicate material"):
        ca.Catalogue(materials=[ca.Entity("a")] * 2)
    with pytest.raises(ca.ValidationError, match="Duplicate region/material"):
        ca.Catalogue(connections=[("x", "a")] * 2)
