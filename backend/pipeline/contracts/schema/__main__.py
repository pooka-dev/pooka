"""Check or regenerate the contract JSON Schema snapshots.

python -m pipeline.contracts.schema            # exit 1 when a snapshot differs
python -m pipeline.contracts.schema --write    # rewrite the snapshots from the models
"""

import argparse
import sys

from pipeline.contracts.schema import drift, write


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m pipeline.contracts.schema")
    parser.add_argument(
        "--write", action="store_true", help="rewrite the snapshots from the contract models"
    )
    args = parser.parse_args(argv)
    if args.write:
        for name in write():
            print(f"updated {name}")
        return 0
    stale = drift()
    for name in stale:
        print(f"schema snapshot differs from the contract: {name}", file=sys.stderr)
    return 1 if stale else 0


if __name__ == "__main__":
    raise SystemExit(main())
