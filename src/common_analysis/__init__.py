"""Read a simulation through an injected parser or reopen a processed run."""

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

from .entities import Catalogue, Connection, Entity, Scalar
from .errors import (
    AnalysisError,
    NumericalError,
    SchemaTypeError,
    StorageError,
    UnitConversionError,
    ValidationError,
)
from .model import (
    Dataset,
    Field,
    History,
    Quantity,
    Run,
    TimeSeries,
    TimeSeriesQuantity,
)
from .processing import between, moving_average, plot, reduce_time
from .schema import Schema, Variable, read_history
from .storage import open_run as open
from .storage import read_manifest

__all__ = [
    "AnalysisError",
    "Catalogue",
    "Dataset",
    "Entity",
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
    "read_history",
    "read_manifest",
    "reduce_time",
]


@dataclass(frozen=True)
class LegacyReader[T]:
    parser: Callable[[Path], T]
    adapter: Callable[[T], Run | Catalogue]

    def __call__(self, path: Path) -> Run | Catalogue:
        return self.adapter(self.parser(path))


type Reader = Callable[[Path], Run | Catalogue]


def _combine(parts: Iterable[Run | Catalogue]) -> Run:
    histories: dict[str, History] = {}
    metadata: dict[str, Scalar] = {}
    groups: dict[str, dict[str, Entity]] = {}
    links: set[Connection] = set()
    for part in parts:
        if isinstance(part, Run):
            for name, history in part.histories.items():
                if name in histories:
                    raise ValidationError(f"Duplicate dataset {name!r}")
                histories[name] = history
            for key, value in part.metadata.items():
                if key in metadata and (
                    metadata[key] != value or type(metadata[key]) is not type(value)
                ):
                    raise ValidationError(f"Conflicting metadata {key!r}")
                metadata[key] = value
            if not part._store_catalogue:
                continue
            part = part.catalogue
        if not isinstance(part, Catalogue):
            raise SchemaTypeError("Readers must return a Run or Catalogue")
        links.update(part.connections)
        for dimension, entries in part.entities.items():
            group = groups.setdefault(dimension, {})
            for id, entry in entries.items():
                if id in group and group[id] != entry:
                    if entry == Entity(id):
                        continue
                    if group[id] != Entity(id):
                        raise ValidationError(f"Conflicting {dimension} ID {id!r}")
                group[id] = entry
    catalogue = (
        Catalogue(
            entities={key: v.values() for key, v in groups.items()}, connections=links
        )
        if groups or links
        else None
    )
    return Run(histories, metadata, catalogue=catalogue)


def read(
    source: str | Path,
    *,
    reader: Reader | None = None,
    readers: Iterable[Reader] | None = None,
    schema: Schema | None = None,
    convert: bool = False,
    overrides: str | Path | None = None,
    allow_property_overrides: bool = False,
) -> Run:
    """Read one path with a reader or combine histories and catalogues from several.

    Each callable receives the source path. LegacyReader runs its parser then
    its adapter. Apply optional problem overrides after joining on solver IDs.
    """
    if convert and schema is None:
        raise ValidationError("Conversion requires a schema")
    if (reader is None) == (readers is None):
        raise ValidationError("Supply either reader or readers")
    path = Path(source)

    if reader is not None:
        run = reader(path)
        if not isinstance(run, Run):
            raise ValidationError("A single reader must return a Run")
    else:
        assert readers is not None
        run = _combine(item(path) for item in readers)
    if overrides is not None:
        run = run.with_overrides(
            overrides, allow_property_overrides=allow_property_overrides
        )
    return run if schema is None else schema.apply(run, convert=convert)
