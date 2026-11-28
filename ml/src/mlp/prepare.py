"""Stage `prepare`: time-ordered split into train / holdout / stream Parquet files."""

import sys

from mlp.ingest import OUT as RAW
from mlp.io import ROOT, load_params, read_electricity_arff
from mlp.schema import PERIODS_PER_DAY

OUT_DIR = ROOT / "data" / "prepared"


def main() -> int:
    p = load_params()["prepare"]
    df = read_electricity_arff(RAW)
    df.insert(0, "t", range(len(df)))  # explicit time index = row order
    df["target"] = (df.pop("class") == "UP").astype("int8")

    # Split on whole days so no day is cut in half.
    days = len(df) // PERIODS_PER_DAY
    train_end = int(days * p["train_fraction"]) * PERIODS_PER_DAY
    holdout_end = train_end + int(days * p["holdout_fraction"]) * PERIODS_PER_DAY
    splits = {
        "train": df.iloc[:train_end],
        "holdout": df.iloc[train_end:holdout_end],
        "stream": df.iloc[holdout_end:].assign(
            batch=lambda s: ((s["t"] - holdout_end) // p["batch_rows"]).astype("int32")
        ),
    }
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for name, part in splits.items():
        part.to_parquet(OUT_DIR / f"{name}.parquet", index=False)
        print(f"prepare: {name:8s} rows={len(part):6d} t=[{part['t'].min()}, {part['t'].max()}]")
    return 0


if __name__ == "__main__":
    sys.exit(main())
