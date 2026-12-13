"""Eager operations on one selected quantity at a time."""

from __future__ import annotations

from collections import deque
from collections.abc import Iterator
from math import ceil, floor, inf, isfinite, nextafter
from typing import TYPE_CHECKING, Literal

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc

from .errors import NumericalError, ValidationError
from .model import Quantity, TimeSeriesQuantity

if TYPE_CHECKING:
    from matplotlib.axes import Axes

type Series = Quantity | TimeSeriesQuantity


def _groups(
    q: Series, *, chronological: bool = True
) -> Iterator[tuple[str | None, pa.Table]]:
    table = q.to_arrow()
    if isinstance(q, TimeSeriesQuantity):
        if table.num_rows:
            yield None, table.sort_by("time") if chronological else table
        return
    if chronological:
        table = table.sort_by([("material", "ascending"), ("time", "ascending")])
    else:
        table = table.sort_by("material")
    offset = 0
    runs = pc.run_end_encode(  # ty: ignore[missing-attribute] -- absent from Arrow stubs
        table["material"].combine_chunks(), run_end_type=pa.int64()
    )
    for material, end in zip(
        runs.values.to_pylist(), runs.run_ends.to_pylist(), strict=True
    ):
        yield material, table.slice(offset, end - offset)
        offset = end


_BATCH_SIZE = 8192


def _terms(values: pa.ChunkedArray, shift: int) -> Iterator[int | None]:
    """Express each finite sample as an exact integer multiple of 2**-shift."""
    # Bound the temporary Python objects even for a single large Arrow chunk.
    for start in range(0, len(values), _BATCH_SIZE):
        batch = values.slice(start, _BATCH_SIZE).to_pylist()
        if not shift:
            yield from batch
            continue
        for value in batch:
            if value is None or not isfinite(value):
                yield None
            else:
                numerator, denominator = value.as_integer_ratio()
                yield numerator << (shift - (denominator.bit_length() - 1))


def _shift(dtype: pa.DataType) -> int:
    # Exponents of the smallest positive subnormal for each IEEE format.
    if pa.types.is_integer(dtype):
        return 0
    return {16: 24, 32: 149, 64: 1074}[dtype.bit_width]


def _mean(total: int, denominator: int) -> float:
    # Python integer division rounds only the final quotient to binary64.
    try:
        result = total / denominator
    except OverflowError as exc:
        raise NumericalError("Mean exceeds the float64 range") from exc
    if not isfinite(result):
        raise NumericalError("Non-finite mean from finite samples")
    return result


def _rolling(values: pa.ChunkedArray, window: int) -> pa.Array:
    if window > len(values):
        return pa.nulls(len(values), type=pa.float64())
    shift = _shift(values.type)
    denominator = window << shift
    # Cache short windows. For wide windows a second cursor over the same
    # Arrow buffers avoids retaining a large deque of arbitrary-size integers.
    outgoing = _terms(values, shift) if window > _BATCH_SIZE else None
    recent: deque[int | None] = deque()
    means = np.full(len(values), np.nan)
    total = missing = 0
    for i, term in enumerate(_terms(values, shift)):
        if i >= window:
            previous = recent.popleft() if outgoing is None else next(outgoing)
            if previous is None:
                missing -= 1
            else:
                total -= previous
        if outgoing is None:
            recent.append(term)
        if term is None:
            missing += 1
        else:
            total += term
        if i >= window - 1 and not missing:
            means[i] = _mean(total, denominator)
    return pa.array(means, mask=np.isnan(means))


def reduce_time(
    q: Series, operation: Literal["min", "max", "mean"]
) -> dict[str | None, float | int | None]:
    """Reduce finite samples by material or None. Means round once to float64."""
    if operation not in ("min", "max", "mean"):
        raise ValidationError(f"Unsupported reduction {operation!r}")
    result = {}
    for key, group in _groups(q, chronological=False):
        values = group[q.name]
        if operation == "mean":
            shift = _shift(values.type)
            total = count = 0
            for term in _terms(values, shift):
                if term is not None:
                    total += term
                    count += 1
            result[key] = _mean(total, count << shift) if count else None
        else:
            if values.type == pa.float16():
                values = values.cast(pa.float32())
            finite = values.filter(pc.is_finite(values))
            result[key] = pc.call_function(operation, [finite]).as_py()
    return result


def between(q: Series, low: float, high: float) -> pa.Table:
    """Select an inclusive value range in stored units, retaining input order."""
    if isinstance(low, np.integer):
        low = int(low)
    if isinstance(high, np.integer):
        high = int(high)
    if (
        any(not isinstance(x, int) and not isfinite(x) for x in (low, high))
        or low > high
    ):
        raise ValidationError("Expected finite ordered bounds")
    table = q.to_arrow()
    values = pc.field(q.name)
    if pa.types.is_integer(q.dtype):
        # Round bounds inward and compare in the original integer type. A
        # signed literal must never coerce uint64 data to int64 or float64.
        limits = np.iinfo(str(q.dtype))
        lower = max(ceil(low), int(limits.min))
        upper = min(floor(high), int(limits.max))
        if lower > upper:
            return table.slice(0, 0)
        lo = pa.scalar(lower, type=q.dtype)
        hi = pa.scalar(upper, type=q.dtype)
    else:
        values = values.cast(pa.float64())
        try:
            a, b = float(low), float(high)
        except OverflowError as exc:
            raise NumericalError("Range bound exceeds float64") from exc
        # An integer bound may lie between adjacent representable doubles.
        lo = pa.scalar(nextafter(a, inf) if a < low else a)
        hi = pa.scalar(nextafter(b, -inf) if b > high else b)
    return table.filter((values >= lo) & (values <= hi))


def moving_average(q: Series, window: int) -> pa.Table:
    """Trailing float64 mean. Incomplete or non-finite windows yield null."""
    if type(window) is not int or window < 1:
        raise ValidationError("Expected a positive integer window")
    tables = []
    for _, group in _groups(q):
        column = _rolling(group[q.name], window)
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
