"""Compare reductions with rational arithmetic independent of the implementation."""

import math
from fractions import Fraction
from statistics import mean

import numpy as np
import pyarrow as pa
import pyarrow.dataset as ds
import pytest

import common_analysis as ca

INTEGERS = [
    pa.int8(),
    pa.int16(),
    pa.int32(),
    pa.int64(),
    pa.uint8(),
    pa.uint16(),
    pa.uint32(),
    pa.uint64(),
]
FLOATS = [pa.float16(), pa.float32(), pa.float64()]


def series(dtype, values):
    table = pa.table(
        {"time": np.arange(len(values), dtype=float), "x": pa.array(values, type=dtype)}
    )
    return ca.TimeSeries(ds.dataset(table), "s", {"x": ca.Field("m")})


def reference(values):
    return float(mean(Fraction(x) for x in values))


@pytest.mark.parametrize("dtype", INTEGERS + FLOATS, ids=str)
def test_numeric_round_trip_and_operations(dtype, tmp_path):
    integer = dtype in INTEGERS
    info = (np.iinfo if integer else np.finfo)(dtype.to_pandas_dtype())
    low, high = map(int if integer else float, (info.min, info.max))
    values = [high, high, None, low, 1, 0]
    h = series(dtype, values)
    path = tmp_path / "run"
    ca.Run(h, {}).write(path)
    for q in [h["x"], ca.open(path).history["x"]]:
        assert q.dtype == dtype
        assert q.sel(time=slice(0, 5)).to_arrow()["x"].to_pylist() == values
        assert ca.reduce_time(q, "min") == {None: low}
        assert ca.reduce_time(q, "max") == {None: high}
        assert ca.reduce_time(q, "mean") == {None: reference([high, high, low, 1, 0])}
        selected = ca.between(q, high, high)["x"]
        assert selected.type == dtype
        assert selected.to_pylist() == [high, high]
        assert ca.between(q, low, high)["x"].to_pylist() == [high, high, low, 1, 0]
        rolling = ca.moving_average(q, 2)["x"]
        assert rolling.type == pa.float64()
        assert rolling.to_pylist() == [
            None,
            float(high),
            None,
            None,
            reference([low, 1]),
            0.5,
        ]
        assert q.to_arrow()["x"].to_pylist() == values


@pytest.mark.parametrize("dtype", INTEGERS, ids=str)
def test_integer_filters_and_nulls(dtype):
    q = series(dtype, [0, 1, 2, None])["x"]
    assert ca.between(q, -1e100, 1.9)["x"].to_pylist() == [0, 1]
    assert ca.between(q, 0.1, 0.9).num_rows == 0
    assert ca.between(q, 1.01, 10**100)["x"].to_pylist() == [2]
    assert ca.reduce_time(q.sel(time=3), "mean") == {None: None}


@pytest.mark.parametrize("dtype,base", [(pa.int64(), 2**53), (pa.uint64(), 2**63)])
def test_adjacent_large_integers(dtype, base):
    values = [base, base + 1, base + 2]
    q = series(dtype, values)["x"]
    assert ca.between(q, base + 1, base + 1)["x"].to_pylist() == [base + 1]
    assert ca.between(q, np.uint64(base + 1), np.uint64(base + 1))["x"].to_pylist() == [
        base + 1
    ]
    assert ca.between(q, 0, 10).num_rows == 0
    assert ca.reduce_time(q, "mean")[None] == reference(values)
    assert ca.moving_average(q, 2)["x"].to_pylist() == [
        None,
        reference(values[:2]),
        reference(values[1:]),
    ]


@pytest.mark.parametrize("dtype", FLOATS, ids=str)
def test_nonfinite_windows_recover(dtype, tmp_path):
    values = [None, math.nan, math.inf, -math.inf, 1.0, 2.0]
    ca.Run(series(dtype, values), {}).write(tmp_path / "run")
    q = ca.open(tmp_path / "run").history["x"]
    stored = q.to_arrow()["x"].to_pylist()
    assert stored[0] is None and math.isnan(stored[1])
    assert stored[2:] == values[2:]
    assert ca.between(q, -10, 10)["x"].to_pylist() == [1.0, 2.0]
    assert ca.reduce_time(q, "mean") == {None: 1.5}
    for op in ["min", "max", "mean"]:
        assert ca.reduce_time(q.sel(time=slice(None, 3)), op) == {None: None}
    assert ca.moving_average(q, 2)["x"].to_pylist() == [None] * 5 + [1.5]


@pytest.mark.parametrize(
    "values",
    [
        [1e308, 1e308],
        [1e16, 1.0, -1e16],
        [1e308, 1e308, -1e308, -1e308, 1.0],
        [math.ulp(0.0), math.ulp(0.0), 0.0],
        [1e308, 1.0, 2.0, 3.0, 4.0],
    ],
)
def test_strict_means(values):
    q = series(pa.float64(), values)["x"]
    assert ca.reduce_time(q, "mean")[None] == reference(values)
    for width in range(1, len(values) + 1):
        assert ca.moving_average(q, width)["x"].to_pylist() == [
            None if i < width else reference(values[i - width : i])
            for i in range(1, len(values) + 1)
        ]


def test_integer_bounds_on_floats():
    a = 2**53
    q = series(pa.float64(), [float(a), float(a + 2), float(a + 4)])["x"]
    assert ca.between(q, a + 1, a + 3)["x"].to_pylist() == [float(a + 2)]
    with pytest.raises(ca.NumericalError):
        ca.between(q, 0, 10**400)


def test_cancellation_across_batches():
    values = [2**63 - 1] + [0] * 8191 + [-(2**63), 2]
    q = series(pa.int64(), values)["x"]
    assert ca.reduce_time(q, "mean") == {None: 1 / len(values)}
    assert ca.moving_average(q, 8193)["x"][-2:].to_pylist() == [
        -1 / 8193,
        (2 - 2**63) / 8193,
    ]


@pytest.mark.parametrize(
    "dtype,value", [(pa.uint64(), 2**63 + 1), (pa.float64(), 1e308)]
)
def test_unsafe_unit_conversion(dtype, value):
    run = ca.Run(series(dtype, [value]), {})
    schema = ca.Schema("s", {"x": ca.Variable("mm", pa.float64(), "Distance")})
    with pytest.raises(ca.NumericalError, match="conversion") as error:
        schema.apply(run, convert=True)
    assert isinstance(error.value, ca.AnalysisError)
    assert isinstance(error.value, ArithmeticError)
    assert error.value.__cause__ is not None


@pytest.mark.parametrize("dtype", FLOATS, ids=str)
def test_subnormals_and_fractional_bounds(dtype):
    tiny = float(np.finfo(dtype.to_pandas_dtype()).smallest_subnormal)
    q = series(dtype, [tiny, 0.0, -tiny, 0.5, 1.0])["x"]
    assert ca.reduce_time(q.sel(time=0), "mean") == {None: tiny}
    assert ca.moving_average(q, 1)["x"].to_pylist() == [tiny, 0.0, -tiny, 0.5, 1.0]
    assert ca.between(q, math.nextafter(0.5, 1.0), 1.0)["x"].to_pylist() == [1.0]


def test_shuffled_materials_and_independent_windows():
    table = pa.table(
        {
            "material": ["b", "a", "b", "a", "a"],
            "time": [1.0, 2.0, 0.0, 0.0, 1.0],
            "x": [1e308, -1e16, 1e308, 1e16, 1.0],
        }
    )
    q = ca.Dataset(ds.dataset(table), "s", {"x": ca.Field("m")})["x"]
    assert ca.reduce_time(q, "mean") == {"a": 1 / 3, "b": 1e308}
    assert ca.moving_average(q, 3)["x"].to_pylist() == [None, None, 1 / 3, None, None]


@pytest.mark.parametrize("dtype", FLOATS, ids=str)
def test_mixed_exponents_against_rationals(dtype):
    rng = np.random.default_rng(504)
    info = np.finfo(dtype.to_pandas_dtype())
    samples = np.ldexp(
        rng.uniform(-1, 1, 80), rng.integers(info.minexp, info.maxexp, 80)
    )
    values = samples.astype(dtype.to_pandas_dtype()).tolist()
    q = series(dtype, values)["x"]
    assert ca.reduce_time(q, "mean")[None] == reference(values)
    for width in (2, 7, 33):
        assert ca.moving_average(q, width)["x"].to_pylist()[width - 1 :] == [
            reference(values[i - width : i]) for i in range(width, len(values) + 1)
        ]
