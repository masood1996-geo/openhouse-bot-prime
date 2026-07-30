"""CLI for source-catalog metrics and README drift checks."""

from __future__ import annotations

import argparse
from pathlib import Path

from openhouse.source_report import (
    as_json,
    check_readme,
    render_markdown,
    write_readme,
)


ROOT = Path(__file__).resolve().parents[1]
README = ROOT / "README.md"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    if args.write:
        write_readme(README)
    if args.check and not check_readme(README):
        print("README source metrics are stale; run with --write")
        return 1
    print(as_json() if args.json else render_markdown())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
