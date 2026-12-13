# ALE material and region connectivity

A material can span several regions, and a region can contain several materials.
Give each a stable string ID and store one **(region ID, material ID)** pair
per declared link. Region and material IDs have separate namespaces.

Run the [complete example](https://github.com/ejb90/common-analysis/blob/main/examples/ale.py)
with `uv run python examples/ale.py`. It creates temporary CSV files, reads
them, saves the run and reopens it. All data are synthetic.

| Region | Material | Declared | Mass at 0 s | Mass at 1 s |
| --- | --- | --- | ---: | ---: |
| 10 Inlet | 1 Air | Yes | 3 kg | 2 kg |
| 10 Inlet | 2 Water | Yes | 5 kg | No row |
| 20 Outlet | 1 Air | Yes | 0 kg | 1 kg |

There is no outlet–water link or observation. The reader never fills the
Cartesian product. Keep three questions separate.

* **What does the problem declare?** Read the static links from the problem file.
  If they describe initial conditions, interpret them only at that point.
  Leave them empty when unavailable. A later observation can introduce a new pair.
* **What did the solver report?** Query a particular history at a particular
  time. A row counts even when its measurement is zero or null. Absent rows
  tell you nothing about the measurement unless the solver guarantees otherwise.
* **Where was material present?** Use a documented occupancy flag or an
  appropriate measurement and threshold. In this example, positive mass is
  evidence of presence. At 0 s air has a row at the outlet but zero mass.
  If the solver writes volume fractions, keep them as a separate quantity
  and choose a tolerance appropriate to that output.

## Read the two sources

The example's `read_mass` reads the history CSV with string IDs and calls
`ca.read_history(ds.dataset(table), schema_path)`. Its reusable
`examples/ale.toml` declares the columns, dtypes and units.

```toml
--8<-- "examples/ale.toml"
```

Time must be float64. Each remaining coordinate is a string. Every full key
must be unique. The declaration assigns units without converting values or
checking the physical interpretation. Use `ca.Schema.apply` for conversion.

The second reader, `read_problem`, reads materials, regions and links. For
these files its return value is equivalent to

```python
import common_analysis as ca

problem = ca.Catalogue(
    materials=[
        ca.Entity("1", "GAS", properties={"density_kg_m3": 1.2}),
        ca.Entity("2", "Water", properties={"density_kg_m3": 998.0}),
    ],
    regions=[ca.Entity("10", "Inlet"), ca.Entity("20", "R20")],
    connections=[("10", "1"), ("10", "2"), ("20", "1")],
)
```

Keep case-specific edits in a separate file such as `examples/problem.toml`.

```toml
--8<-- "examples/problem.toml"
```

Each reader receives the same directory. Readers can return a `Run` or
`Catalogue`. The combined result needs at least one history. Duplicate
dataset names, conflicting definitions and links to unknown IDs raise errors.
Observed IDs without definitions get an ID-only entry.

```python
run = ca.read(
    folder, readers=[read_mass, read_problem], overrides="examples/problem.toml"
)
assert run.materials["1"].source_name == "GAS"
assert run.materials["1"].label == "Air"
assert run.materials["1"].properties["density_kg_m3"] == 1.2
```

## Query in both directions

```python
assert run.regions_for("Air") == ("10", "20")
assert run.materials_in("Inlet") == ("1", "2")
assert run.connections == (("10", "1"), ("10", "2"), ("20", "1"))

history = run["mass_history"]
assert history.connections(time=1.0) == (("10", "1"), ("20", "1"))
mass = history["mass"]
outlet_air = mass.sel(region="Outlet", material="Air")
assert outlet_air.to_arrow()["mass"].to_pylist() == [0.0, 1.0]
assert ca.reduce_time(mass, "mean") == {
    ("10", "1"): 2.5,
    ("10", "2"): 5.0,
    ("20", "1"): 0.5,
}
```

Use `history.connections()` for all recorded pairs, or pass a time slice
for an inclusive interval. IDs take precedence over names. Ambiguous names
require an ID. Selections return the original IDs. Reductions and moving
windows group by every non-time dimension in declaration order.

For a breakdown by **positive recorded mass** at 0 s, filter the measurement
explicitly. This example assumes finite nonnegative masses in kg.

```python
rows = mass.sel(time=0.0).to_arrow().to_pylist()
positive = {
    (row["region"], row["material"])
    for row in rows
    if row["mass"] is not None and row["mass"] > 0
}
assert positive == {("10", "1"), ("10", "2")}
assert ("20", "1") in history.connections(time=0.0)
```

## Change properties deliberately

For presentation changes use `run.with_overrides("examples/problem.toml")`.
Changing physical properties requires explicit permission. For example,
save this correction as `correction.toml`.

```toml
[materials."1".properties]
density_kg_m3 = 1.25
```

```python
edited = run.with_overrides("correction.toml", allow_property_overrides=True)
assert edited.materials["1"].source_properties["density_kg_m3"] == 1.2
assert edited.materials["1"].properties["density_kg_m3"] == 1.25
```

Properties are scalar metadata. Changes leave all history samples untouched.
Use a history for time-varying properties. The saved [entities file](files.md#parquet)
preserves the original properties, labels and links.
