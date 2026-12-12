"""Version 1 stores a single Parquet file with a copy of the manifest."""

import json
from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory, mkdtemp

import pyarrow as pa
import pyarrow.dataset as ds
import pyarrow.parquet as pq

from .model import DIMENSIONS, Dataset, Field, Run, TimeSeries

VERSION = "1.0"
FILE = "material_history.parquet"
KEY = b"hydro.manifest"


def _dtype(dtype: pa.DataType) -> str:
    return f"float{dtype.bit_width}" if pa.types.is_floating(dtype) else str(dtype)


def _manifest(history: Dataset | TimeSeries) -> dict:
    is_series = isinstance(history, TimeSeries)
    name = "time_series" if is_series else "material_history"
    filename = "time_series.parquet" if is_series else FILE
    coordinates = {"time": {"units": history.time_units, "dtype": "float64"}}
    if history.source_time_units is not None:
        coordinates["time"]["source_units"] = history.source_time_units
    if not is_series:
        coordinates["material"] = {"dtype": "string"}
    return {
        "schema_version": "1.1"
        if history.source_time_units is not None
        or any(f.display_name or f.source_name for f in history.quantities.values())
        else VERSION,
        "datasets": {
            name: {
                "path": filename,
                "format": "parquet",
                "dimensions": ["time"] if is_series else list(DIMENSIONS),
                "coordinates": coordinates,
                "quantities": {
                    name: {
                        **{k: v for k, v in asdict(field).items() if v is not None},
                        "dtype": _dtype(history[name].dtype),
                    }
                    for name, field in history.quantities.items()
                },
            }
        },
    }


def _replace(stage: Path, path: Path) -> None:
    # Only replace a complete run with no extra files, directories or links.
    if path.is_symlink() or not path.is_dir():
        raise FileExistsError(path)
    files = list(path.iterdir())
    names = {item.name for item in files}
    if names not in (
        {"metadata.json", "manifest.json", filename}
        for filename in (FILE, "time_series.parquet")
    ) or any(item.is_symlink() or not item.is_file() for item in files):
        raise FileExistsError(f"Refusing to replace unrecognised directory {path}")
    open_run(path)
    backup = Path(mkdtemp(dir=path.parent, prefix=f".{path.name}.backup-"))
    try:
        path.replace(backup)
    except BaseException:
        backup.rmdir()
        raise
    try:
        stage.rename(path)
    except BaseException:
        try:
            backup.rename(path)
        except OSError as exc:
            raise OSError(f"Restore failed. Original run retained at {backup}") from exc
        raise
    for name in names:
        (backup / name).unlink()
    backup.rmdir()


def write(run: Run, path: Path, *, force: bool = False) -> None:
    if path.is_symlink() or (path.exists() and not force):
        raise FileExistsError(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=path.parent) as tmp:
        stage = Path(tmp)
        manifest = json.dumps(_manifest(run.history), indent=2).encode()
        (stage / "manifest.json").write_bytes(manifest)
        (stage / "metadata.json").write_text(
            json.dumps(dict(run.metadata), indent=2), encoding="utf8"
        )
        table = run.history.source.to_table()
        table = table.replace_schema_metadata(
            {**(table.schema.metadata or {}), KEY: manifest}
        )
        pq.write_table(
            table,
            stage
            / ("time_series.parquet" if isinstance(run.history, TimeSeries) else FILE),
        )
        if path.exists() or path.is_symlink():
            if not force:
                raise FileExistsError(path)
            open_run(stage).history.source.to_table().validate(full=True)
            _replace(stage, path)
        else:
            stage.rename(path)


def open_run(path: str | Path) -> Run:
    root = Path(path)
    manifest = json.loads((root / "manifest.json").read_bytes())
    if not isinstance(manifest, dict) or manifest.get("schema_version") not in (
        VERSION,
        "1.1",
    ):
        raise ValueError(f"Unsupported schema version. Expected {VERSION} or 1.1")
    datasets = manifest.get("datasets", {})
    if not isinstance(datasets, dict) or set(datasets) not in (
        {"material_history"},
        {"time_series"},
    ):
        raise ValueError("Invalid datasets in manifest")
    name = next(iter(datasets))
    source = ds.dataset(
        root / ("time_series.parquet" if name == "time_series" else FILE),
        format="parquet",
    )
    embedded = (source.schema.metadata or {}).get(KEY)
    if not embedded or json.loads(embedded) != manifest:
        raise ValueError("Manifest disagrees with embedded Parquet schema")
    try:
        spec = manifest["datasets"][name]
        fields = {
            name: Field(
                info["units"],
                info["description"],
                info.get("display_name"),
                info.get("source_name"),
                info.get("source_units"),
            )
            for name, info in spec["quantities"].items()
        }
        time = spec["coordinates"]["time"]
        units = time["units"]
    except (KeyError, AttributeError, TypeError) as exc:
        raise ValueError("Invalid material history manifest") from exc
    history = (TimeSeries if name == "time_series" else Dataset)(
        source, units, fields, time.get("source_units")
    )
    if _manifest(history) != manifest:
        raise ValueError("Manifest does not match Parquet columns or supported layout")
    metadata = json.loads((root / "metadata.json").read_bytes())
    if not isinstance(metadata, dict):
        raise TypeError("Expected a simulation metadata object")
    return Run(history, metadata)
