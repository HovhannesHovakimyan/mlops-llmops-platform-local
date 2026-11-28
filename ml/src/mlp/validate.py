"""Stage `validate`: the quality gate. Writes a report; exits 1 if the contract fails."""

import json
import sys

import pandera.pandas as pa

from mlp.ingest import OUT as RAW
from mlp.io import ROOT, load_params, read_electricity_arff
from mlp.schema import build_schema

REPORT = ROOT / "reports" / "validation.json"


def main() -> int:
    schema = build_schema(**load_params()["validate"])
    df = read_electricity_arff(RAW)
    report = {"rows": len(df), "up_fraction": round(float((df["class"] == "UP").mean()), 4)}
    try:
        schema.validate(df, lazy=True)  # lazy: collect every failure, not just the first
        report.update(passed=True, failures=[])
    except pa.errors.SchemaErrors as err:
        cases = err.failure_cases
        failures = (
            cases.assign(column=cases["column"].astype("object").fillna("<dataframe>"))
            .groupby(["column", "check"])
            .size()
            .reset_index(name="count")
            .to_dict("records")
        )
        report.update(passed=False, failures=failures)
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(json.dumps(report, indent=2) + "\n")
    if not report["passed"]:
        print("validate: FAILED — data contract violated:", file=sys.stderr)
        for f in report["failures"]:
            print(f"  - column={f['column']} check={f['check']} count={f['count']}", file=sys.stderr)
        return 1
    print(f"validate: passed ({report['rows']} rows, UP fraction {report['up_fraction']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
