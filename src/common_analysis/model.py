"""One observed row per (time, material) key."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from math import isfinite
from pathlib import Path
from types import MappingProxyType
from typing import Literal, cast, overload

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.dataset as ds

from .errors import SchemaTypeError, ValidationError

type Scalar = str | int | float | bool | None
DIMENSIONS = ("time", "material")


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


def _validated_keys(
    history: Dataset | TimeSeries, dimensions: tuple[str, ...]
) -> pa.Table:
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
    for name, field in history.quantities.items():
        _label(name)
        dtype = schema.field(name).type
        if not isinstance(field, Field) or not (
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


@dataclass(frozen=True)
class Quantity:
    source: ds.Dataset
    name: str
    units: str
    description: str
    predicate: ds.Expression | None = None
    time_units: str = "unknown"
    display_name: str | None = None
    dimensions = DIMENSIONS

    @property
    def dtype(self) -> pa.DataType:
        return self.source.schema.field(self.name).type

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

    def to_arrow(self) -> pa.Table:
        return self.source.to_table(
            columns=[*DIMENSIONS, self.name], filter=self.predicate
        )


@dataclass(frozen=True)
class Dataset:
    source: ds.Dataset
    time_units: str
    quantities: Mapping[str, Field]
    source_time_units: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "quantities", MappingProxyType(dict(self.quantities)))
        keys = _validated_keys(self, DIMENSIONS)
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


@dataclass(frozen=True)
class Run:
    history: Dataset | TimeSeries
    metadata: Mapping[str, Scalar]

    def __post_init__(self) -> None:
        object.__setattr__(self, "metadata", MappingProxyType(dict(self.metadata)))
        for name, value in self.metadata.items():
            _label(name)
            if type(value) not in (str, int, float, bool, type(None)) or (
                isinstance(value, float) and not isfinite(value)
            ):
                raise ValidationError(f"Metadata {name} must be a finite JSON scalar")

    @overload
    def __getitem__(self, name: Literal["material_history"]) -> Dataset: ...
    @overload
    def __getitem__(self, name: Literal["time_series"]) -> TimeSeries: ...
    @overload
    def __getitem__(self, name: str) -> Dataset | TimeSeries: ...
    def __getitem__(self, name: str) -> Dataset | TimeSeries:
        expected = (
            "time_series"
            if isinstance(self.history, TimeSeries)
            else "material_history"
        )
        if name != expected:
            raise KeyError(name)
        return self.history

    def write(
        self,
        path: str | Path,
        *,
        format: str = "parquet",
        force: bool = False,
        manifest_path: str | Path | None = None,
        metadata_path: str | Path | None = None,
        data_path: str | Path | None = None,
    ) -> None:
        """Write a run, optionally choosing individual file paths relative to path."""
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


@dataclass(frozen=True)
class TimeSeriesQuantity:
    """One quantity indexed by time."""

    source: ds.Dataset
    name: str
    units: str
    description: str
    predicate: ds.Expression | None = None
    time_units: str = "unknown"
    display_name: str | None = None
    dimensions = ("time",)

    @property
    def dtype(self) -> pa.DataType:
        return self.source.schema.field(self.name).type

    def sel(self, *, time: float | slice | None = None) -> TimeSeriesQuantity:
        return replace(self, predicate=_time_filter(self.predicate, time))

    def to_arrow(self) -> pa.Table:
        return self.source.to_table(columns=["time", self.name], filter=self.predicate)


@dataclass(frozen=True)
class TimeSeries:
    """Observations with one unique time coordinate and numeric quantities."""

    source: ds.Dataset
    time_units: str
    quantities: Mapping[str, Field]
    source_time_units: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "quantities", MappingProxyType(dict(self.quantities)))
        times = _validated_keys(self, ("time",))["time"]
        if len(pc.unique(times)) != len(times):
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
