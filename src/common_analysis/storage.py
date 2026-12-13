"""Store one identified Parquet file per history and validate against a shared manifest."""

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

from .entities import Catalogue
from .errors import StorageError, ValidationError
from .model import (
    DIMENSIONS,
    DataPath,
    Dataset,
    Field,
    History,
    Run,
    TimeSeries,
    _validate_names,
)
from .schema import _dtype

type Paths = tuple[Path, ...]
VERSION = "1.4"
MODERN = ("1.3", VERSION)
BOUND = ("1.2", *MODERN)
DATASET_KEY = b"hydro.dataset"
FILE = "material_history.parquet"
KEY = b"hydro.manifest"


def _reference(root: Path, target: Path) -> str:
    return Path(os.path.relpath(target.absolute(), root.absolute())).as_posix()


def _dataset_spec(history: History, filename: str, version: str) -> dict:
    coordinates = {"time": {"units": history.time_units, "dtype": "float64"}}
    if history.source_time_units is not None:
        coordinates["time"]["source_units"] = history.source_time_units
    for dimension in history.dimensions[1:]:
        coordinates[dimension] = {"dtype": "string"}
    return {
        "path": filename,
        "format": "parquet",
        "dimensions": list(history.dimensions),
        "coordinates": coordinates,
        "quantities": {
            name: {
                **{k: v for k, v in asdict(field).items() if v is not None},
                "dtype": _dtype(history[name].dtype),
            }
            for name, field in history.quantities.items()
        },
        **({"summary": history.summary()} if version in MODERN else {}),
    }


def _catalogue_bytes(run: Run) -> bytes:
    return json.dumps(run.catalogue.as_dict(), indent=2).encode()


def _manifest(
    run: Run, root: Path, paths: Paths, metadata: bytes, version: str
) -> dict:
    result = {
        "schema_version": version,
        "datasets": {
            name: _dataset_spec(run[name], _reference(root, path), version)
            for name, path in zip(
                run.datasets, paths[2 : 2 + len(run.datasets)], strict=True
            )
        },
    }
    if version == VERSION:
        result.update(
            entities_path=_reference(root, paths[-1]),
            entities_sha256=hashlib.sha256(_catalogue_bytes(run)).hexdigest(),
        )
    if version in BOUND:
        result.update(
            manifest_path=_reference(root, paths[0]),
            metadata_path=_reference(root, paths[1]),
            metadata_sha256=hashlib.sha256(metadata).hexdigest(),
        )
    else:
        history = run.history
        rich = history.source_time_units is not None or any(
            f.display_name or f.source_name for f in history.quantities.values()
        )
        result["schema_version"] = "1.1" if rich else "1.0"
    return result


def _replace(stage: Path, path: Path) -> None:
    # Only replace a complete run with no extra files, directories or links.
    if path.is_symlink() or not path.is_dir():
        raise FileExistsError(path)
    files = list(path.iterdir())
    names = {item.name for item in files}
    if not {"manifest.json", "metadata.json"} <= names or any(
        item.is_symlink() or not item.is_file() for item in files
    ):
        raise FileExistsError(f"Refusing to replace unrecognised directory {path}")
    existing = open_run(path)
    expected = {
        "metadata.json",
        "manifest.json",
        *(f"{name}.parquet" for name in existing.datasets),
    }
    if existing._store_catalogue:
        expected.add("entities.json")
    if names != expected:
        raise FileExistsError(f"Refusing to replace unrecognised directory {path}")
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
    entities_path: str | Path | None = None,
    data_path: DataPath | None,
    names: tuple[str, ...],
    has_catalogue: bool,
) -> Paths:
    locations: dict[str, str | Path] = {}
    if isinstance(data_path, (str, Path)):
        if len(names) != 1:
            raise StorageError("Multiple datasets require a mapping of data paths")
        locations[names[0]] = data_path
    elif data_path is not None:
        if set(data_path) != set(names):
            raise StorageError("Provide one data path for each dataset")
        locations.update(data_path)
    paths: Paths = (
        _file_path(root, manifest_path, "manifest.json"),
        _file_path(root, metadata_path, "metadata.json"),
        *(_file_path(root, locations.get(name), f"{name}.parquet") for name in names),
    )
    if has_catalogue:
        paths += (_file_path(root, entities_path, "entities.json"),)
    elif entities_path is not None:
        raise StorageError("This run has no entities sidecar")
    if len({p.resolve() for p in paths}) != len(paths):
        raise StorageError("Manifest, metadata and data paths must be distinct")
    return paths


def _stage(
    run: Run, root: Path, targets: Paths, staged: Paths, *, replacing: bool
) -> None:
    metadata = json.dumps(dict(run.metadata), indent=2).encode()
    if run._store_catalogue:
        staged[-1].write_bytes(_catalogue_bytes(run))
    manifest = _manifest(
        run, root, targets, metadata, VERSION if run._store_catalogue else "1.3"
    )
    encoded = json.dumps(manifest, indent=2).encode()
    staged[0].write_bytes(encoded)
    staged[1].write_bytes(metadata)
    for name, path in zip(run.datasets, staged[2 : 2 + len(run.datasets)], strict=True):
        table = run[name].source.to_table()
        tags = {
            **(table.schema.metadata or {}),
            KEY: encoded,
            DATASET_KEY: name.encode(),
        }
        pq.write_table(table.replace_schema_metadata(tags), path)
        del table
    result = _load(root, targets, staged, _read_manifest(staged[0]))
    if replacing:
        for history in result.histories.values():
            history.source.to_table().validate(full=True)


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
    entities_path: str | Path | None = None,
    data_path: DataPath | None,
) -> None:
    targets = _paths(
        root,
        manifest_path=manifest_path,
        metadata_path=metadata_path,
        entities_path=entities_path,
        data_path=data_path,
        has_catalogue=run._store_catalogue,
        names=run.datasets,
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
        if manifest["schema_version"] not in BOUND:
            raise StorageError(
                "Cannot replace unbound legacy files. Write to fresh paths first."
            )
        if set(manifest["datasets"]) != set(run.datasets):
            raise StorageError("Custom replacement must keep the same dataset names")
        if (manifest["schema_version"] == VERSION) != run._store_catalogue:
            raise StorageError("Custom replacement must keep the same sidecars")
        old_targets = _paths(
            root,
            manifest_path=manifest_path,
            metadata_path=metadata_path,
            entities_path=entities_path,
            data_path=data_path,
            has_catalogue=manifest["schema_version"] == VERSION,
            names=tuple(manifest["datasets"]),
        )
        _load(root, old_targets, old_targets, manifest)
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
        staged = tuple(folder / "new" for folder in staging)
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
    entities_path: str | Path | None = None,
    data_path: DataPath | None = None,
) -> None:
    if any(
        p is not None for p in (manifest_path, metadata_path, data_path, entities_path)
    ):
        return _write_files(
            run,
            path,
            force=force,
            manifest_path=manifest_path,
            metadata_path=metadata_path,
            entities_path=entities_path,
            data_path=data_path,
        )
    if path.is_symlink() or (path.exists() and not force):
        raise FileExistsError(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=path.parent) as tmp:
        stage = Path(tmp)
        files = _paths(
            stage,
            manifest_path=None,
            metadata_path=None,
            data_path=None,
            has_catalogue=run._store_catalogue,
            names=run.datasets,
        )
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
    if manifest.get("schema_version") not in (*BOUND, "1.1", "1.0"):
        raise StorageError(
            f"Unsupported schema version. Expected 1.0 through {VERSION}"
        )
    datasets = manifest.get("datasets")
    if not isinstance(datasets, dict) or not all(
        isinstance(spec, dict) for spec in datasets.values()
    ):
        raise StorageError("Invalid datasets in manifest")
    try:
        _validate_names(tuple(datasets))
    except ValidationError as exc:
        raise StorageError(f"Invalid datasets in manifest: {exc}") from exc
    if manifest["schema_version"] not in MODERN and set(datasets) not in (
        {"material_history"},
        {"time_series"},
    ):
        raise StorageError("Invalid datasets in legacy manifest")
    return manifest


def read_manifest(path: str | Path, *, manifest_path: str | Path | None = None) -> dict:
    """Read only the manifest. Use open() to verify its contents against the data."""
    root = Path(path)
    if root.is_symlink():
        raise StorageError(f"Run directory is a symlink: {root}")
    return _read_manifest(_file_path(root, manifest_path, "manifest.json"))


def open_run(
    path: str | Path,
    *,
    manifest_path: str | Path | None = None,
    metadata_path: str | Path | None = None,
    entities_path: str | Path | None = None,
    data_path: DataPath | None = None,
) -> Run:
    """Open a saved run; individual file paths may be absolute or relative to path."""
    root = Path(path)
    manifest = read_manifest(root, manifest_path=manifest_path)
    paths = _paths(
        root,
        manifest_path=manifest_path,
        metadata_path=metadata_path,
        entities_path=entities_path,
        data_path=data_path,
        has_catalogue=manifest["schema_version"] == VERSION,
        names=tuple(manifest["datasets"]),
    )
    return _load(root, paths, paths, manifest)


def _read_history(name: str, data_file: Path, manifest: dict) -> History:
    _regular(data_file)
    try:
        source = ds.dataset([str(data_file)], format="parquet")
        embedded = (source.schema.metadata or {}).get(KEY)
        if not embedded or _json(embedded, data_file) != manifest:
            raise StorageError("Manifest disagrees with embedded Parquet schema")
        if (
            manifest["schema_version"] in MODERN
            and (source.schema.metadata or {}).get(DATASET_KEY) != name.encode()
        ):
            raise StorageError(f"Parquet dataset identity mismatch for {name!r}")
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
        if spec["dimensions"] == ["time"]:
            return TimeSeries(source, units, fields, time.get("source_units"))
        dims = spec["dimensions"]
        if dims == list(DIMENSIONS) or (
            manifest["schema_version"] == VERSION and isinstance(dims, list)
        ):
            return Dataset(
                source, units, fields, time.get("source_units"), dimensions=tuple(dims)
            )
        raise StorageError(f"Unsupported dimensions for {name!r}")
    except StorageError:
        raise
    except (KeyError, AttributeError, TypeError, ValueError, pa.ArrowException) as exc:
        raise StorageError(f"Invalid {name} at {data_file}: {exc}") from exc


def _load(root: Path, targets: Paths, files: Paths, manifest: dict) -> Run:
    # Never follow a path supplied by a manifest. Compare against the paths
    # selected by the caller, even when reading staged replacements.
    _regular(files[1])
    metadata = files[1].read_bytes()
    version = manifest["schema_version"]
    if (
        version in BOUND
        and manifest.get("metadata_sha256") != hashlib.sha256(metadata).hexdigest()
    ):
        raise StorageError(f"Metadata digest mismatch for {files[1]}")
    histories = {
        name: _read_history(name, file, manifest)
        for name, file in zip(
            manifest["datasets"], files[2 : 2 + len(manifest["datasets"])], strict=True
        )
    }
    try:
        catalogue = None
        if version == VERSION:
            _regular(files[-1])
            data = files[-1].read_bytes()
            if hashlib.sha256(data).hexdigest() != manifest.get("entities_sha256"):
                raise StorageError("Entities digest mismatch")
            catalogue = Catalogue.from_dict(_json(data, files[-1]))
        run = Run(histories, _json(metadata, files[1]), catalogue=catalogue)
    except (ValidationError, TypeError, KeyError, AttributeError) as exc:
        raise StorageError(f"Invalid run at {root}: {exc}") from exc
    if _manifest(run, root, targets, metadata, version) != manifest:
        raise StorageError(
            "Manifest does not match Parquet columns, summaries, file paths or supported layout"
        )
    return run
