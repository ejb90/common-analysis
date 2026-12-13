"""Eager operations on one selected quantity at a time."""

from __future__ import annotations

from collections.abc import Iterator
from math import isfinite
from typing import TYPE_CHECKING, Literal

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc

from .errors import ValidationError
from .model import Quantity, TimeSeriesQuantity

if TYPE_CHECKING:
    from matplotlib.axes import Axes

type Series = Quantity | TimeSeriesQuantity


def _groups(q: Series) -> Iterator[tuple[str | None, pa.Table]]:
    table = q.to_arrow()
    if isinstance(q, TimeSeriesQuantity):
        if table.num_rows:
            yield None, table.sort_by("time")
        return
    table = table.sort_by([("material", "ascending"), ("time", "ascending")])
    offset = 0
    runs = pc.run_end_encode(  # ty: ignore[missing-attribute] -- absent from Arrow stubs
        table["material"].combine_chunks(), run_end_type=pa.int64()
    )
    for material, end in zip(
        runs.values.to_pylist(), runs.run_ends.to_pylist(), strict=True
    ):
        yield material, table.slice(offset, end - offset)
        offset = end


def reduce_time(
    q: Series, operation: Literal["min", "max", "mean"]
) -> dict[str | None, float | int | None]:
    """Reduce finite observations in stored units, keyed by material or None."""
    if operation not in ("min", "max", "mean"):
        raise ValidationError(f"Unsupported reduction {operation!r}")
    result = {}
    for key, group in _groups(q):
        values = group[q.name]
        finite = values.filter(pc.is_finite(values))
        result[key] = pc.call_function(operation, [finite]).as_py()
    return result


def between(q: Series, low: float, high: float) -> pa.Table:
    """Select an inclusive value range in stored units, retaining input order."""
    if not isfinite(low) or not isfinite(high) or low > high:
        raise ValidationError("Expected finite ordered bounds")
    table = q.to_arrow()
    values = pc.field(q.name)
    return table.filter((values >= low) & (values <= high))


def moving_average(q: Series, window: int) -> pa.Table:
    """Trailing sample mean. Incomplete or non-finite windows yield null."""
    if type(window) is not int or window < 1:
        raise ValidationError("Expected a positive integer window")
    tables = []
    for _, group in _groups(q):
        values = group[q.name].cast(pa.float64()).to_numpy()
        means = np.full(len(values), np.nan)
        if window <= len(values):
            # A view avoids allocating an observations-by-window array.
            samples = np.where(np.isfinite(values), values, np.nan)
            windows = np.lib.stride_tricks.sliding_window_view(samples, window)
            means[window - 1 :] = windows.mean(axis=1)
        column = pa.array(means, mask=np.isnan(means))
        tables.append(
            group.set_column(group.schema.get_field_index(q.name), q.name, column)
        )
    if tables:
        return pa.concat_tables(tables).replace_schema_metadata(None)
    table = q.to_arrow().replace_schema_metadata(None)
    return table.set_column(
        table.schema.get_field_index(q.name), q.name, pa.array([], type=pa.float64())
    )


def plot(q: Series, *, ax: Axes | None = None) -> Axes:
    """Draw observed samples on a Matplotlib axes without joining across gaps."""
    if ax is None:
        try:
            from matplotlib import pyplot as plt
        except ModuleNotFoundError as exc:
            if exc.name != "matplotlib":
                raise
            raise ModuleNotFoundError(
                'Plotting requires Matplotlib; install "common-analysis[plot]".'
            ) from exc

        _, ax = plt.subplots()
    for key, group in _groups(q):
        ax.scatter(group["time"].to_numpy(), group[q.name].to_numpy(), label=key)
    ax.set_xlabel(f"Time ({q.time_units})")
    ax.set_ylabel(f"{q.display_name or q.name} ({q.units})")
    if isinstance(q, Quantity) and ax.get_legend_handles_labels()[0]:
        ax.legend()
    return ax
