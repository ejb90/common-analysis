# Development

Run from the repository root with Python 3.14. The CI test job runs the synthetic suite including both example scripts, the headless plot and a combined statement and branch coverage gate of 85%.

```sh
uv sync --locked --group docs --extra plot
uv run --extra plot pytest -q --cov
uv run ruff check .
uv run ruff format --check .
uv run --extra plot ty check src examples main.py
uv run --group docs mkdocs build --strict
uv build
```

Use `uv run --group docs mkdocs serve` for local previews. The development group includes Arrow type stubs and coverage tooling. Pint adds a unit registry and its parsing dependencies. NumPy handles vector conversions and rolling means. Only plotting needs Matplotlib.

## Test data

Keep small synthetic inputs and independently calculated expectations in version control. Generate larger fixtures deterministically with fixed seeds in temporary directories. Keep private parsers, credentials, large datasets and actual simulation outputs in external storage with access controls.

For an optional comparison, create a local JSON file outside the repository next to a processed run. Supply a complete chronologically ordered series from a trusted independent reference. The following numbers correspond to the synthetic quickstart.

```json
{
  "run": "processed", "quantity": "density", "material": "steel",
  "time_units": "s", "units": "kg/m^3",
  "times": [0, 0.1, 0.35], "values": [7800, 7799, 7797.125]
}
```

```sh
COMMON_ANALYSIS_REFERENCE=/path/to/reference.json uv run pytest -m integration -q
```

This test compares the stored selection and units exactly. Without the environment variable it skips. It does not run a private parser or validate other series. Real solver parity and representative performance checks remain outstanding.
