"""Named histories with independent observation grids."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from math import isfinite
from pathlib import Path
from types import MappingProxyType
from typing import ClassVar, Literal, cast, overload

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.dataset as ds

from .errors import SchemaTypeError, ValidationError

type Scalar = str | int | float | bool | None
DIMENSIONS = ("time", "material")
type DataPath = str | Path | Mapping[str, str | Path]
type History = Dataset | TimeSeries


def _validate_names(names: tuple[str, ...]) -> None:
    if not names:
        raise ValidationError("A run needs at least one dataset")
    for name in names:
        if not isinstance(name, str) or not re.fullmatch(
            r"[A-Za-z0-9_][A-Za-z0-9_-]*", name
        ):
            raise ValidationError(f"Invalid dataset name: {name!r}")
    if len({name.lower() for name in names}) != len(names):
        raise ValidationError("Dataset names must be distinct ignoring case")


def _time_range(times: pa.ChunkedArray) -> tuple[float, float] | None:
    if not len(times):
        return None
    limits = cast(dict[str, float], pc.min_max(times).as_py())
    return limits["min"], limits["max"]


def _times(times: pa.ChunkedArray) -> tuple[float, ...]:
    return tuple(sorted(set(cast(list[float], pc.unique(times).to_pylist()))))


def _preview(items: tuple[str, ...]) -> str:
    text = ", ".join(item[:60] for item in items[:6])
    return text if len(items) <= 6 else f"{text}, … (+{len(items) - 6})"


def _label(value: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValidationError(f"Expected a non-empty name or units, got {value!r}")


def _time_filter(
    predicate: ds.Expression | None, time: float | slice | None
) -> ds.Expression | None:
    bounds = time if isinstance(time, slice) else slice(time, time)
    if bounds.step is not None:
        raise ValidationError("Time slices do not support a step")
    for endpoint, lower in ((bounds.start, True), (bounds.stop, False)):
        if endpoint is not None:
            if not isfinite(endpoint):
                raise ValidationError("Expected finite time bounds")
            condition = (
                ds.field("time") >= endpoint if lower else ds.field("time") <= endpoint
            )
            predicate = condition if predicate is None else predicate & condition
    return predicate


def _validated_keys(history: _History, dimensions: tuple[str, ...]) -> pa.Table:
    _label(history.time_units)
    if history.source_time_units is not None:
        _label(history.source_time_units)
    schema = history.source.schema
    if not history.quantities or set(dimensions).intersection(history.quantities):
        raise ValidationError("Expected quantities distinct from coordinates")
    if sorted(schema.names) != sorted([*dimensions, *history.quantities]):
        raise ValidationError("Columns must match coordinates and quantities exactly")
    if schema.field("time").type != pa.float64() or (
        "material" in dimensions and schema.field("material").type != pa.string()
    ):
        raise ValidationError("Expected float64 time and string material")
    for name, info in history.quantities.items():
        _label(name)
        dtype = schema.field(name).type
        if not isinstance(info, Field) or not (
            pa.types.is_floating(dtype) or pa.types.is_integer(dtype)
        ):
            raise ValidationError(f"{name} requires a Field and numeric dtype")
    keys = history.source.to_table(columns=list(dimensions))
    times = keys["time"]
    if times.null_count or pc.any(pc.invert(pc.is_finite(times))).as_py():
        raise ValidationError("Time must be finite and non-null")
    # Arrow hashes signed zeros separately even though filters match both.
    return keys.set_column(
        0, "time", pc.if_else(pc.equal(times, pa.scalar(0.0)), 0.0, times)
    )


@dataclass(frozen=True)
class Field:
    units: str
    description: str = ""
    display_name: str | None = None
    source_name: str | None = None
    source_units: str | None = None

    def __post_init__(self) -> None:
        _label(self.units)
        for value in (self.display_name, self.source_name, self.source_units):
            if value is not None:
                _label(value)
        if (self.source_name is None) != (self.source_units is None):
            raise ValidationError("Supply both source name and units")
        if not isinstance(self.description, str):
            raise SchemaTypeError("Description must be text")


@dataclass(frozen=True, repr=False)
class _Quantity:
    source: ds.Dataset
    name: str
    units: str
    description: str
    predicate: ds.Expression | None = None
    time_units: str = "unknown"
    display_name: str | None = None
    dimensions: ClassVar[tuple[str, ...]]

    @property
    def dtype(self) -> pa.DataType:
        return self.source.schema.field(self.name).type

    def __repr__(self) -> str:
        selected = " selected" if self.predicate is not None else ""
        return (
            f"<{type(self).__name__}{selected} {self.name!r} "
            f"{self.dimensions} {self.dtype} [{self.units}]> {self.description[:100]}"
        ).rstrip()

    def _selected_times(self) -> pa.ChunkedArray:
        return self.source.to_table(columns=["time"], filter=self.predicate)["time"]

    @property
    def time_range(self) -> tuple[float, float] | None:
        """Scan selected coordinates, including rows with missing measurements."""
        return _time_range(self._selected_times())

    @property
    def times(self) -> tuple[float, ...]:
        return _times(self._selected_times())

    def to_arrow(self) -> pa.Table:
        return self.source.to_table(
            columns=[*self.dimensions, self.name], filter=self.predicate
        )


@dataclass(frozen=True, repr=False)
class Quantity(_Quantity):
    dimensions = DIMENSIONS

    def sel(
        self, *, material: str | None = None, time: float | slice | None = None
    ) -> Quantity:
        """Intersect labels. Time slices include both endpoints."""
        predicate = self.predicate
        if material is not None:
            _label(material)
            condition = ds.field("material") == material
            predicate = condition if predicate is None else predicate & condition
        return replace(self, predicate=_time_filter(predicate, time))


@dataclass(frozen=True, repr=False)
class _History:
    source: ds.Dataset
    time_units: str
    quantities: Mapping[str, Field]
    source_time_units: str | None = None
    dimensions: ClassVar[tuple[str, ...]]
    n_observations: int = field(init=False)
    n_times: int = field(init=False)
    time_range: tuple[float, float] | None = field(init=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "quantities", MappingProxyType(dict(self.quantities)))
        keys = _validated_keys(self, self.dimensions)
        object.__setattr__(self, "n_observations", keys.num_rows)
        object.__setattr__(self, "time_range", _time_range(keys["time"]))
        object.__setattr__(self, "n_times", pc.count_distinct(keys["time"]).as_py())
        self._validate(keys)

    def _validate(self, keys: pa.Table) -> None:
        raise NotImplementedError

    @property
    def quantity_names(self) -> tuple[str, ...]:
        """Quantity names in column declaration order."""
        return tuple(self.quantities)

    @property
    def n_quantities(self) -> int:
        return len(self.quantities)

    @property
    def times(self) -> tuple[float, ...]:
        """Scan the time column for sorted unique observation times."""
        return _times(self.source.to_table(columns=["time"])["time"])

    def summary(self) -> dict:
        """Return cached counts and the inclusive range in stored time units."""
        return {
            "n_observations": self.n_observations,
            "n_times": self.n_times,
            "time_range": list(self.time_range) if self.time_range else None,
            "n_quantities": self.n_quantities,
        }

    def __repr__(self) -> str:
        lines = [
            f"<{type(self).__name__} {self.dimensions}> {self.n_observations} observations",
            f"  {self.n_times} times: {self.time_range} {self.time_units}",
        ]
        if isinstance(self, Dataset):
            lines.append(f"  {self.n_materials} materials: {_preview(self.materials)}")
        for name in self.quantity_names[:6]:
            info = self.quantities[name]
            lines.append(
                f"  {name[:60]}  {self.source.schema.field(name).type}  [{info.units}]  {info.description[:80]}".rstrip()
            )
        if self.n_quantities > 6:
            lines.append(f"  … (+{self.n_quantities - 6} quantities)")
        return "\n".join(lines)


@dataclass(frozen=True, repr=False)
class Dataset(_History):
    """Observations indexed by time and material."""

    dimensions = DIMENSIONS
    materials: tuple[str, ...] = field(init=False)

    @property
    def n_materials(self) -> int:
        return len(self.materials)

    def summary(self) -> dict:
        return {
            **super().summary(),
            "n_materials": self.n_materials,
            "materials": list(self.materials[:32]),
            "materials_truncated": self.n_materials > 32,
        }

    def _validate(self, keys: pa.Table) -> None:
        materials: pa.ChunkedArray = keys["material"]
        if (
            materials.null_count
            or pc.index(
                cast(pa.ChunkedArray, pc.utf8_trim_whitespace(materials)), ""
            ).as_py()
            >= 0
        ):
            raise ValidationError("Material IDs must be non-empty strings")
        if keys.group_by(list(DIMENSIONS)).aggregate([]).num_rows != keys.num_rows:
            raise ValidationError(
                "Duplicate (time, material) key. Separate restart segments before reading."
            )

        object.__setattr__(
            self,
            "materials",
            tuple(sorted(cast(list[str], pc.unique(materials).to_pylist()))),
        )

    def __getitem__(self, name: str) -> Quantity:
        field = self.quantities[name]
        return Quantity(
            self.source,
            name,
            field.units,
            field.description,
            time_units=self.time_units,
            display_name=field.display_name,
        )


@dataclass(frozen=True, init=False, repr=False)
class Run:
    """One or more named histories sharing scalar simulation metadata."""

    histories: Mapping[str, History]
    metadata: Mapping[str, Scalar]

    def __init__(
        self,
        history: History | Mapping[str, History] | None = None,
        metadata: Mapping[str, Scalar] | None = None,
        *,
        datasets: Mapping[str, History] | None = None,
    ) -> None:
        if datasets is not None:
            if history is not None:
                raise ValidationError("Supply either history or datasets")
            history = datasets
        if isinstance(history, Mapping):
            entries = dict(history)
        elif isinstance(history, (Dataset, TimeSeries)):
            entries = {
                "time_series"
                if isinstance(history, TimeSeries)
                else "material_history": history
            }
        else:
            raise ValidationError("Expected a history or mapping of datasets")
        _validate_names(tuple(entries))
        for name, item in entries.items():
            if not isinstance(item, (Dataset, TimeSeries)):
                raise SchemaTypeError(f"Expected a history for {name!r}")
            if (name == "time_series" and not isinstance(item, TimeSeries)) or (
                name == "material_history" and not isinstance(item, Dataset)
            ):
                raise ValidationError(f"Wrong layout for reserved dataset {name!r}")
        object.__setattr__(self, "histories", MappingProxyType(entries))
        object.__setattr__(self, "metadata", MappingProxyType(dict(metadata or {})))
        for name, value in self.metadata.items():
            _label(name)
            if type(value) not in (str, int, float, bool, type(None)) or (
                isinstance(value, float) and not isfinite(value)
            ):
                raise ValidationError(f"Metadata {name} must be a finite JSON scalar")

    @property
    def datasets(self) -> tuple[str, ...]:
        """Dataset names in insertion order."""
        return tuple(self.histories)

    @property
    def history(self) -> History:
        if len(self.histories) != 1:
            raise ValidationError("Multiple datasets. Select one with run[name].")
        return next(iter(self.histories.values()))

    def summary(self) -> dict:
        """Return metadata and per-history discovery information without scanning."""
        return {
            "metadata": dict(self.metadata),
            "datasets": {
                name: {
                    **h.summary(),
                    "dimensions": list(h.dimensions),
                    "time_units": h.time_units,
                    "quantity_names": list(h.quantity_names),
                }
                for name, h in self.histories.items()
            },
        }

    def __repr__(self) -> str:
        count = len(self.histories)
        lines = [f"<Run: {count} dataset{'s' if count != 1 else ''}>"]
        for key in tuple(self.metadata)[:6]:
            lines.append(f"  {key[:60]}: {str(self.metadata[key])[:80]}")
        if len(self.metadata) > 6:
            lines.append(f"  … (+{len(self.metadata) - 6} metadata entries)")
        for name in self.datasets[:6]:
            h = self[name]
            lines.append(
                f"  {name[:60]} {h.dimensions}: {h.n_observations} observations, {h.n_quantities} quantities"
            )
        if len(self.histories) > 6:
            lines.append(f"  … (+{len(self.histories) - 6} datasets)")
        return "\n".join(lines)

    @overload
    def __getitem__(self, name: Literal["material_history"]) -> Dataset: ...
    @overload
    def __getitem__(self, name: Literal["time_series"]) -> TimeSeries: ...
    @overload
    def __getitem__(self, name: str) -> Dataset | TimeSeries: ...
    def __getitem__(self, name: str) -> Dataset | TimeSeries:
        return self.histories[name]

    def write(
        self,
        path: str | Path,
        *,
        format: str = "parquet",
        force: bool = False,
        manifest_path: str | Path | None = None,
        metadata_path: str | Path | None = None,
        data_path: DataPath | None = None,
    ) -> None:
        """Write one Parquet file per history and two shared JSON sidecars.

        For multiple datasets, supply a complete name-to-path mapping in
        data_path or omit it to use the default dataset filenames.
        """
        from .storage import write

        if format != "parquet":
            raise ValidationError(f"Unsupported format {format!r}")
        write(
            self,
            Path(path),
            force=force,
            manifest_path=manifest_path,
            metadata_path=metadata_path,
            data_path=data_path,
        )


@dataclass(frozen=True, repr=False)
class TimeSeriesQuantity(_Quantity):
    """One quantity indexed by time."""

    dimensions = ("time",)

    def sel(self, *, time: float | slice | None = None) -> TimeSeriesQuantity:
        return replace(self, predicate=_time_filter(self.predicate, time))


@dataclass(frozen=True, repr=False)
class TimeSeries(_History):
    """Observations with one unique time coordinate and numeric quantities."""

    dimensions = ("time",)

    def _validate(self, keys: pa.Table) -> None:
        if self.n_times != self.n_observations:
            raise ValidationError(
                "Duplicate time. Separate restart segments before reading."
            )

    def __getitem__(self, name: str) -> TimeSeriesQuantity:
        field = self.quantities[name]
        return TimeSeriesQuantity(
            self.source,
            name,
            field.units,
            field.description,
            time_units=self.time_units,
            display_name=field.display_name,
        )
