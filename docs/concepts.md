# Concepts and data contract

## Runs, datasets and quantities

For time alone use `run["time_series"]`, a `TimeSeries` with unique finite float64 times. For material histories a `Run` combines scalar simulation metadata with one `Dataset`, accessed as `run["material_history"]`. The dataset groups numeric quantities on the same observed `(time, material)` keys. A `Field` supplies each quantity's units and description. A `Quantity` carries those labels, its Arrow dtype and dimensions, and a selection; `to_arrow()` returns time, material and the chosen value column.

## Coordinates and missing data

Time must be finite, non-null Arrow `float64`; material must be a nonblank Arrow string. Each pair must be unique, including signed zero. Repeated keys, such as a restart at the same time, are rejected; split segments into separate runs. Rows need not be sorted, and materials need not occur at every time. An absent row, a null value, NaN and zero are distinct. Do not manufacture rows or fill missing values without a domain-specific decision.

Every quantity column must align with the exact same observed keys. Equal lengths alone do not prove this: verify source associations before building the table. Different sampling grids cannot currently be represented as separate datasets in one run; do not zip them by position. Store compatible subsets separately until the model supports them.

## Units and metadata

Units are required nonblank strings, including time units. For dimensional validation and explicit conversions, pass a [schema](examples/runnable.md) to the reader. Descriptions are text. Metadata keys are nonblank strings and values are JSON scalars (`str`, `int`, finite `float`, `bool`, or `None`); nested structures are unsupported.

## Execution and storage

The injected parser loads the entire input. Constructing a dataset scans its coordinate columns to validate them; reopening does so too. Quantity selections build Arrow filters and project columns when scanned. Writing materialises the complete table and stages it alongside the destination before rename. [Processing](examples/runnable.md#processing-and-plotting) is eager. Interpolation and QA export remain future work. See [files](examples/files.md) for the storage contract.
