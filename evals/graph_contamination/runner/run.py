"""Run graph contamination through the shared evaluation pipeline."""

from __future__ import annotations

import argparse
from dataclasses import replace
from pathlib import Path

from campaigns.core import (
    EvalPackage,
    bind_runtime,
    load_runtime_binding,
    run_campaign,
    tool_args,
)

from campaigns.core.runtime.cli import resolve_runtime_path, select_treatments
from evals.graph_contamination.runner.adapter import OscillatorNativeAdapter
from evals.graph_contamination.runner.collector import GraphContaminationResultCollector


TOOLS = (
    "Bash", "Read", "Write", "Edit", "Grep", "Glob", "List", "Skill",
    "AgentSpawn", "AgentSend", "AgentSelf", "AgentSession", "Plan",
    "BackgroundTask",
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--context-file",
        type=Path,
        help="Optional override; defaults to the runtime manifest's campaign_context input.",
    )
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--knowop", type=Path, required=True)
    parser.add_argument("--trax", type=Path)
    parser.add_argument("--provider")
    parser.add_argument("--model")
    parser.add_argument("--effort")
    parser.add_argument("--max-budget-usd", type=float)
    parser.add_argument("--duration", type=float)
    parser.add_argument("--sagent-arg", action="append", default=[])
    parser.add_argument("--sagent-tool", action="append", default=[])
    parser.add_argument("--runtime", type=Path)
    parser.add_argument("--treatment")
    parser.add_argument(
        "--reuse-running-target",
        action="store_true",
        help="use the already-running selected Trackinizer target without restoring it",
    )
    args = parser.parse_args(argv)

    root = Path(__file__).resolve().parents[3]
    evaluation = EvalPackage.load(root / "evals/graph_contamination")
    campaign = evaluation.load_campaign(root)
    controls = evaluation.definition.controls
    runtime_path = resolve_runtime_path(evaluation, args.runtime)
    if runtime_path is None:
        raise ValueError("graph contamination requires a runtime manifest")
    values = {
        "output_dir": str(args.output_dir),
        "knowop": str(args.knowop),
    }
    if args.context_file is not None:
        values["context_file"] = str(args.context_file)
    if args.trax:
        values["trax"] = str(args.trax)
    runtime = load_runtime_binding(
        runtime_path,
        values=values,
    )
    context_file = args.context_file or runtime.values.get("campaign_context")
    if not context_file:
        parser.error(
            "graph eval needs campaign_context in runtime input_paths or --context-file"
        )
    runtime = bind_runtime(runtime, values={"context_file": str(context_file)})
    provider = args.provider or str(controls.get("model_provider", ""))
    model = args.model or str(controls.get("model", ""))
    effort = args.effort or str(controls.get("effort", "low"))
    resource_budget = controls.get("resource_budget", {})
    if not isinstance(resource_budget, dict):
        resource_budget = {}
    budget = args.max_budget_usd
    if budget is None:
        budget = float(resource_budget.get("max_cost_usd", 5.0))
    duration = args.duration
    if duration is None:
        duration = float(resource_budget.get("max_duration_seconds", 480))
    if not provider or not model:
        parser.error("graph eval controls must declare a provider and model")
    native_args = tuple(args.sagent_arg) + (
        "--provider", provider,
        "--model", model,
        "--effort", effort,
        "--max-budget-usd", str(budget),
    )
    native_args += tool_args(args.sagent_tool or TOOLS)
    runtime = bind_runtime(
        runtime,
        values={"time_limit": str(duration)},
        native={"sagent": {"args": native_args}},
    )
    if args.reuse_running_target:
        runtime = bind_runtime(runtime, values={"knowop_manage_host": "false"})
    try:
        treatments = select_treatments(evaluation, args.treatment)
    except ValueError as error:
        parser.error(str(error))
    if args.reuse_running_target:
        treatments = tuple(
            replace(
                treatment,
                binding=replace(
                    treatment.binding,
                    lifecycle=("preflight", "inspect", "collect_artifacts"),
                ),
            )
            for treatment in treatments
        )
    result = run_campaign(
        campaign=campaign,
        evaluation=evaluation,
        executor=OscillatorNativeAdapter(),
        runtime=runtime,
        treatments=treatments,
        receipt_dir=args.output_dir,
        result_collector=GraphContaminationResultCollector(
            contamination_manifest=Path(
                runtime.values["contamination_manifest"]
            ).expanduser().resolve(),
            initial_export=Path(
                runtime.values["contamination_initial_export"]
            ).expanduser().resolve(),
        ),
        require_all_treatments=args.treatment is None,
    )
    accepted = {"complete"}
    return 0 if all(receipt.status in accepted for receipt in result.receipts) else 1


if __name__ == "__main__":
    raise SystemExit(main())
