"""Optional validation against independently supplied reference rows."""

import json
import os
from pathlib import Path

import pytest

import common_analysis as ca


@pytest.mark.integration
def test_external_selection():
    if not (reference := os.getenv("COMMON_ANALYSIS_REFERENCE")):
        pytest.skip("Set COMMON_ANALYSIS_REFERENCE to an external reference JSON file")
    path = Path(reference)
    spec = json.loads(path.read_bytes())
    history = ca.open(path.parent / spec["run"])["material_history"]
    quantity = history[spec["quantity"]].sel(material=spec["material"])
    assert history.time_units == spec["time_units"]
    assert quantity.units == spec["units"]
    table = quantity.to_arrow().sort_by("time")
    assert table.num_rows > 0
    assert table["time"].to_pylist() == spec["times"]
    assert table[quantity.name].to_pylist() == spec["values"]
