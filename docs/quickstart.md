# Quickstart

From a checkout, install Python 3.14 and [uv](https://docs.astral.sh/uv/), then run:

```sh
uv sync --locked
uv run python main.py processed
```

Choose a fresh destination or [explicitly replace a processed run](examples/files.md#replacing-a-processed-run). The example reads fictional, shuffled data, saves it and checks the reopened selection. Steel density in chronological order is 7800, 7799 and 7797.125 kg/m³ at 0, 0.1 and 0.35 s.

```python
import common_analysis
from common_analysis import synthetic

reader = common_analysis.LegacyReader(parser=synthetic.parse, adapter=synthetic.adapt)
run = common_analysis.read(
    "unused", reader=reader
)  # the synthetic parser ignores the path
run.write("another-run")

history = common_analysis.open("another-run")["material_history"]
rho = history["density"].sel(material="steel", time=slice(0.1, 0.35))
print(rho.units, rho.dtype)
print(rho.to_arrow().sort_by("time"))
```

Selections intersect and time slices include both endpoints. Results retain input order; sort explicitly when needed. `to_arrow()` executes the selected scan. Continue with [material histories](examples/histories.md) or [your own parser](guides/readers.md).
