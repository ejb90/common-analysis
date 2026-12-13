"""Example parser and mapping for a fictional shared-grid output."""

from pathlib import Path
from typing import TypedDict

import pyarrow as pa
import pyarrow.dataset as ds

from .entities import Scalar
from .errors import ValidationError
from .model import Dataset, Field, Run


class Measurement(TypedDict):
    values: pa.Array
    units: str
    description: str


class Output(TypedDict):
    metadata: dict[str, Scalar]
    time: pa.Array
    time_units: str
    material: pa.Array
    measurements: dict[str, Measurement]


def parse(source: Path) -> Output:
    """Ignore the path and return shuffled observations. Air disappears after 0.1 s."""
    return {
        "metadata": {
            "uid": "run_001",
            "model": "example",
            "version": "v1.0",
            "date": "2026-12-12T12:00:00Z",
            "cycles": 3,
            "complete": True,
        },
        "time": pa.array([0.1, 0.0, 0.35, 0.1, 0.0]),
        "time_units": "s",
        "material": pa.array(["air", "steel", "steel", "steel", "air"]),
        "measurements": {
            "density": {
                "values": pa.array([1.19, 7800.0, 7797.125, 7799.0, 1.2]),
                "units": "kg/m^3",
                "description": "Material average density",
            },
            "temperature": {
                "values": pa.array(
                    [None, 300.0, float("nan"), 302.0, 305.0], type=pa.float32()
                ),
                "units": "K",
                "description": "Temperature",
            },
            "pressure": {
                "values": pa.array(
                    [0, 100000, 100030, 100020, 100000], type=pa.int32()
                ),
                "units": "Pa",
                "description": "Pressure",
            },
        },
    }


def adapt(raw: Output) -> Run:
    """Map aligned columns without sorting, joining or filling observations."""
    columns = {"time": raw["time"], "material": raw["material"]}
    fields = {}
    for name, measurement in raw["measurements"].items():
        if name in columns:
            raise ValidationError(f"Reserved coordinate name {name!r}")
        fields[name] = Field(measurement["units"], measurement["description"])
        columns[name] = measurement["values"]
    for name, values in columns.items():
        if len(values) != len(raw["time"]):
            raise ValidationError(f"Length mismatch for {name} against time")
    history = Dataset(ds.dataset(pa.table(columns)), raw["time_units"], fields)
    return Run(history, raw["metadata"])
