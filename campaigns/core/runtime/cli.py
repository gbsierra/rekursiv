"""Command-line entry point for the generic campaign pipeline."""

from __future__ import annotations

import argparse
from dataclasses import replace
from pathlib import Path

from campaigns.core.runtime.native import KnowOpExecutor, PriMLExecutor
from campaigns.core.runtime.pipeline import CampaignPackage, EvalPackage, RuntimeBinding, run_campaign
from campaigns.core.adapters.runtime_manifest import load_runtime_binding


def resolve_runtime_path(evaluation: EvalPackage, explicit: Path | None) -> Path | None:
    """Resolve an explicit --runtime path or the eval's declared runtime manifest."""
    if explicit is not None:
        return explicit
    return evaluation.root / evaluation.definition.runtime if evaluation.definition.runtime else None


def select_treatments(evaluation: EvalPackage, name: str | None) -> tuple:
    """Return all declared treatments or the single named treatment."""
    treatments = evaluation.definition.treatments
    if not name:
        return treatments
    selected = tuple(item for item in treatments if item.name == name)
    if not selected:
        raise ValueError(f"unknown treatment: {name}")
    return selected


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run a declarative Rekursiv campaign eval")
    parser.add_argument("--campaign", type=Path, required=True)
    parser.add_argument("--eval", dest="evaluation", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, default=Path(".runs"))
    parser.add_argument("--priml-source", type=Path)
    parser.add_argument("--python", type=Path)
    parser.add_argument("--executor", choices=("priml", "knowop"), default="priml")
    parser.add_argument("--runtime", type=Path)
    parser.add_argument("--treatment")
    parser.add_argument(
        "--submit-only",
        action="store_true",
        help="submit native sessions without waiting for terminal results",
    )
    parser.add_argument("--knowop", type=Path, default=Path("knowop"))
    parser.add_argument("--knowop-profile")
    parser.add_argument("--knowop-host")
    parser.add_argument("--knowop-remote-cwd", help="Host-side campaign checkout for remote KnowOp runs")
    parser.add_argument(
        "--time",
        dest="time_limit",
        help="KnowOp wall-clock limit; this is not passed to Sagent.",
    )
    parser.add_argument("--sagent-arg", action="append", default=[])
    parser.add_argument("--override", action="append", default=[])
    parser.add_argument("--env", action="append", default=[], metavar="KEY=VALUE")
    args = parser.parse_args(argv)

    values = {"output_dir": str(args.output_dir)}
    session_environment = {}
    for item in args.env:
        if "=" not in item or not item.split("=", 1)[0].strip():
            parser.error("--env must use KEY=VALUE")
        key, value = item.split("=", 1)
        session_environment[key] = value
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
        if args.knowop_remote_cwd:
            values["knowop_remote_cwd"] = args.knowop_remote_cwd
        if args.time_limit:
            values["time_limit"] = args.time_limit
        if args.submit_only:
            values["submit_only"] = "true"
    runtime = load_runtime_binding(args.runtime, values=values) if args.runtime else RuntimeBinding(values)
    campaign = CampaignPackage.load(args.campaign)
    evaluation = EvalPackage.load(args.evaluation)
    try:
        treatments = select_treatments(evaluation, args.treatment)
    except ValueError as error:
        parser.error(str(error))
    native = dict(runtime.native)
    if args.override:
        native["priml"] = {**dict(native.get("priml", {})), "overrides": tuple(args.override)}
    if args.sagent_arg:
        native["sagent"] = {**dict(native.get("sagent", {})), "args": tuple(args.sagent_arg)}
    result = run_campaign(
        campaign=campaign,
        evaluation=evaluation,
        executor=KnowOpExecutor() if args.executor == "knowop" else PriMLExecutor(),
        runtime=replace(
            runtime,
            session_environment={**runtime.session_environment, **session_environment},
            native=native,
            require_native_runtimes=(
                args.executor == "knowop" or runtime.require_native_runtimes
            ),
        ),
        treatments=treatments,
        receipt_dir=args.output_dir / "receipts",
        require_all_treatments=not args.submit_only and args.treatment is None,
    )
    print(f"evaluation={result.report.evaluation}")
    print(f"winner={result.report.winner or 'undetermined'}")
    # A normal evaluation is successful only after the native session reaches
    # its terminal result. Asynchronous submission is an explicit operator
    # choice via --submit-only and must not be mistaken for completed evidence.
    accepted = {"submitted"} if args.submit_only else {"complete"}
    return 0 if all(receipt.status in accepted for receipt in result.receipts) else 1


if __name__ == "__main__":
    raise SystemExit(main())
