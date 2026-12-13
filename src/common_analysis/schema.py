"""Explicit reader normalization for aligned Arrow columns."""

import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from types import MappingProxyType

import numpy as np
import pint
import pyarrow as pa
import pyarrow.dataset as ds

from .entities import _label
from .errors import (
    NumericalError,
    SchemaTypeError,
    UnitConversionError,
    ValidationError,
)
from .model import DIMENSIONS, Dataset, Field, Run, TimeSeries


@cache
def _registry() -> pint.UnitRegistry:
    return pint.UnitRegistry()


def _unit(label: str):
    _label(label)
    try:
        return _registry().parse_units(label)
    except (
        pint.PintError,
        ValueError,
        SyntaxError,
        ArithmeticError,
        AssertionError,
    ) as exc:
        raise UnitConversionError(f"Invalid units {label!r}") from exc


def _convert(
    column: pa.ChunkedArray, source: str, target: str, convert: bool
) -> pa.ChunkedArray:
    start, end = _unit(source), _unit(target)
    if not start.is_compatible_with(end):
        raise UnitConversionError(f"Incompatible units {source!r} and {target!r}")
    if start == end:
        return column
    if not convert:
        raise UnitConversionError(
            f"Conversion from {source} to {target} requires convert=True"
        )
    try:
        values = column.cast(pa.float64()).to_numpy()
        with np.errstate(over="raise", invalid="raise"):
            result = _registry().Quantity(values, start).to(end).magnitude
    except (pa.ArrowInvalid, FloatingPointError, OverflowError) as exc:
        raise NumericalError(
            f"Unsafe conversion from {source!r} to {target!r}: {exc}"
        ) from exc
    except (pint.PintError, ArithmeticError, ValueError) as exc:
        raise UnitConversionError(
            f"Cannot convert {source!r} to {target!r}: {exc}"
        ) from exc
    if np.any(np.isfinite(values) & ~np.isfinite(result)):
        raise NumericalError(f"Non-finite result converting {source!r} to {target!r}")
    return pa.chunked_array([pa.array(result, mask=column.is_null().to_numpy())])


@dataclass(frozen=True)
class Variable:
    """Canonical units, exact output dtype and accepted source names."""

    units: str
    dtype: pa.DataType
    display_name: str
    description: str = ""
    aliases: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        _unit(self.units)
        _label(self.display_name)
        if not isinstance(self.aliases, tuple) or not isinstance(self.description, str):
            raise SchemaTypeError("Expected a tuple of aliases and a text description")
        if not isinstance(self.dtype, pa.DataType) or not (
            pa.types.is_integer(self.dtype) or pa.types.is_floating(self.dtype)
        ):
            raise SchemaTypeError("Expected a numeric Arrow dtype")


@dataclass(frozen=True)
class Schema:
    """Complete mapping from stored names to variables for one dataset."""

    time_units: str
    variables: Mapping[str, Variable]

    def __post_init__(self) -> None:
        if not _unit(self.time_units).is_compatible_with(_unit("s")):
            raise UnitConversionError("Expected units of time")
        if not self.variables:
            raise ValidationError("Expected at least one variable")
        object.__setattr__(self, "variables", MappingProxyType(dict(self.variables)))
        seen = set(DIMENSIONS)
        for name, variable in self.variables.items():
            for label in (name, *variable.aliases):
                _label(label)
                if label in seen:
                    raise ValidationError(f"Reserved or conflicting name {label!r}")
                seen.add(label)

    def apply(
        self, run: Run, *, convert: bool = False, dataset: str | None = None
    ) -> Run:
        """Convert one history, preserving its name and all other histories."""
        if dataset is None:
            if len(run.datasets) != 1:
                raise ValidationError(
                    "Specify dataset= when applying a schema to multiple histories"
                )
            dataset = run.datasets[0]
        history = run[dataset]
        if history.source_time_units is not None:
            raise ValidationError(
                "Apply a schema only once to preserve source provenance"
            )
        table = history.source.to_table()
        columns = {
            "time": _convert(
                table["time"], history.time_units, self.time_units, convert
            )
        }
        for dimension in history.dimensions[1:]:
            if dimension in self.variables:
                raise ValidationError(f"Quantity conflicts with coordinate {dimension}")
            columns[dimension] = table[dimension]
        remaining = set(history.quantities)
        fields = {}
        for name, spec in self.variables.items():
            matches = remaining.intersection((name, *spec.aliases))
            if len(matches) != 1:
                raise ValidationError(
                    f"Expected one source for {name!r}, found {sorted(matches)}"
                )
            source = matches.pop()
            remaining.remove(source)
            units = history.quantities[source].units
            values = _convert(table[source], units, spec.units, convert)
            if values.type != spec.dtype:
                raise SchemaTypeError(
                    f"{name} requires {spec.dtype}, got {values.type}"
                )
            columns[name] = values
            fields[name] = Field(
                spec.units, spec.description, spec.display_name, source, units
            )
        if remaining:
            raise ValidationError(f"Unmapped quantities {sorted(remaining)}")
        source = ds.dataset(pa.table(columns))
        if isinstance(history, Dataset):
            result = Dataset(
                source,
                self.time_units,
                fields,
                history.time_units,
                dimensions=history.dimensions,
            )
        else:
            result = TimeSeries(source, self.time_units, fields, history.time_units)
        return Run(
            {**run.histories, dataset: result},
            run.metadata,
            catalogue=run.catalogue if run._store_catalogue else None,
        )


def _dtype(dtype: pa.DataType) -> str:
    return f"float{dtype.bit_width}" if pa.types.is_floating(dtype) else str(dtype)


def read_history(source: ds.Dataset, schema: str | Path) -> Dataset | TimeSeries:
    """Bind a TOML declaration to one Arrow history. No conversion or unit inference."""
    with Path(schema).open("rb") as stream:
        spec = tomllib.load(stream)
    if (
        set(spec) != {"dimensions", "time_units", "quantities"}
        or not isinstance(spec["dimensions"], list)
        or not isinstance(spec["quantities"], dict)
    ):
        raise ValidationError("Expected dimensions, time_units and quantities")
    fields = {}
    for name, info in spec["quantities"].items():
        if (
            not isinstance(info, dict)
            or not {"units", "dtype"} <= info.keys()
            or info.keys() - {"units", "dtype", "description", "display_name"}
        ):
            raise ValidationError(f"Invalid quantity declaration for {name!r}")
        if source.schema.get_field_index(name) < 0:
            raise ValidationError(f"Missing or ambiguous column {name!r}")
        dtype = source.schema.field(name).type
        actual = _dtype(dtype)
        if info["dtype"] != actual:
            raise SchemaTypeError(f"{name} requires {info['dtype']}, got {actual}")
        fields[name] = Field(
            info["units"], info.get("description", ""), info.get("display_name")
        )
    dims = tuple(spec["dimensions"])
    if dims == ("time",):
        return TimeSeries(source, spec["time_units"], fields)
    return Dataset(source, spec["time_units"], fields, dimensions=dims)
