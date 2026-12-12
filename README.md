# common-analysis

Part of the Common Tools suite: `common-models` describes geometry and
materials, `common-analysis` reads and analyses simulation results, and
`common-qa` tracks and compares runs. These projects are independent; a
direct analysis-to-QA integration is not yet provided.

The Python package `common_analysis` reads a material history through a
caller-supplied parser and saves it as a self-describing Parquet run. The
[example](main.py) uses shuffled synthetic observations of steel and air.
Air disappears after 0.1 seconds.

## Documentation

Build and serve the [documentation](docs/index.md) with `uv sync --locked --group docs` and `uv run mkdocs serve`. It includes a quickstart, examples, concepts, API reference and reader development guide.

Runs can also hold a time-only series. See the [material history](examples/history.py) and [CSV adapter](examples/series.py) scripts, the [processing and plotting guide](docs/examples/runnable.md) and [development checks](docs/guides/development.md).

## Run the example and checks

Use uv and Python 3.14. Choose a fresh destination each time.

```sh
uv sync --locked
uv run python main.py processed
uv run pytest -q
uv run ruff check .
uv run ruff format --check .
```

The example compares the original and reopened selections. In time order,
steel density is 7800, 7799 and 7797.125 kg/m³ at 0, 0.1 and 0.35 seconds.

```python
import common_analysis
from common_analysis import synthetic

reader = common_analysis.LegacyReader(parser=synthetic.parse, adapter=synthetic.adapt)
run = common_analysis.read("unused", reader=reader)
run.write("another-run", format="parquet")

history = common_analysis.open("another-run")["material_history"]
rho = history["density"].sel(material="steel", time=slice(0.1, 0.35))
print(history.time_units, rho.units, rho.dtype, rho.description)
print(rho.to_arrow().sort_by("time"))
```

Selection uses exact labels and inclusive time bounds in the original units.
A scalar time selects one instant. Chained selections intersect. Unobserved
keys yield no rows. Unknown dataset or quantity names raise `KeyError`.
Rows retain input order. Sort explicitly for chronological output.

## Connect an external parser

Keep private code and simulation files outside this repository. Inspect a
sanitised return value first. Check keys, types, units, material IDs, sampling
grids and restart boundaries against trusted output.

1. Supply a callable accepting a `pathlib.Path`. Wrap your existing parser
   if it needs a string or additional options. It loads the entire input.
2. Write a mapping function taking its return value. The
   [synthetic mapping](src/common_analysis/synthetic.py) demonstrates the contract.
   You can construct its `Output` and call `synthetic.adapt`, or build a
   `common_analysis.Dataset(pyarrow.dataset.dataset(table), time_units, fields)` and
   return `common_analysis.Run(dataset, metadata)`. Map each quantity name to
   `common_analysis.Field(units, description)`. Use owned Arrow buffers if the
   parser closes memory mappings.
3. Pass both callables to `common_analysis.LegacyReader` and call
   `common_analysis.read("outputs", reader=reader)`. Compare selected series with
   independent reference values before relying on the mapping.

Each row represents one unique pair of finite float64 time and nonblank
string material ID. Use stable IDs. All numeric columns must describe the
same observed keys in the same order. Verify that association in the adapter
before assembling columns. Never zip independent grids by position. Split
restarts into separate runs if keys repeat. Preserve nulls, NaNs, zeros and
absent rows separately. Supply source units and use an optional [schema](docs/examples/runnable.md) for dimensional checks, aliases and explicit conversion. Simulation metadata uses string keys and JSON scalar
values with finite numbers.

## Storage and limits

Writes materialise the full table, stage files beside the destination and
rename the completed directory into place. Existing paths are refused by default. Use [force](docs/examples/files.md#replacing-a-processed-run) for complete processed runs.
Keep the directory unchanged while reading.

- `manifest.json` describes the layout, coordinates, dtypes and quantities.
- `metadata.json` contains simulation metadata available as `run.metadata`.
- `material_history.parquet` embeds the manifest under `hydro.manifest`.

`common_analysis.open` accepts manifest versions 1.0 and 1.1 and checks the embedded manifest
and physical schema. It reads both coordinate columns to validate keys.
Quantity scans apply filters and column projection when you call
`to_arrow()`. Reopening needs only the processed directory and package.

Only synthetic data has been tested. Real parser parity, workload sizes
and performance remain unknown. Separate sampling grids, restart keys,
interpolation, QA export and other formats are outside
this first pass. See the [roadmap](hydro-analysis/docs/roadmap.md).
