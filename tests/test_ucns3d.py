"""Exercise the example without requiring the private reader or solver output."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

import common_analysis as ca

SCRIPT = Path(__file__).parents[1] / "examples" / "ucns3d.py"


def invoke(folder, *args, check=True):
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        cwd=folder,
        capture_output=True,
        text=True,
        check=check,
    )


def test_demo(tmp_path):
    result = invoke(tmp_path, "--output", "run", "--html", "schema.html")
    run = ca.open(tmp_path / "run")
    assert run.datasets == ("timesteps_001", "timesteps_002", "snapshot_index")
    assert run["timesteps_001"].times == (0.0, 0.1)
    assert run["timesteps_002"].times == (0.0, 0.05, 0.1)
    assert run["snapshot_index"]["pieces"].to_arrow()["pieces"].to_pylist() == [2, 2]
    html = (tmp_path / "schema.html").read_text()
    for label in (*run.datasets, "float64", "int64", "dt", "unknown"):
        assert label in html and label in result.stdout
    assert html.count("<section>") == 3
    assert invoke(tmp_path, "--html", "schema.html", check=False).returncode != 0
    assert (tmp_path / "schema.html").read_text() == html


@pytest.fixture
def external(tmp_path, monkeypatch):
    monkeypatch.setenv("PYTHONPATH", str(tmp_path))
    (tmp_path / "ucns3d_reader.py").write_text("""
from types import SimpleNamespace
def read_run(path):
    assert path.name == "input"
    return SimpleNamespace(history=[],snapshots={
        4: SimpleNamespace(time=0.5,pieces=["a"]),
        8: SimpleNamespace(time=1.,pieces=["a","b"]),
    })
""")
    (tmp_path / "export_species_history.py").write_text("""
import common_analysis as ca
import pyarrow as pa
import pyarrow.dataset as ds
def adapt(snapshots, *, time_units, integral_units):
    assert [s.time for s in snapshots] == [1.]
    table=pa.table({"time":[1.], "material":["species_1"], "integral":[4.]})
    h=ca.Dataset(ds.dataset(table),time_units,{"integral":ca.Field(integral_units)})
    return ca.Run(h,{"assumptions":"<example>"})
""")
    return tmp_path


def test_optional_reduction(external):
    config = SCRIPT.with_suffix(".toml").read_text()
    config = (
        config.replace('time_units = "unknown"', 'time_units = "code_time"')
        .replace('name = "integral"', 'name = "mass_per_depth"')
        .replace('units = "unknown"', 'units = "kg/m"')
    )
    (external / "run.toml").write_text(config)
    (external / "case.toml").write_text('[materials.species_1]\ndisplay_name="bubble"')
    invoke(
        external,
        "input",
        "--overrides",
        "case.toml",
        "--output",
        "saved",
        "--html",
        "preview.html",
        "--assume-partial-density",
        "--steps",
        "8",
        "--schema",
        "run.toml",
    )
    run = ca.open(external / "saved")
    assert run["snapshot_index"].times == (0.5, 1.0)
    assert run["material_history"].times == (1.0,)
    h = run["material_history"]
    assert h.time_units == "code_time"
    assert h.materials == ("species_1",)
    assert run.materials["species_1"].label == "bubble"
    assert "species_1 (bubble)" in (external / "preview.html").read_text()
    assert h["mass_per_depth"].units == "kg/m"
    assert h.quantities["mass_per_depth"].source_name == "integral"
    assert "&lt;example&gt;" in (external / "preview.html").read_text()


@pytest.mark.parametrize(
    "args,message",
    [
        (["--steps", "4"], "require --assume-partial-density"),
        (["--assume-partial-density", "--steps", "4", "4"], "without repeats"),
        (["--assume-partial-density", "--steps", "99"], "Unknown snapshot steps"),
    ],
)
def test_invalid_steps(external, args, message):
    result = invoke(external, "input", *args, check=False)
    assert result.returncode == 2 and message in result.stderr


@pytest.mark.integration
def test_local_reader(tmp_path):
    if not (source := os.getenv("UCNS3D_RUN")):
        pytest.skip("Set UCNS3D_RUN and put ucns3d_reader on PYTHONPATH")
    from ucns3d_reader import read_run

    raw = read_run(source)
    invoke(tmp_path, str(Path(source).resolve()), "--output", "run")
    saved = ca.open(tmp_path / "run")
    assert [
        row
        for name in saved.datasets
        if name.startswith("timesteps_")
        for row in saved[name].source.to_table().to_pylist()
    ] == raw.history
    if raw.snapshots:
        assert saved["snapshot_index"].source.to_table().to_pylist() == [
            {"time": snap.time, "step": step, "pieces": len(snap.pieces)}
            for step, snap in raw.snapshots.items()
        ]


@pytest.mark.parametrize(
    "old,new,message",
    [
        ('name = "step"', 'name = "dt"', "Duplicate quantity"),
        ('name = "dt"', 'name = "time"', "Invalid name"),
        ('dtype = "int64"', 'dtype = "float64"', "step requires float64"),
        ("[step]", 'materials = ["x"]\n[step]', "Expected step"),
        ('units = "1"', 'unit = "1"', "Expected name"),
    ],
)
def test_bad_schema_does_not_write(tmp_path, old, new, message):
    template = SCRIPT.with_suffix(".toml").read_text()
    (tmp_path / "bad.toml").write_text(template.replace(old, new, 1))
    result = invoke(tmp_path, "--schema", "bad.toml", "--output", "run", check=False)
    assert result.returncode == 2 and message in result.stderr
    assert not (tmp_path / "run").exists()


def test_source_units_are_declarations(tmp_path):
    template = SCRIPT.with_suffix(".toml").read_text()
    schema = (
        template.replace('time_units = "unknown"', 'time_units = "ms"')
        .replace('name = "dt"', 'name = "timestep"')
        .replace('units = "unknown"', 'units = "solver_tick"', 1)
    )
    (tmp_path / "labels.toml").write_text(schema)
    invoke(tmp_path, "--schema", "labels.toml", "--output", "run")
    history = ca.open(tmp_path / "run")["timesteps_001"]
    assert history.time_units == "ms"
    assert history.times == (0.0, 0.1)
    assert history["timestep"].units == "solver_tick"
    assert history["timestep"].to_arrow()["timestep"].to_pylist() == [0.1, 0.1]
