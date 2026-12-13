# Quickstart

!!! warning "Raw simulation input"
    No solver parsers are included. To process your own output, provide a [reader and adapter](guides/readers.md).

## Create a synthetic run

From a checkout with Python 3.12 or newer and [uv](https://docs.astral.sh/uv/), choose a fresh destination and run these commands.

```sh
uv sync --locked
uv run python main.py processed
```

The script reads shuffled observations of steel and air, writes `processed/` and checks the reopened steel selection. It prints steel density in time order.

| Time (s) | Density (kg/m³) |
| ---: | ---: |
| 0 | 7800 |
| 0.1 | 7799 |
| 0.35 | 7797.125 |

For a repeat run, choose another directory or [explicitly replace the processed run](examples/files.md#replacing-a-processed-run).

## Inspect the saved history

Start `uv run python` from the same directory. The processed run contains everything needed to read the history.

```python
import common_analysis as ca

history = ca.open("processed")["material_history"]
density = history["density"].sel(material="steel", time=slice(0.1, 0.35))
print(density.to_arrow().sort_by("time").to_pydict())
print(ca.reduce_time(density, "max"))  # {'steel': 7799.0}
```

Both endpoints are included. The maximum comes from the two selected observations. The earlier value of 7800 kg/m³ falls outside the window.

Next, [inspect saved summaries](examples/cookbook.md), [combine two histories](examples/runnable.md#multiple-histories-and-discovery), [build a history from columns](examples/histories.md), [try unit conversion and plotting](examples/runnable.md) or [connect your own parser](guides/readers.md). For large inputs, check [memory use](concepts.md#memory-use) first.
