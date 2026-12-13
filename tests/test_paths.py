"""Custom locations for the three files in a saved run."""

import json

import pyarrow as pa
import pyarrow.dataset as ds
import pytest

import common_analysis as ca
from common_analysis import storage, synthetic


def test_separate_files_round_trip_and_replace(tmp_path):
    root = tmp_path / "run"
    paths = {
        "manifest_path": "sidecars/schema.json",
        "metadata_path": tmp_path / "metadata" / "run.json",
        "data_path": tmp_path / "data" / "values.parquet",
    }
    run = synthetic.adapt(synthetic.parse(root))
    run.write(root, **paths)
    restored = ca.open(root, **paths)
    assert restored.metadata == run.metadata
    assert (
        restored.history["density"].to_arrow().equals(run.history["density"].to_arrow())
    )
    manifest = json.loads((root / "sidecars/schema.json").read_text())
    assert manifest["datasets"]["material_history"]["path"] == "../data/values.parquet"
    with pytest.raises(FileExistsError):
        run.write(root, **paths)
    ca.Run(run.history, {"replacement": True}).write(root, force=True, **paths)
    assert ca.open(root, **paths).metadata == {"replacement": True}


def test_partial_existing_and_colliding_paths_are_refused(tmp_path):
    run = synthetic.adapt(synthetic.parse(tmp_path))
    root = tmp_path / "run"
    root.mkdir()
    (root / "custom.json").write_text("keep")
    with pytest.raises(FileExistsError):
        run.write(root, manifest_path="custom.json", force=True)
    assert (root / "custom.json").read_text() == "keep"
    with pytest.raises(ValueError, match="distinct"):
        run.write(root, manifest_path="same", metadata_path="same")


def test_custom_manifest_must_match_data(tmp_path):
    root = tmp_path / "run"
    run = synthetic.adapt(synthetic.parse(root))
    run.write(root, manifest_path="description.json")
    path = root / "description.json"
    manifest = json.loads(path.read_text())
    manifest["datasets"]["material_history"]["coordinates"]["time"]["units"] = "ms"
    path.write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match="embedded"):
        ca.open(root, manifest_path="description.json")


def test_failed_custom_replacement_restores_existing_files(tmp_path, monkeypatch):
    root = tmp_path / "run"
    run = synthetic.adapt(synthetic.parse(root))
    paths = {"manifest_path": "schema.json", "data_path": "data/values.parquet"}
    run.write(root, **paths)
    link = storage.os.link
    calls = 0

    def fail_second_install(source, destination):
        nonlocal calls
        calls += 1
        if calls == 4:
            raise OSError("installation failed")
        link(source, destination)

    monkeypatch.setattr(storage.os, "link", fail_second_install)
    with pytest.raises(OSError, match="installation failed"):
        ca.Run(run.history, {"changed": True}).write(root, force=True, **paths)
    assert ca.open(root, **paths).metadata == run.metadata


def test_failed_staging_cleans_up(tmp_path, monkeypatch):
    run = synthetic.adapt(synthetic.parse(tmp_path))
    mkdtemp = storage.mkdtemp
    calls = 0

    def fail_second(*args, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise OSError("staging failed")
        return mkdtemp(*args, **kwargs)

    monkeypatch.setattr(storage, "mkdtemp", fail_second)
    with pytest.raises(OSError, match="staging failed"):
        run.write(tmp_path / "run", manifest_path="schema.json")
    assert list((tmp_path / "run").iterdir()) == []


def test_time_series_with_custom_path(tmp_path):
    series = ca.TimeSeries(
        ds.dataset(pa.table({"time": [1.0], "step": [2]})), "s", {"step": ca.Field("1")}
    )
    run = ca.Run(series, {"kind": "series"})
    run.write(tmp_path / "run", data_path="samples.parquet")
    restored = ca.open(tmp_path / "run", data_path="samples.parquet")
    assert restored["time_series"]["step"].to_arrow()["step"].to_pylist() == [2]


@pytest.mark.parametrize("name", ["manifest.json", "metadata.json", storage.FILE])
@pytest.mark.parametrize("kind", ["directory", "symlink"])
def test_only_regular_files(tmp_path, name, kind):
    root = tmp_path / "run"
    run = synthetic.adapt(synthetic.parse(root))
    run.write(root)
    target = root / name
    saved = target.rename(tmp_path / "original")
    if kind == "directory":
        target.mkdir()
        saved.rename(target / "fragment.parquet")
    else:
        target.symlink_to(saved)
    with pytest.raises(ca.StorageError, match="regular file"):
        ca.open(root)
    with pytest.raises(FileExistsError):
        run.write(root, force=True, data_path=storage.FILE)


@pytest.mark.parametrize("name", ["manifest.json", "metadata.json", storage.FILE])
def test_copied_file_cannot_be_substituted(tmp_path, name):
    root = tmp_path / "run"
    run = synthetic.adapt(synthetic.parse(root))
    run.write(root)
    other = tmp_path / name
    original = (root / name).read_bytes()
    other.write_bytes(original)
    key = {
        storage.FILE: "data_path",
        "metadata.json": "metadata_path",
        "manifest.json": "manifest_path",
    }[name]
    with pytest.raises(ca.StorageError, match="paths"):
        run.write(root, force=True, **{key: other})
    assert other.read_bytes() == original
    assert ca.open(root).metadata == run.metadata


def test_metadata_mismatch(tmp_path):
    root = tmp_path / "run"
    run = synthetic.adapt(synthetic.parse(root))
    run.write(root)
    other = root / "metadata.json"
    other.write_text('{"unrelated": true}')
    with pytest.raises(ca.StorageError, match="digest"):
        ca.open(root)
    with pytest.raises(ca.StorageError, match="digest"):
        run.write(root, force=True, metadata_path=other)
    assert json.loads(other.read_bytes()) == {"unrelated": True}


def test_changed_during_staging(tmp_path, monkeypatch):
    root = tmp_path / "run"
    run = synthetic.adapt(synthetic.parse(root))
    run.write(root)
    stage = storage._stage

    def change(*args, **kwargs):
        stage(*args, **kwargs)
        (root / "metadata.json").write_text("changed")

    monkeypatch.setattr(storage, "_stage", change)
    with pytest.raises(FileExistsError, match="changed"):
        run.write(root, force=True, metadata_path="metadata.json")
    assert (root / "metadata.json").read_text() == "changed"
    assert (root / "manifest.json").exists()


def test_legacy_custom_read_requires_fresh_destination(tmp_path):
    root = tmp_path / "run"
    run = synthetic.adapt(synthetic.parse(root))
    paths = {"data_path": "samples.parquet"}
    run.write(root, **paths)
    manifest = root / "manifest.json"
    spec = json.loads(manifest.read_bytes())
    for key in ("metadata_sha256", "manifest_path", "metadata_path"):
        del spec[key]
    del spec["datasets"]["material_history"]["summary"]
    spec["schema_version"] = "1.0"
    manifest.write_text(json.dumps(spec))
    storage.pq.write_table(
        run.history.source.to_table().replace_schema_metadata(
            {storage.KEY: manifest.read_bytes()}
        ),
        root / "samples.parquet",
    )
    restored = ca.open(root, **paths)
    assert restored.metadata == run.metadata
    with pytest.raises(ca.StorageError, match="legacy"):
        run.write(root, force=True, **paths)


def test_public_errors(tmp_path):
    (tmp_path / "manifest.json").write_text("{")
    with pytest.raises(ca.StorageError, match=r"manifest\.json") as error:
        ca.open(tmp_path)
    assert isinstance(error.value, ca.AnalysisError)
    assert isinstance(error.value.__cause__, json.JSONDecodeError)
    with pytest.raises(ca.UnitConversionError):
        ca.Variable("not_a_known_unit", pa.float64(), "x")
    with pytest.raises(ca.ValidationError):
        ca.Field("")
    with pytest.raises(ca.SchemaTypeError):
        ca.Variable("m", pa.string(), "length")


def test_force_without_link_support_preserves_original(tmp_path, monkeypatch):
    run = synthetic.adapt(synthetic.parse(tmp_path))
    root = tmp_path / "run"
    run.write(root)

    def unsupported(*args):
        raise OSError("unsupported")

    monkeypatch.setattr(storage.os, "link", unsupported)
    with pytest.raises(OSError, match="unsupported"):
        run.write(root, metadata_path="metadata.json", force=True)
    assert ca.open(root).metadata == run.metadata
