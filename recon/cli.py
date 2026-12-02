"""Command line entry point.

    recon validate  DATA --contract CONTRACT.json
    recon compare   LEFT RIGHT --key policy_id --tolerance written_premium=0.01
    recon evolve    OLD_CONTRACT.json NEW_CONTRACT.json

Every command exits 0 when the check passes and 1 when it fails, so it can gate
a CI job or a scheduled pipeline run.
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import pandas as pd

from . import __version__
from .compare import reconcile
from .contract import Contract, validate
from .evolution import check_version
from .report import (evolution_markdown, recon_markdown, to_html, to_json,
                     validation_markdown)


def read_table(path: str) -> pd.DataFrame:
    p = Path(path)
    if p.suffix == ".parquet":
        return pd.read_parquet(p)
    return pd.read_csv(p, dtype=str, keep_default_na=False, na_values=[""])


def _parse_tolerances(items: list[str]) -> dict[str, float]:
    out = {}
    for item in items:
        col, _, value = item.partition("=")
        if not value:
            raise SystemExit(f"--tolerance expects COLUMN=VALUE, got {item!r}")
        out[col] = float(value)
    return out


def _write_outputs(args, **payload) -> None:
    if args.json:
        Path(args.json).write_text(to_json(**payload))
    if args.html:
        Path(args.html).write_text(to_html(**payload))


def cmd_validate(args) -> int:
    contract = Contract.load(args.contract)
    t0 = time.perf_counter()
    results = [validate(read_table(path), contract) for path in args.data]
    elapsed = time.perf_counter() - t0
    for r in results:
        print(validation_markdown(r))
    print(f"_validated {sum(r.rows for r in results):,} rows in {elapsed:.2f}s_")
    _write_outputs(args, validation=results)
    return 0 if all(r.ok for r in results) else 1


def cmd_compare(args) -> int:
    left, right = read_table(args.left), read_table(args.right)
    result = reconcile(
        left, right, key=args.key, tolerances=_parse_tolerances(args.tolerance),
        rel_tol=args.rel_tol, ignore_columns=args.ignore, ignore_case=args.ignore_case,
        left_name=args.left_name or Path(args.left).stem,
        right_name=args.right_name or Path(args.right).stem,
    )
    validation = None
    if args.contract:
        contract = Contract.load(args.contract)
        validation = [validate(left, contract), validate(right, contract)]
        validation[0].contract += f" ({result.left_name})"
        validation[1].contract += f" ({result.right_name})"
        for v in validation:
            print(validation_markdown(v))
    print(recon_markdown(result))
    _write_outputs(args, recon=result, validation=validation)
    passed = result.match_rate >= args.min_match_rate and (validation is None or all(v.ok for v in validation))
    if args.min_match_rate == 1.0:
        passed = passed and result.ok
    return 0 if passed else 1


def cmd_evolve(args) -> int:
    report = check_version(Contract.load(args.old), Contract.load(args.new))
    print(evolution_markdown(report))
    _write_outputs(args, evolution=report)
    return 0 if report["version_ok"] else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="recon", description=__doc__.split("\n\n")[0])
    parser.add_argument("--version", action="version", version=f"recon {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    def outputs(p):
        p.add_argument("--json", help="write a machine readable result to this path")
        p.add_argument("--html", help="write an HTML report to this path")

    v = sub.add_parser("validate", help="check one or more files against a data contract")
    v.add_argument("data", nargs="+")
    v.add_argument("--contract", required=True)
    outputs(v)
    v.set_defaults(func=cmd_validate)

    c = sub.add_parser("compare", help="reconcile two versions of a dataset row by row")
    c.add_argument("left")
    c.add_argument("right")
    c.add_argument("--key", nargs="+", required=True, help="column(s) that identify a row")
    c.add_argument("--tolerance", nargs="*", default=[], metavar="COL=ABS",
                   help="absolute tolerance per numeric column, e.g. written_premium=0.01")
    c.add_argument("--rel-tol", type=float, default=0.0, help="relative tolerance for all numeric columns")
    c.add_argument("--ignore", nargs="*", default=[], help="columns to leave out of the comparison")
    c.add_argument("--ignore-case", action="store_true")
    c.add_argument("--contract", help="also validate both sides against this contract")
    c.add_argument("--min-match-rate", type=float, default=1.0,
                   help="pass if at least this share of rows match cleanly (default 1.0)")
    c.add_argument("--left-name")
    c.add_argument("--right-name")
    outputs(c)
    c.set_defaults(func=cmd_compare)

    e = sub.add_parser("evolve", help="classify changes between two contract versions")
    e.add_argument("old")
    e.add_argument("new")
    outputs(e)
    e.set_defaults(func=cmd_evolve)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
