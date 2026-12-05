"""Run the synthetic two-close moving-average infrastructure check."""

import argparse
import csv
import hashlib
import io
import json
import subprocess
import sys
from pathlib import Path


def simulate(closes):
    rows = []
    signal = 0
    equity = 1.0
    for day, close in enumerate(closes, start=1):
        previous = closes[day - 2] if day > 1 else close
        average = (previous + close) / 2 if day > 1 else None
        exposure = signal
        net_return = exposure * (close / previous - 1)
        signal = int(average is not None and close > average)
        equity *= 1 + net_return
        rows.append(
            {
                "day": day,
                "close": close,
                "average": average,
                "signal": signal,
                "exposure": exposure,
                "return": net_return,
                "equity": equity,
            }
        )
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    root = Path(__file__).resolve().parents[1]
    source = args.input.read_bytes()
    digest = hashlib.sha256(source).hexdigest()
    expected = args.input.with_name("SHA256SUMS").read_text().split()[0]
    baseline_digest = (root / "schemas/synthetic-v1.SHA256SUMS").read_text().split()[0]
    if digest != expected or digest != baseline_digest:
        parser.error("dataset checksum mismatch")
    records = list(csv.DictReader(io.StringIO(source.decode("utf-8"))))
    if [row["day"] for row in records] != ["1", "2", "3", "4", "5", "6"]:
        parser.error("expected six sequential synthetic days")
    result = {
        "schema_version": 1,
        "dataset_version": "synthetic-v1",
        "input_sha256": digest,
        "lock_sha256": hashlib.sha256((root / "uv.lock").read_bytes()).hexdigest(),
        "commit": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=root, text=True
        ).strip(),
        "python_version": ".".join(map(str, sys.version_info[:3])),
        "rows": simulate([int(row["close"]) for row in records]),
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    temporary = args.output.with_suffix(".tmp")
    temporary.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
    temporary.replace(args.output)


if __name__ == "__main__":
    main()
