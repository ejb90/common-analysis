# common-analysis

Read simulation histories through a Python adapter, select observations by time
or material, and save a Parquet run that you can reopen without the original
parser. Each run contains one material history or one time-only series.

## Try it

From a checkout with Python 3.14 and [uv](https://docs.astral.sh/uv/), run the
synthetic example in a fresh directory.

```sh
uv sync --locked
uv run python main.py processed
```

The example writes `processed/` and checks the reopened steel density against
the original selection. To inspect the saved run in Python, use the same
environment.

```python
import common_analysis as ca

run = ca.open("processed")
density = run["material_history"]["density"].sel(material="steel")
print(density.to_arrow().sort_by("time").to_pydict())
print(ca.reduce_time(density, "max"))  # {'steel': 7800.0} in kg/m³
```

The [history](examples/history.py) and [CSV](examples/series.py) examples use
temporary directories and can run repeatedly. See [files and formats](docs/examples/files.md)
before replacing an existing run.

## Working with large files

There is no end-to-end streaming API yet. If a multi-TB source contains a
small history of interest, select or reduce it in the external reader before
passing it to the adapter. Reopening a run loads all coordinates for
validation. Applying a schema and writing a run each materialise the full
history. See [memory use](docs/concepts.md#memory-use) and the
[streaming investigation](TODO.md#multi-tb-files).

## Documentation

- [Quickstart](docs/quickstart.md) and [data contract](docs/concepts.md)
- [Reader adapters](docs/guides/readers.md) and [UCNS3D integration example](docs/guides/ucns3d.md)
- [Units, processing and plotting](docs/examples/runnable.md)
- [Development and test data](docs/guides/development.md)

Run `uv run --group docs mkdocs serve` to browse the examples and generated API
reference locally. The test suite uses synthetic inputs. Real solver parity
and multi-TB performance still need verification.

Related projects in the Common Tools suite include
[common-models](https://github.com/ejb90/common-models) for geometry and
materials and [common-qa](https://github.com/ejb90/common-qa) for run
comparisons. Direct QA export remains on the [roadmap](hydro-analysis/docs/roadmap.md).
