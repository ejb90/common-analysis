# Runnable examples

Run these scripts from the checkout. Each uses a temporary directory and can run repeatedly. The synthetic tests execute the scripts and check their output.

## Material histories and units

`uv run python examples/history.py` reads five shuffled observations across two materials. It converts seconds to milliseconds and kg/m³ to g/cm³, writes a Parquet run and reopens it. The steel samples occur at 0, 100 and 350 ms. The first two-sample mean is null and the peak is **7.800 g/cm³**.

```python
--8<-- "examples/history.py"
```

### How a reader and schema work together

The adapter must report the actual source units, names and dtypes. Without a schema, nonblank labels pass through unchanged, including legacy `unknown` labels. With a schema, `read` calls `schema.apply(run, convert=...)` after adaptation. This materialises the selected history. Apply a schema once per history, before writing or selecting.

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

## Multiple histories and discovery

Suppose a solver writes density by material at 0, 0.1 and 0.35 seconds. It
also writes total energy at 0 and 250 milliseconds. Use two named histories
to keep both sets of observations exactly as recorded. They share run
metadata. Each history has its own time units, quantities and rows.

Run `uv run python examples/multiple_histories.py` from the checkout. The
script creates a temporary run, inspects it and removes it on exit.

```python
--8<-- "examples/multiple_histories.py"
```

Expected output

```text
material_history 5 [0.0, 0.35] s
global_history 2 [0.0, 250.0] ms
('material_history', 'global_history')
('air', 'steel')
(0.0, 0.1)
{None: 42.0}
```

The material history has five rows because air disappears after 0.1 seconds.
The energy maximum is 42 J. The key `None` indicates a time-only series.

### Where the observations go

```text
run/
├── manifest.json
├── metadata.json
├── material_history.parquet
└── global_history.parquet
```

Each name in `run.datasets` is a key under `datasets` in the manifest.
For example, `manifest["datasets"]["material_history"]["summary"]` contains

```json
{
  "n_observations": 5,
  "n_times": 3,
  "time_range": [0.0, 0.35],
  "n_quantities": 3,
  "n_materials": 2,
  "materials": ["air", "steel"],
  "materials_truncated": false
}
```

Look up the time unit in the same entry under `coordinates.time.units`.
Material summaries list the first 32 sorted IDs and flag truncation. Access
`history.materials` for the full tuple. Time-only histories omit material keys.
An empty history has zero observations, zero times and a null range.

### Convert one history independently

With `run` from the example above, apply a schema to the global series.
Only its time coordinate needs conversion. The original run stays unchanged.

```python
schema = ca.Schema("s", {"energy": ca.Variable("J", pa.float64(), "Energy")})
converted = schema.apply(run, dataset="global_history", convert=True)
assert converted["global_history"].times == (0.0, 0.25)
assert converted["material_history"].times == (0.0, 0.1, 0.35)
```

When a reader returns multiple histories, call `ca.read` without a schema
and then use `schema.apply(..., dataset=...)` for each history that needs it.
There is no implicit alignment or interpolation.
