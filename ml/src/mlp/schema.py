"""The data contract for the raw electricity dataset.

Row order is the time axis: the dataset has 48 half-hour periods per day, in
sequence. The `date` column is NOT a reliable time key — in the published file
it jumps backwards at 5 points — so ordering is checked via the daily cycle of
`period` instead.
"""

import pandas as pd
import pandera.pandas as pa

PERIODS_PER_DAY = 48
NORMALIZED = ["date", "period", "nswprice", "nswdemand", "vicprice", "vicdemand", "transfer"]


def _daily_cycle_intact(df: pd.DataFrame) -> bool:
    """Every 48-row block is one day: period starts at 0 and strictly increases."""
    if len(df) % PERIODS_PER_DAY:
        return False
    blocks = df["period"].to_numpy().reshape(-1, PERIODS_PER_DAY)
    starts_at_zero = (blocks[:, 0] == 0).all()
    increasing = (blocks[:, 1:] > blocks[:, :-1]).all()
    return bool(starts_at_zero and increasing)


def build_schema(min_rows: int, min_up_fraction: float, max_up_fraction: float) -> pa.DataFrameSchema:
    columns = {c: pa.Column(float, pa.Check.in_range(0.0, 1.0), nullable=False) for c in NORMALIZED}
    columns["day"] = pa.Column(int, pa.Check.isin(range(1, 8)), nullable=False)
    columns["class"] = pa.Column(str, pa.Check.isin(["UP", "DOWN"]), nullable=False)
    return pa.DataFrameSchema(
        columns=columns,
        strict=True,  # no unexpected columns
        checks=[
            pa.Check(lambda df: len(df) >= min_rows, error=f"row count must be >= {min_rows}"),
            pa.Check(
                lambda df: min_up_fraction <= (df["class"] == "UP").mean() <= max_up_fraction,
                error=f"UP fraction must be within [{min_up_fraction}, {max_up_fraction}]",
            ),
            pa.Check(_daily_cycle_intact, error="row order broken: 48-period daily cycle not intact"),
        ],
    )
