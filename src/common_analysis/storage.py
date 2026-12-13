"""Version 1 stores a single Parquet file with a copy of the manifest."""

import hashlib
import json
import os
import shutil
import stat
from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory, mkdtemp

import pyarrow as pa
import pyarrow.dataset as ds
import pyarrow.parquet as pq

from .errors import StorageError
from .model import DIMENSIONS, Dataset, Field, Run, TimeSeries

type Paths = tuple[Path, Path, Path]
VERSION = "1.2"
FILE = "material_history.parquet"
KEY = b"hydro.manifest"


def _dtype(dtype: pa.DataType) -> str:
    return f"float{dtype.bit_width}" if pa.types.is_floating(dtype) else str(dtype)


def _reference(root: Path, target: Path) -> str:
    return Path(os.path.relpath(target.absolute(), root.absolute())).as_posix()


def _manifest(
    history: Dataset | TimeSeries,
    root: Path,
    paths: Paths,
    metadata: bytes,
    *,
    legacy: bool = False,
) -> dict:
    is_series = isinstance(history, TimeSeries)
    name = "time_series" if is_series else "material_history"
    filename = _reference(root, paths[2])
    coordinates = {"time": {"units": history.time_units, "dtype": "float64"}}
    if history.source_time_units is not None:
        coordinates["time"]["source_units"] = history.source_time_units
    if not is_series:
        coordinates["material"] = {"dtype": "string"}
    legacy_version = (
        "1.1"
        if history.source_time_units is not None
        or any(f.display_name or f.source_name for f in history.quantities.values())
        else "1.0"
    )
    binding = (
        {}
        if legacy
        else {
            "manifest_path": _reference(root, paths[0]),
            "metadata_path": _reference(root, paths[1]),
            "metadata_sha256": hashlib.sha256(metadata).hexdigest(),
        }
    )
    return {
        "schema_version": legacy_version if legacy else VERSION,
        **binding,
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


def _file_path(root: Path, value: str | Path | None, default: str) -> Path:
    selected = Path(value) if value is not None else Path(default)
    return selected if selected.is_absolute() else root / selected


def _paths(
    root: Path,
    *,
    manifest_path: str | Path | None,
    metadata_path: str | Path | None,
    data_path: str | Path | None,
    data_default: str,
) -> tuple[Path, Path, Path]:
    paths = (
        _file_path(root, manifest_path, "manifest.json"),
        _file_path(root, metadata_path, "metadata.json"),
        _file_path(root, data_path, data_default),
    )
    if len({p.resolve() for p in paths}) != 3:
        raise StorageError("Manifest, metadata and data paths must be distinct")
    return paths


def _stage(
    run: Run, root: Path, targets: Paths, staged: Paths, *, replacing: bool
) -> None:
    metadata = json.dumps(dict(run.metadata), indent=2).encode()
    manifest = _manifest(run.history, root, targets, metadata)
    encoded = json.dumps(manifest, indent=2).encode()
    staged[0].write_bytes(encoded)
    staged[1].write_bytes(metadata)
    table = run.history.source.to_table()
    pq.write_table(
        table.replace_schema_metadata({**(table.schema.metadata or {}), KEY: encoded}),
        staged[2],
    )
    del table
    result = _load(root, targets, staged, _read_manifest(staged[0]))
    if replacing:
        result.history.source.to_table().validate(full=True)


def _identity(path: Path) -> tuple[int, int, int, int]:
    info = path.lstat()
    return info.st_dev, info.st_ino, info.st_size, info.st_ctime_ns


def _write_files(
    run: Run,
    root: Path,
    *,
    force: bool,
    manifest_path: str | Path | None,
    metadata_path: str | Path | None,
    data_path: str | Path | None,
) -> None:
    default = "time_series.parquet" if isinstance(run.history, TimeSeries) else FILE
    targets = _paths(
        root,
        manifest_path=manifest_path,
        metadata_path=metadata_path,
        data_path=data_path,
        data_default=default,
    )
    if root.is_symlink():
        raise FileExistsError(root)
    if any(p.is_symlink() or (p.exists() and not p.is_file()) for p in targets):
        raise FileExistsError("Run file paths must not be symlinks or directories")
    present = [p.exists() for p in targets]
    originals = []
    if any(present):
        if not force or not all(present):
            raise FileExistsError(
                "Refusing to overwrite existing or incomplete run files"
            )
        originals = [_identity(p) for p in targets]
        manifest = _read_manifest(targets[0])
        if manifest["schema_version"] != VERSION:
            raise StorageError(
                "Cannot replace unbound legacy files. Write to fresh paths first."
            )
        _load(root, targets, targets, manifest)
    for target in targets:
        target.parent.mkdir(parents=True, exist_ok=True)
    staging: list[Path] = []
    backups: list[Path] = []
    installed: list[tuple[Path, Path]] = []
    moved: list[int] = []
    keep_backups = False
    try:
        for target in targets:
            staging.append(Path(mkdtemp(prefix=".common-analysis-", dir=target.parent)))
        staged = (staging[0] / "new", staging[1] / "new", staging[2] / "new")
        backups = [folder / "old" for folder in staging]
        _stage(run, root, targets, staged, replacing=all(present))
        for i, target in enumerate(targets):
            if present[i]:
                if _identity(target) != originals[i]:
                    raise FileExistsError(f"Destination changed during write: {target}")
                # Verify hard-link support before removing the old name.
                os.link(target, backups[i])
                target.unlink()
                moved.append(i)
            os.link(staged[i], target)
            installed.append((target, staged[i]))
    except BaseException:
        try:
            for target, source in reversed(installed):
                if not target.samefile(source):
                    raise FileExistsError(
                        f"Destination changed during rollback: {target}"
                    )
                target.unlink()
            for i in reversed(moved):
                os.link(backups[i], targets[i])
        except OSError as rollback_error:
            keep_backups = True
            raise OSError(
                f"Restore failed; backups retained in {staging}"
            ) from rollback_error
        raise
    finally:
        if not keep_backups:
            for folder in staging:
                shutil.rmtree(folder)


def write(
    run: Run,
    path: Path,
    *,
    force: bool = False,
    manifest_path: str | Path | None = None,
    metadata_path: str | Path | None = None,
    data_path: str | Path | None = None,
) -> None:
    if any(p is not None for p in (manifest_path, metadata_path, data_path)):
        return _write_files(
            run,
            path,
            force=force,
            manifest_path=manifest_path,
            metadata_path=metadata_path,
            data_path=data_path,
        )
    if path.is_symlink() or (path.exists() and not force):
        raise FileExistsError(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=path.parent) as tmp:
        stage = Path(tmp)
        filename = (
            "time_series.parquet" if isinstance(run.history, TimeSeries) else FILE
        )
        files = (stage / "manifest.json", stage / "metadata.json", stage / filename)
        _stage(run, stage, files, files, replacing=path.exists())
        if path.exists() or path.is_symlink():
            if not force:
                raise FileExistsError(path)
            _replace(stage, path)
        else:
            stage.rename(path)


def _regular(path: Path) -> None:
    if not stat.S_ISREG(path.lstat().st_mode):
        raise StorageError(
            f"Expected a regular file, not a directory or symlink: {path}"
        )


def _json(data: bytes, path: Path) -> dict:
    try:
        value = json.loads(data)
    except ValueError as exc:
        raise StorageError(f"Invalid JSON in {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise StorageError(f"Expected a JSON object in {path}")
    return value


def _read_manifest(manifest_file: Path) -> dict:
    _regular(manifest_file)
    manifest = _json(manifest_file.read_bytes(), manifest_file)
    if manifest.get("schema_version") not in (
        VERSION,
        "1.0",
        "1.1",
    ):
        raise StorageError(
            f"Unsupported schema version. Expected 1.0, 1.1 or {VERSION}"
        )
    datasets = manifest.get("datasets", {})
    if not isinstance(datasets, dict) or set(datasets) not in (
        {"material_history"},
        {"time_series"},
    ):
        raise StorageError("Invalid datasets in manifest")
    return manifest


def open_run(
    path: str | Path,
    *,
    manifest_path: str | Path | None = None,
    metadata_path: str | Path | None = None,
    data_path: str | Path | None = None,
) -> Run:
    """Open a saved run; individual file paths may be absolute or relative to path."""
    root = Path(path)
    if root.is_symlink():
        raise StorageError(f"Run directory is a symlink: {root}")
    manifest_file = _file_path(root, manifest_path, "manifest.json")
    manifest = _read_manifest(manifest_file)
    name = next(iter(manifest["datasets"]))
    paths = _paths(
        root,
        manifest_path=manifest_path,
        metadata_path=metadata_path,
        data_path=data_path,
        data_default="time_series.parquet" if name == "time_series" else FILE,
    )
    return _load(root, paths, paths, manifest)


def _load(root: Path, targets: Paths, files: Paths, manifest: dict) -> Run:
    # Staged files live beside their final destinations. Validate recorded
    # references against the intended paths without following manifest input.
    _, metadata_file, data_file = files
    _regular(metadata_file)
    _regular(data_file)
    metadata = metadata_file.read_bytes()
    datasets = manifest["datasets"]
    name = next(iter(datasets))
    try:
        source = ds.dataset([str(data_file)], format="parquet")
        embedded = (source.schema.metadata or {}).get(KEY)
        if not embedded or _json(embedded, data_file) != manifest:
            raise StorageError("Manifest disagrees with embedded Parquet schema")
        if (
            manifest["schema_version"] == VERSION
            and manifest.get("metadata_sha256") != hashlib.sha256(metadata).hexdigest()
        ):
            raise StorageError(f"Metadata digest mismatch for {metadata_file}")
        spec = manifest["datasets"][name]
        if not isinstance(spec["path"], str) or not spec["path"]:
            raise StorageError("Invalid data path in manifest")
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
        history = (TimeSeries if name == "time_series" else Dataset)(
            source, units, fields, time.get("source_units")
        )
        expected = _manifest(
            history,
            root,
            targets,
            metadata,
            legacy=manifest["schema_version"] != VERSION,
        )
        if expected != manifest:
            raise StorageError(
                "Manifest does not match Parquet columns, file paths or supported layout"
            )
        return Run(history, _json(metadata, metadata_file))
    except StorageError:
        raise
    except (KeyError, AttributeError, TypeError, ValueError, pa.ArrowException) as exc:
        raise StorageError(f"Invalid {name} run at {root}: {exc}") from exc
