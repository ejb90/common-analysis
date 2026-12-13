# common-analysis

Read simulation histories through a Python adapter, select observations by time
or by material, region or probe, and save a Parquet run that you can reopen without the original
parser. A run groups named labelled histories and time-only series. The package
provides selection, unit conversion, basic processing and Parquet storage;
you supply the parser for your simulation output.

**[Read the documentation](https://ejb90.github.io/common-analysis/)**

## Try it

From a checkout with Python 3.12 or newer and [uv](https://docs.astral.sh/uv/), run the
synthetic example in a fresh directory.

```sh
uv sync --locked
uv run python main.py processed
```

The example writes `processed/` and checks the reopened steel density against
the original selection. To inspect the saved run in Python, use the same
environment.

The base installation includes `common-analysis inspect processed`. From a checkout,
use `uv run common-analysis inspect processed`.

```python
import common_analysis as ca

run = ca.open("processed")
density = run["material_history"]["density"].sel(material="steel")
print(density.to_arrow().sort_by("time").to_pydict())
print(ca.reduce_time(density, "max"))  # {'steel': 7800.0} in kg/m³
```

Use `ca.read_manifest("processed")["datasets"]` to preview stored summaries without opening Parquet. Use `run.datasets` and `run.summary()` after opening to explore verified histories.

Run `uv run python examples/multiple_histories.py` to [combine independent time grids](docs/examples/runnable.md#multiple-histories-and-discovery).

The [history](examples/history.py) and [CSV](examples/series.py) examples use
temporary directories and can run repeatedly. See [files and formats](docs/examples/files.md)
before replacing an existing run.

Run `uv run python examples/ale.py` to [inspect material and region connectivity](docs/examples/ale.md) using separate history and problem readers.

Preview a synthetic UCNS3D restart with `uv run python examples/ucns3d.py`.
The [reader schema](examples/ucns3d.toml) controls names, units and descriptions.

## Working with large files

> [!WARNING]
> End-to-end streaming is not supported. Validation, conversion and writing
> can require the retained history to fit in memory.

If a multi-TB source contains a small history of interest, select or reduce it in the external reader before
passing it to the adapter. Reopening a run loads all coordinates for
validation. Applying a schema and writing a run each materialise the full
history. See [memory use](docs/concepts.md#memory-use) and the
[streaming investigation](TODO.md#multi-tb-files).

## Documentation

- [Cookbook](docs/examples/cookbook.md), [changelog](CHANGELOG.md) and [MIT licence](LICENSE.md)
- [Quickstart](docs/quickstart.md) and [data contract](docs/concepts.md)
- [Reader adapters](docs/guides/readers.md) and [UCNS3D example and TOML schema](docs/examples/ucns3d.md)
- [Units, processing and plotting](docs/examples/runnable.md)
- [Development and test data](docs/guides/development.md)

Run `uv run --group docs mkdocs serve` to browse the examples and generated API
reference locally.

> [!WARNING]
> The test suite uses synthetic inputs. Real solver parity and multi-TB
> performance have not been verified.

Related projects in the Common Tools suite include
[common-models](https://github.com/ejb90/common-models) for geometry and
materials and [common-qa](https://github.com/ejb90/common-qa) for run
comparisons.

> [!NOTE]
> Direct export to common-qa is not supported.
