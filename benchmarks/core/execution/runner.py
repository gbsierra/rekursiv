"""Domain-neutral orchestration for executing a declared benchmark.

The runner owns lifecycle, identity, and failure normalization.  Panel adapters
own all domain-specific execution and scoring.  No synthetic executor is part
of this package; tests and benchmark packages provide real adapters or
deterministic fixture adapters at the boundary.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any, Mapping, Iterable

from benchmarks.core.execution.contracts import (
    BenchmarkEvaluator,
    BenchmarkExecutor,
    BenchmarkExecutionResult,
    CaseEvaluationResult,
)
from benchmarks.core.reporting.reports import BenchmarkReport, build_benchmark_report
from benchmarks.core.definitions.benchmark import BenchmarkCase, BenchmarkDefinition, PanelDefinition


@dataclass(frozen=True, slots=True)
class BenchmarkRun:
    """Case results and aggregate report from one benchmark invocation."""

    definition: BenchmarkDefinition
    results: tuple[CaseEvaluationResult, ...]
    report: BenchmarkReport


def run_benchmark(
    definition: BenchmarkDefinition,
    *,
    executors: Mapping[str, BenchmarkExecutor],
    evaluators: Mapping[str, BenchmarkEvaluator],
    candidate: Mapping[str, Any] | None = None,
    runtime: Mapping[str, Any] | None = None,
    panels: Iterable[PanelDefinition] | None = None,
) -> BenchmarkRun:
    """Execute all selected panel cases and produce a deterministic report.

    Executor/evaluator lookup is explicit by qualified panel identity. The
    local panel name remains a compatibility fallback for legacy definitions;
    benchmark packages can therefore share names across categories without
    importing native systems into the core.
    Adapter exceptions become invalid case results with provenance preserved in
    the result rather than aborting the whole panel suite.
    """
    selected_panels = tuple(panels if panels is not None else definition.panels)
    candidate = candidate or {}
    runtime = runtime or {}
    expected_cases: list[str] = []
    results: list[CaseEvaluationResult] = []

    for panel in selected_panels:
        executor = executors.get(panel.identity) or executors.get(panel.name)
        evaluator = evaluators.get(panel.identity) or evaluators.get(panel.name)
        for case in panel.cases:
            expected_cases.append(case.case_id)
            if executor is None or evaluator is None:
                results.append(_failed_result(
                    definition, panel, case,
                    "panel executor and evaluator must both be registered",
                ))
                continue
            try:
                execution = executor.execute(
                    panel=panel, case=case, candidate=candidate, runtime=runtime,
                )
                if not isinstance(execution, BenchmarkExecutionResult):
                    raise TypeError("executor must return BenchmarkExecutionResult")
                result = evaluator.evaluate(panel=panel, case=case, execution=execution)
                if not isinstance(result, CaseEvaluationResult):
                    raise TypeError("evaluator must return CaseEvaluationResult")
                if result.panel != panel.identity:
                    result = replace(
                        result,
                        panel=panel.identity,
                        provenance={
                            **dict(result.provenance),
                            "panel_provenance_refs": panel.provenance_refs,
                        },
                    )
                results.append(result)
            except Exception as error:  # adapter failures are reportable case failures
                results.append(_failed_result(definition, panel, case, str(error)))

    report = build_benchmark_report(definition, results, expected_cases=expected_cases)
    return BenchmarkRun(definition, tuple(results), report)


def _failed_result(
    definition: BenchmarkDefinition,
    panel: PanelDefinition,
    case: BenchmarkCase,
    reason: str,
) -> CaseEvaluationResult:
    return CaseEvaluationResult(
        benchmark=definition.name,
        panel=panel.identity,
        case_id=case.case_id,
        split=case.split,
        status="failed",
        validity="invalid",
        provenance={"panel_provenance_refs": panel.provenance_refs},
        failure_reason=reason or "adapter failure",
    )


__all__ = ["BenchmarkRun", "run_benchmark"]
