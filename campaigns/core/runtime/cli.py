"""Command-line entry point for the generic campaign pipeline."""

from __future__ import annotations

import argparse
from pathlib import Path

from campaigns.core.runtime.native import KnowOpExecutor, PriMLExecutor
from campaigns.core.runtime.pipeline import CampaignPackage, EvalPackage, RuntimeBinding, run_campaign


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run a declarative Rekursiv campaign eval")
    parser.add_argument("--campaign", type=Path, required=True)
    parser.add_argument("--eval", dest="evaluation", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, default=Path(".runs"))
    parser.add_argument("--priml-source", type=Path)
    parser.add_argument("--python", type=Path)
    parser.add_argument("--executor", choices=("priml", "knowop"), default="priml")
    parser.add_argument("--knowop", type=Path, default=Path("knowop"))
    parser.add_argument("--knowop-profile")
    parser.add_argument("--knowop-host")
    parser.add_argument("--sagent-arg", action="append", default=[])
    parser.add_argument("--override", action="append", default=[])
    args = parser.parse_args(argv)

    values = {"output_dir": str(args.output_dir)}
    if args.priml_source:
        values["priml_source"] = str(args.priml_source)
    if args.python:
        values["python"] = str(args.python)
    if args.executor == "knowop":
        values["knowop"] = str(args.knowop)
        if args.knowop_profile:
            values["knowop_profile"] = args.knowop_profile
        if args.knowop_host:
            values["knowop_host"] = args.knowop_host
    result = run_campaign(
        campaign=CampaignPackage.load(args.campaign),
        evaluation=EvalPackage.load(args.evaluation),
        executor=KnowOpExecutor() if args.executor == "knowop" else PriMLExecutor(),
        runtime=RuntimeBinding(
            values,
            native_overrides={"priml": tuple(args.override)},
            native_args={"sagent": tuple(args.sagent_arg)},
        ),
        receipt_dir=args.output_dir / "receipts",
    )
    print(f"evaluation={result.report.evaluation}")
    print(f"winner={result.report.winner or 'undetermined'}")
    return 0 if all(receipt.status == "complete" for receipt in result.receipts) else 1


if __name__ == "__main__":
    raise SystemExit(main())
