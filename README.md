<p align="center">
  <img src="docs/assets/logo.svg" width="72" height="72" alt="common-analysis logo">
</p>

# common-analysis

[![Tests and coverage](https://github.com/ejb90/common-analysis/actions/workflows/test.yml/badge.svg)](https://github.com/ejb90/common-analysis/actions/workflows/test.yml)
[![Documentation](https://github.com/ejb90/common-analysis/actions/workflows/pages.yml/badge.svg)](https://ejb90.github.io/common-analysis/)
[![License](https://img.shields.io/github/license/ejb90/common-analysis)](LICENSE.md)

common-analysis reads simulation histories through Python adapters, supports labelled selection and unit conversion, and saves runs in Parquet. Supply a parser for your solver output.

Part of the [Common Tools suite](https://ejb90.github.io/common-tools/).

## Quick start

From a checkout with Python 3.12+ and [uv](https://docs.astral.sh/uv/), run the synthetic example in a fresh directory name.

```sh
uv sync --locked
uv run --locked python main.py processed
uv run --locked common-analysis inspect processed
```

Reopen the run in Python.

```python
import common_analysis as ca

run = ca.open("processed")
density = run["material_history"]["density"].sel(material="steel")
print(ca.reduce_time(density, "max"))
```

The examples use synthetic inputs. End-to-end streaming is not supported, so retained histories must fit in memory.

## Documentation

[Read the documentation](https://ejb90.github.io/common-analysis/)

[Quickstart](https://ejb90.github.io/common-analysis/quickstart/) · [Examples](https://ejb90.github.io/common-analysis/examples/cookbook/) · [API](https://ejb90.github.io/common-analysis/reference/)

## Development

Run the documentation build and checks from the repository root.

```sh
uv run --locked --group docs --extra plot mkdocs build --strict
uv run --locked --group dev --extra plot pytest
```

## Contributing

See the [contributing guide](https://github.com/ejb90/common-tools/blob/main/CONTRIBUTING.md).

## Licence

[MIT licence](LICENSE.md).
