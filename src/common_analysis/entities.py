"""Problem-specific entities and declared region/material relationships."""

from __future__ import annotations

import tomllib
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace
from math import isfinite
from pathlib import Path
from types import MappingProxyType

from .errors import ValidationError

type Scalar = str | int | float | bool | None
type Connection = tuple[str, str]


def _label(value: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValidationError(f"Expected a non-empty name or units, got {value!r}")


def _scalars(values: Mapping[str, Scalar]) -> Mapping[str, Scalar]:
    if not isinstance(values, Mapping):
        raise ValidationError("Expected a property table")
    for name, value in values.items():
        _label(name)
        if type(value) not in (str, int, float, bool, type(None)) or (
            isinstance(value, float) and not isfinite(value)
        ):
            raise ValidationError(f"Property {name} must be a finite JSON scalar")
    return MappingProxyType(dict(values))


@dataclass(frozen=True)
class Entity:
    """Stable solver ID, optional source name and properties, and presentation labels."""

    id: str
    source_name: str | None = None
    display_name: str | None = None
    description: str = ""
    properties: Mapping[str, Scalar] = field(default_factory=dict)
    source_properties: Mapping[str, Scalar] | None = None

    def __post_init__(self) -> None:
        _label(self.id)
        for value in (self.source_name, self.display_name):
            if value is not None:
                _label(value)
        if not isinstance(self.description, str):
            raise ValidationError("Description must be text")
        object.__setattr__(self, "properties", _scalars(self.properties))
        if self.source_properties is not None:
            object.__setattr__(
                self, "source_properties", _scalars(self.source_properties)
            )

    @property
    def label(self) -> str:
        return self.display_name or self.source_name or self.id

    def as_dict(self) -> dict:
        result = {
            "id": self.id,
            "source_name": self.source_name,
            "display_name": self.display_name,
            "description": self.description,
            "properties": dict(self.properties),
        }
        if self.source_properties is not None:
            result["source_properties"] = dict(self.source_properties)
        return result


@dataclass(frozen=True, init=False)
class Catalogue:
    """Entity sets keyed by dimension, plus declared (region, material) ID pairs."""

    entities: Mapping[str, Mapping[str, Entity]]
    connections: tuple[Connection, ...]

    def __init__(
        self,
        *,
        materials: Iterable[Entity] = (),
        regions: Iterable[Entity] = (),
        connections: Iterable[Connection] = (),
        entities: Mapping[str, Iterable[Entity]] | None = None,
    ) -> None:
        groups: dict[str, dict[str, Entity]] = {}
        for dimension, items in [
            *(entities or {}).items(),
            ("material", materials),
            ("region", regions),
        ]:
            _label(dimension)
            if dimension == "time":
                raise ValidationError("Time is not an entity dimension")
            for item in items:
                if not isinstance(item, Entity):
                    raise ValidationError(f"Expected Entity for {dimension}")
                group = groups.setdefault(dimension, {})
                if item.id in group:
                    raise ValidationError(f"Duplicate {dimension} ID {item.id!r}")
                group[item.id] = item
        links = set()
        for pair in connections:
            if not isinstance(pair, (list, tuple)) or len(pair) != 2:
                raise ValidationError("Expected a (region, material) pair")
            region, material = pair
            _label(region)
            _label(material)
            if (region, material) in links:
                raise ValidationError(f"Duplicate region/material pair {pair}")
            links.add((region, material))
        object.__setattr__(self, "connections", tuple(sorted(links)))
        object.__setattr__(
            self,
            "entities",
            MappingProxyType({k: MappingProxyType(v) for k, v in groups.items()}),
        )

    def resolve(self, dimension: str, label: str) -> str:
        """IDs take precedence. Ambiguous names require an explicit ID."""
        _label(label)
        entries = self.entities.get(dimension, {})
        if label in entries:
            return label
        matches = [
            e.id for e in entries.values() if label in (e.source_name, e.display_name)
        ]
        if len(matches) > 1:
            raise ValidationError(
                f"Ambiguous {dimension} name {label!r}. Select by ID."
            )
        return matches[0] if matches else label

    def complete(self, observed: Mapping[str, set[str]]) -> Catalogue:
        groups = {key: list(group.values()) for key, group in self.entities.items()}
        for key, ids in observed.items():
            missing = ids.difference(self.entities.get(key, {}))
            groups.setdefault(key, []).extend(Entity(id) for id in sorted(missing))
        result = Catalogue(entities=groups, connections=self.connections)
        for region, material in self.connections:
            if region not in result.entities.get(
                "region", {}
            ) or material not in result.entities.get("material", {}):
                raise ValidationError(
                    f"Unknown region or material in connection {(region, material)}"
                )
        return result

    def override(
        self, path: str | Path, *, allow_property_overrides: bool = False
    ) -> Catalogue:
        """Apply a problem TOML file without modifying IDs or solver names."""
        with Path(path).open("rb") as stream:
            config = tomllib.load(stream)
        groups = {key: dict(group) for key, group in self.entities.items()}
        for section, changes in config.items():
            dimension = section.removesuffix("s")
            if (
                dimension not in groups
                or section != dimension + "s"
                or not isinstance(changes, dict)
            ):
                raise ValidationError(f"Unknown entity section {section!r}")
            for id, updates in changes.items():
                if id not in groups[dimension]:
                    raise ValidationError(f"Unknown {dimension} ID {id!r}")
                if not isinstance(updates, dict) or updates.keys() - {
                    "display_name",
                    "description",
                    "properties",
                }:
                    raise ValidationError(f"Invalid overrides for {section}.{id}")
                old = groups[dimension][id]
                if "properties" in updates:
                    if not allow_property_overrides:
                        raise ValidationError(
                            "Property changes require allow_property_overrides=True"
                        )
                    updates["source_properties"] = (
                        old.properties
                        if old.source_properties is None
                        else old.source_properties
                    )
                    updates["properties"] = {
                        **old.properties,
                        **_scalars(updates["properties"]),
                    }
                groups[dimension][id] = replace(old, **updates)
        return Catalogue(
            entities={k: v.values() for k, v in groups.items()},
            connections=self.connections,
        )

    def as_dict(self) -> dict:
        return {
            "entities": {
                d: [e.as_dict() for e in group.values()]
                for d, group in self.entities.items()
            },
            "connections": [{"region": r, "material": m} for r, m in self.connections],
        }

    @classmethod
    def from_dict(cls, data: dict) -> Catalogue:
        result = cls(
            entities={
                d: [Entity(**item) for item in items]
                for d, items in data["entities"].items()
            },
            connections=[
                (pair["region"], pair["material"]) for pair in data["connections"]
            ],
        )
        if result.as_dict() != data:
            raise ValidationError("Invalid catalogue layout")
        return result
