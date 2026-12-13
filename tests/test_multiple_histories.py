"""Named histories, discovery and storage compatibility."""

import json
import subprocess
import sys
from pathlib import Path

import pyarrow as pa
import pyarrow.dataset as ds
import pyarrow.parquet as pq
import pytest
from click.testing import CliRunner

import common_analysis as ca
from common_analysis import storage, synthetic
from common_analysis.cli_commands import cli


def series(value=2.0):
    return ca.TimeSeries(
        ds.dataset(pa.table({"time": [250.0, 0.0], "energy": [value, 1.0]})),
        "ms",
        {"energy": ca.Field("J", "Total [J]")},
    )


@pytest.fixture
def run(tmp_path):
    material = synthetic.adapt(synthetic.parse(tmp_path))
    return ca.Run(
        datasets={"material_history": material.history, "global_history": series()},
        metadata=material.metadata,
    )


def test_independent_grids_and_discovery(run, tmp_path):
    path = tmp_path / "run"
    run.write(path)
    assert {p.name for p in path.iterdir()} == {
        "manifest.json",
        "metadata.json",
        "material_history.parquet",
        "global_history.parquet",
    }
    manifest = ca.read_manifest(path)
    assert manifest["schema_version"] == "1.3"
    saved = ca.open(path)
    assert saved.summary() == run.summary()
    assert saved.datasets == ("material_history", "global_history")
    with pytest.raises(ca.ValidationError, match="Multiple"):
        _ = saved.history
    with pytest.raises(TypeError):
        saved.histories["other"] = series()
    h = saved["material_history"]
    assert h.n_times == 3 and h.n_observations == 5 and h.n_materials == 2
    assert h.materials == ("air", "steel")
    assert h.quantity_names == ("density", "temperature", "pressure")
    assert h.times == (0.0, 0.1, 0.35)
    assert h.time_range == (0.0, 0.35)
    assert manifest["datasets"]["material_history"]["summary"] == h.summary()
    q = h["temperature"].sel(material="air")
    assert q.time_range == (0.0, 0.1)
    assert q.times == (0.0, 0.1)
    assert q.sel(time=1).time_range is None
    g = saved["global_history"]
    assert g.times == (0.0, 250.0) and g.time_units == "ms"
    assert g["energy"].sel(time=250.0).times == (250.0,)
    assert g["energy"].to_arrow()["energy"].to_pylist() == [2.0, 1.0]
    assert "materials" not in g.summary()
    assert ca.reduce_time(g["energy"], "max") == {None: 2.0}
    result = CliRunner().invoke(cli, ["inspect", str(path)])
    assert result.exit_code == 0
    for text in (
        "material_history",
        "global_history",
        "Total [J]",
        "energy",
        "density",
    ):
        assert text in result.output


def test_inspection_without_parquet(run, tmp_path):
    path = tmp_path / "run"
    run.write(path)
    saved = ca.open(path)
    for p in path.glob("*.parquet"):
        p.rename(tmp_path / p.name)
    (path / "metadata.json").rename(tmp_path / "meta")
    assert (
        ca.read_manifest(path)["datasets"]["global_history"]["summary"]["n_times"] == 2
    )
    assert saved.summary() == run.summary()
    assert "global_history" in repr(saved)
    assert "steel" in repr(saved["material_history"])
    assert "Total [J]" in repr(saved["global_history"]["energy"])
    assert "pyarrow" not in repr(saved)
    with pytest.raises(FileNotFoundError):
        ca.open(path)


@pytest.mark.parametrize("n", [0, 40])
def test_empty_or_many_materials(n, tmp_path):
    table = pa.table(
        {
            "time": pa.array([0.0] * n, type=pa.float64()),
            "material": pa.array([f"m{i:02}" for i in range(n)], type=pa.string()),
            "x": pa.array([1] * n, type=pa.int32()),
        }
    )
    h = ca.Dataset(ds.dataset(table), "s", {"x": ca.Field("m")})
    ca.Run({"custom": h}).write(tmp_path / "out")
    saved = ca.open(tmp_path / "out").history
    assert saved.materials == h.materials
    assert len(h.materials) == n
    assert saved.time_range == ((0.0, 0.0) if n else None)
    assert len(saved.summary()["materials"]) == min(n, 32)
    assert saved.summary()["materials_truncated"] == (n > 32)
    assert "m39" not in repr(saved)


@pytest.mark.parametrize("name", ["../escape", "a/b", "a.b", "", "material_history"])
def test_names(name):
    with pytest.raises(ca.ValidationError):
        ca.Run({name: series()})


def test_invalid_mapping():
    with pytest.raises(ca.ValidationError):
        ca.Run({})
    with pytest.raises(ca.ValidationError):
        ca.Run({"left": series(), "LEFT": series()})
    with pytest.raises(ca.SchemaTypeError):
        ca.Run({"left": 1})
    with pytest.raises(ca.ValidationError):
        ca.Run(series(), datasets={"a": series()})


def test_same_shape_files_are_not_interchangeable(tmp_path):
    path = tmp_path / "out"
    ca.Run({"a": series(), "b": series(30.0)}).write(path)
    (path / "a.parquet").write_bytes((path / "b.parquet").read_bytes())
    with pytest.raises(ca.StorageError, match="identity"):
        ca.open(path)


def test_verify_summary_even_when_manifest_copies_agree(tmp_path):
    path = tmp_path / "out"
    ca.Run(series()).write(path)
    manifest = ca.read_manifest(path)
    manifest["datasets"]["time_series"]["summary"]["time_range"] = [0.0, 99.0]
    encoded = json.dumps(manifest).encode()
    (path / "manifest.json").write_bytes(encoded)
    data = path / "time_series.parquet"
    table = pq.read_table(data)
    pq.write_table(
        table.replace_schema_metadata({**table.schema.metadata, storage.KEY: encoded}),
        data,
    )
    with pytest.raises(ca.StorageError, match="summaries"):
        ca.open(path)


def test_force_changing_dataset_set(run, tmp_path):
    path = tmp_path / "out"
    ca.Run(series()).write(path)
    run.write(path, force=True)
    assert not (path / "time_series.parquet").exists()
    assert ca.open(path).datasets == run.datasets
    extra = path / "extra.parquet"
    extra.write_bytes(b"keep")
    with pytest.raises(FileExistsError):
        run.write(path, force=True)
    assert extra.read_bytes() == b"keep"
    extra.unlink()
    ca.Run(series()).write(path, force=True)
    assert ca.open(path).datasets == ("time_series",)


def test_custom_paths_rollback(run, tmp_path, monkeypatch):
    path = tmp_path / "out"
    paths = {"material_history": "nested/m.pq", "global_history": tmp_path / "g.pq"}
    for invalid in (
        "single",
        {"global_history": "one"},
        dict.fromkeys(run.datasets, "same"),
    ):
        with pytest.raises(ca.StorageError):
            run.write(path, data_path=invalid)
    run.write(path, data_path=paths)
    replacement = ca.Run(dict(reversed(run.histories.items())), {"new": True})
    link = storage.os.link

    def fail_last(source, target):
        if target == path / "nested/m.pq" and source.name == "new":
            raise OSError("final installation failed")
        link(source, target)

    with monkeypatch.context() as m:
        m.setattr(storage.os, "link", fail_last)
        with pytest.raises(OSError, match="final installation"):
            replacement.write(path, data_path=paths, force=True)
    assert ca.open(path, data_path=paths).summary() == run.summary()
    replacement.write(path, data_path=paths, force=True)
    assert ca.open(path, data_path=paths).metadata == {"new": True}


def test_targeted_schema(run):
    schema = ca.Schema("s", {"energy": ca.Variable("J", pa.float64(), "Energy")})
    with pytest.raises(ca.ValidationError, match="dataset="):
        schema.apply(run, convert=True)
    converted = schema.apply(run, dataset="global_history", convert=True)
    assert converted["global_history"].times == (0.0, 0.25)
    assert converted["material_history"] is run["material_history"]
    assert run["global_history"].times == (0.0, 250.0)


@pytest.mark.parametrize("version", ["1.0", "1.1", "1.2"])
def test_old_runs(version, tmp_path):
    path = tmp_path / "out"
    run = ca.Run(series())
    if version == "1.1":
        run = ca.Schema(
            "ms", {"energy": ca.Variable("J", pa.float64(), "Energy")}
        ).apply(run)
    run.write(path)
    manifest = ca.read_manifest(path)
    manifest["schema_version"] = version
    del manifest["datasets"]["time_series"]["summary"]
    if version != "1.2":
        for key in ("manifest_path", "metadata_path", "metadata_sha256"):
            del manifest[key]
    encoded = json.dumps(manifest).encode()
    (path / "manifest.json").write_bytes(encoded)
    pq.write_table(
        run.history.source.to_table().replace_schema_metadata({storage.KEY: encoded}),
        path / "time_series.parquet",
    )
    assert ca.open(path).summary() == run.summary()


def test_runnable_example(tmp_path):
    script = Path(__file__).parents[1] / "examples/multiple_histories.py"
    output = subprocess.check_output(
        [sys.executable, str(script)], cwd=tmp_path, text=True
    )
    assert output.splitlines() == [
        "material_history 5 [0.0, 0.35] s",
        "global_history 2 [0.0, 250.0] ms",
        "('material_history', 'global_history')",
        "('air', 'steel')",
        "(0.0, 0.1)",
        "{None: 42.0}",
    ]
