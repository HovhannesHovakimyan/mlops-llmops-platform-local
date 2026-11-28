"""Shared I/O helpers."""

from pathlib import Path

import pandas as pd
import yaml
from scipy.io import arff

ROOT = Path(__file__).resolve().parents[2]  # the ml/ directory


def load_params() -> dict:
    with open(ROOT / "params.yaml") as f:
        return yaml.safe_load(f)


def read_electricity_arff(path: Path) -> pd.DataFrame:
    """Read the raw ARFF into the column types the data contract expects."""
    data, _meta = arff.loadarff(path)
    df = pd.DataFrame(data)
    for col in ("day", "class"):  # nominal ARFF attributes arrive as bytes
        df[col] = df[col].str.decode("utf-8")
    df["day"] = df["day"].astype("int64")
    df["class"] = df["class"].astype("str")
    return df
