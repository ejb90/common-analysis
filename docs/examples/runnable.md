# Runnable examples

Run these scripts from the checkout. Each uses a temporary directory and can run repeatedly. The synthetic tests execute both files and check their output.

## Material histories and units

`uv run python examples/history.py` reads five shuffled observations across two materials. It converts seconds to milliseconds and kg/m³ to g/cm³, writes a Parquet run and reopens it. The steel samples occur at 0, 100 and 350 ms. The first two-sample mean is null and the peak is **7.800 g/cm³**.

```python
--8<-- "examples/history.py"
```

### How a reader and schema work together

The adapter must report the actual source units, names and dtypes. Without a schema, nonblank labels pass through unchanged, including legacy `unknown` labels. With a schema, `read` calls `schema.apply(run, convert=...)` after adaptation. This materialises one complete run. Apply a schema once, before writing or selecting.

- Supply every stored name as a mapping key. Each must match exactly one source column by name or alias. Conflicting aliases, extra columns and missing quantities raise errors. Use separate schemas when the same source name has different meanings in different codes.
- Pint checks both sides against a shared default registry. Time must have time dimensions. Use `1` for dimensionless quantities. Unknown units and incompatible dimensions fail. For simulation-specific scales, establish their physical meaning in the adapter, record the original definition in run metadata and present standard units. The framework never guesses a scale or loads registry definitions from data.
- Equivalent spellings preserve values and dtypes. Scale and offset changes require `convert=True` and produce float64 values. NumPy operates on whole columns and Arrow restores the null mask. Specify the exact resulting Arrow type. Check the solver's time precision before selecting by exact converted labels.
- The schema supplies printable names and descriptions. The manifest stores the resolved mapping, including source names and units and the source time unit. Read these from `history.quantities["rho"].source_name`, `source_units` on the same field and `history.source_time_units`. Only the alias actually matched is stored.

### Processing and plotting

All operations take one selected quantity in its stored units. Check coordinate keys and units explicitly before combining separate selections.

!!! warning "Processing scope"
    Operations do not join histories, interpolate or invent rows. Means and moving averages weight observations equally, rather than weighting by elapsed time.

- `between(q, low, high)` returns an Arrow table in input order. Both bounds are inclusive. Nulls and non-finite values fall outside finite bounds.
- `reduce_time(q, "mean")` accepts `min`, `mean` and `max`. Each material has its own result. A time-only series uses the key `None`. The mean weights samples equally. Groups with no finite values return `None`. Empty selections return an empty dictionary.
- `moving_average(q, 2)` returns an Arrow table sorted by material then time. Each trailing window counts observations regardless of elapsed time. Partial windows and windows containing nulls, NaNs or infinities return null. The result uses float64 in the original units.
- `plot(q)` marks individual samples and returns a Matplotlib axes. Run `uv run --extra plot python` and paste the following standalone example. It saves the observations in the original units.

```python
import common_analysis as ca
from common_analysis import synthetic

reader = ca.LegacyReader(synthetic.parse, synthetic.adapt)
run = ca.read("unused", reader=reader)
steel = run["material_history"]["density"].sel(material="steel")
ax = ca.plot(steel)
ax.figure.savefig("density.png")
```

## Time-only CSV adapter

`uv run python examples/series.py` creates a two-row CSV, adapts it to a time series and selects step 2. Expect `{'time': [0.2], 'step': [2]}`.

```python
--8<-- "examples/series.py"
```
