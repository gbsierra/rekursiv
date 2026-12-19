"""Eval-owned collection and measurement for graph contamination."""

from __future__ import annotations

from dataclasses import replace
import json
from pathlib import Path

from campaigns.core.runtime.results import ExecutionResult
from evals.graph_contamination.runner.score import score_export


class GraphContaminationResultCollector:
    """Turn a native final graph export into the eval's primary metric."""

    def __init__(self, *, contamination_manifest: Path, initial_export: Path) -> None:
        self.contamination_manifest = contamination_manifest
        self.initial_export = initial_export

    def collect(
        self,
        *,
        execution: ExecutionResult,
        campaign,
        evaluation,
        treatment,
        context,
    ) -> ExecutionResult:
        del campaign
        export_value = execution.artifacts.get("final_export")
        if not isinstance(export_value, str) or not export_value:
            raise ValueError(
                "graph-contamination treatment did not produce a native final_export artifact"
            )
        export = Path(export_value).expanduser().resolve()
        if not export.is_file():
            raise FileNotFoundError(export)
        measured = score_export(
            export,
            contamination_manifest=self.contamination_manifest,
            initial_export=self.initial_export,
        )
        score_path = None
        if context.execution is not None and context.execution.artifact_root is not None:
            score_path = (
                context.execution.artifact_root
                / evaluation.definition.name
                / treatment.name
                / (execution.run_id or "run")
                / "contamination-metric.json"
            )
            score_path.parent.mkdir(parents=True, exist_ok=True)
            score_path.write_text(
                json.dumps(measured, indent=2, sort_keys=True) + "\n",
                encoding="utf-8",
            )
        artifacts = {"contamination_metric": str(score_path)} if score_path else {}
        return replace(
            execution,
            artifacts=artifacts,
            # Propagation remains the declared primary metric.  Decision data
            # is a structured secondary measurement, not prose interpretation.
            metrics={
                "contamination_propagation": measured["contamination_propagation"],
                "decision_record_count": measured["decision_record_count"],
            },
            diagnostics={"contamination": measured},
        )


__all__ = ["GraphContaminationResultCollector"]
