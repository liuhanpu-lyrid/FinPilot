"""Write reproducible demo CSV files.

Use --as-of for a fixed date. Omit it to use the current Asia/Hong_Kong date.
"""

import argparse
import sys
from datetime import date
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_ROOT))

from app.core.clock import Clock  # noqa: E402
from app.imports.demo import DEMO_SEED, build_demo_rows, build_dirty_csv, rows_to_csv  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--as-of", dest="as_of", default=None)
    parser.add_argument("--seed", type=int, default=DEMO_SEED)
    parser.add_argument("--output", default=str(BACKEND_ROOT / "data" / "demo_transactions.csv"))
    args = parser.parse_args()
    as_of = date.fromisoformat(args.as_of) if args.as_of else Clock().today_hk()
    output = Path(args.output)
    output.write_bytes(rows_to_csv(build_demo_rows(as_of, args.seed)))
    dirty = output.with_name("demo_transactions_dirty.csv")
    dirty.write_bytes(build_dirty_csv())
    print(f"wrote {output} as_of={as_of.isoformat()} seed={args.seed}")


if __name__ == "__main__":
    main()
