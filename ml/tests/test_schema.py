"""Unit tests for the data contract, on small synthetic data (no network, no S3)."""

import numpy as np
import pandas as pd
import pandera.pandas as pa
import pytest

from mlp.schema import NORMALIZED, PERIODS_PER_DAY, build_schema

SCHEMA = build_schema(min_rows=PERIODS_PER_DAY * 2, min_up_fraction=0.3, max_up_fraction=0.7)


@pytest.fixture
def valid() -> pd.DataFrame:
    days = 3
    n = PERIODS_PER_DAY * days
    rng = np.random.default_rng(0)
    df = pd.DataFrame({c: rng.uniform(0, 1, n) for c in NORMALIZED})
    df["date"] = np.repeat(np.linspace(0, 1, days), PERIODS_PER_DAY)
    df["period"] = np.tile(np.linspace(0, 1, PERIODS_PER_DAY), days)
    df["day"] = np.repeat(np.arange(1, days + 1), PERIODS_PER_DAY).astype("int64")
    df["class"] = np.where(np.arange(n) % 2 == 0, "UP", "DOWN")
    df["class"] = df["class"].astype("str")
    return df


def test_valid_data_passes(valid):
    SCHEMA.validate(valid, lazy=True)


@pytest.mark.parametrize(
    "mutate",
    [
        pytest.param(lambda d: d.assign(nswprice=d["nswprice"].mask(d.index == 5, 1.5)), id="out-of-range"),
        pytest.param(lambda d: d.assign(vicdemand=d["vicdemand"].mask(d.index == 7, np.nan)), id="null"),
        pytest.param(lambda d: d.assign(day=d["day"].mask(d.index == 0, 9)), id="bad-day"),
        pytest.param(lambda d: d.assign(**{"class": d["class"].mask(d.index == 3, "FLAT")}), id="bad-class"),
        pytest.param(lambda d: d.assign(**{"class": "DOWN"}), id="class-imbalance"),
        pytest.param(lambda d: d.drop(columns=["transfer"]), id="missing-column"),
        pytest.param(lambda d: d.assign(extra=0.0), id="extra-column"),
        pytest.param(lambda d: d.sample(frac=1, random_state=1), id="rows-shuffled"),
        pytest.param(lambda d: d.drop(index=10), id="row-dropped"),
        pytest.param(lambda d: d.iloc[:PERIODS_PER_DAY], id="too-few-rows"),
    ],
)
def test_contract_violations_fail(valid, mutate):
    with pytest.raises(pa.errors.SchemaErrors):
        SCHEMA.validate(mutate(valid), lazy=True)
