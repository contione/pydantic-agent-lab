"""Export the official SWE-bench Lite dataset to the JSONL subset mini-pup consumes.

Requires the `datasets` package (`uv pip install datasets`) since it downloads
`princeton-nlp/SWE-bench_Lite` from Hugging Face. Only the four fields used by
`agent_lab.evals.load_swebench_instances` are kept, so the file stays small and
the runner never needs the full dataset schema.

Usage:
    uv run python scripts/export_swe_bench_lite.py --out swe_bench_lite.jsonl
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

KEPT_FIELDS: tuple[str, ...] = ("instance_id", "repo", "base_commit", "problem_statement")


def main() -> None:
    parser = argparse.ArgumentParser(description="Export SWE-bench Lite to mini-pup JSONL.")
    parser.add_argument(
        "--dataset-name",
        default="princeton-nlp/SWE-bench_Lite",
        help="Hugging Face dataset id.",
    )
    parser.add_argument("--split", default="test", help="Dataset split (default: test).")
    parser.add_argument("--out", type=Path, default=Path("swe_bench_lite.jsonl"), help="Output JSONL.")
    args = parser.parse_args()

    from datasets import load_dataset  # lazily imported: only needed for exporting

    rows = load_dataset(args.dataset_name, split=args.split)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", encoding="utf-8") as sink:
        for row in rows:
            sink.write(json.dumps({field: row[field] for field in KEPT_FIELDS}) + "\n")
    print(f"Wrote {len(rows)} instances to {args.out}")


if __name__ == "__main__":
    main()
