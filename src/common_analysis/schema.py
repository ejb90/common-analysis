"""Explicit reader normalization for aligned Arrow columns."""

from collections.abc import Mapping
from dataclasses import dataclass
from functools import cache
from types import MappingProxyType

import numpy as np
import pint
import pyarrow as pa
import pyarrow.dataset as ds

from .errors import (
    NumericalError,
    SchemaTypeError,
    UnitConversionError,
    ValidationError,
)
from .model import DIMENSIONS, Dataset, Field, Run, _label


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
        if isinstance(history, Dataset):
            columns["material"] = table["material"]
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
        result = type(history)(
            ds.dataset(pa.table(columns)), self.time_units, fields, history.time_units
        )
        return Run({**run.histories, dataset: result}, run.metadata)
