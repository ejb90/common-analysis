"""Read a simulation through an injected parser or reopen a processed run."""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from .errors import (
    AnalysisError,
    NumericalError,
    SchemaTypeError,
    StorageError,
    UnitConversionError,
    ValidationError,
)
from .model import Dataset, Field, Quantity, Run, TimeSeries, TimeSeriesQuantity
from .processing import between, moving_average, plot, reduce_time
from .schema import Schema, Variable
from .storage import open_run as open
from .storage import read_manifest

__all__ = [
    "AnalysisError",
    "Dataset",
    "Field",
    "LegacyReader",
    "NumericalError",
    "Quantity",
    "Run",
    "Schema",
    "SchemaTypeError",
    "StorageError",
    "TimeSeries",
    "TimeSeriesQuantity",
    "UnitConversionError",
    "ValidationError",
    "Variable",
    "between",
    "moving_average",
    "open",
    "plot",
    "read",
    "read_manifest",
    "reduce_time",
]


@dataclass(frozen=True)
class LegacyReader[T]:
    parser: Callable[[Path], T]
    adapter: Callable[[T], Run]


def read[T](
    source: str | Path,
    *,
    reader: LegacyReader[T],
    schema: Schema | None = None,
    convert: bool = False,
) -> Run:
    """Parse the entire source before adapting it."""
    if convert and schema is None:
        raise ValidationError("Conversion requires a schema")
    run = reader.adapter(reader.parser(Path(source)))
    return run if schema is None else schema.apply(run, convert=convert)
