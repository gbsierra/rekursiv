"""Generic benchmark execution contracts and orchestration."""

from benchmarks.core.execution.contracts import (
    BenchmarkEvaluator, BenchmarkExecutor, BenchmarkExecutionResult,
    CaseEvaluationResult, ProvenanceRecord,
)
from benchmarks.core.execution.predictions import (
    RawPredictionRecord, load_raw_predictions, rescore_predictions, write_raw_predictions,
)
from benchmarks.core.execution.resources import PhaseCost, RESOURCE_PHASE_NAMES, ResourcePhases
from benchmarks.core.execution.runner import BenchmarkRun, run_benchmark
from benchmarks.core.execution.stateful import (
    EvaluatorGold, IsolatedCasePair, StatefulMemoryBackend, StatefulQueryResponse,
    TreatmentInput, assert_no_forbidden_keys,
)
from benchmarks.core.reporting.reports import BenchmarkReport, PanelReport, build_benchmark_report

__all__ = [
    "BenchmarkEvaluator", "BenchmarkExecutor", "BenchmarkExecutionResult",
    "BenchmarkReport", "BenchmarkRun", "CaseEvaluationResult", "EvaluatorGold",
    "IsolatedCasePair", "PanelReport", "PhaseCost", "ProvenanceRecord",
    "RESOURCE_PHASE_NAMES", "RawPredictionRecord", "ResourcePhases",
    "StatefulMemoryBackend", "StatefulQueryResponse", "TreatmentInput",
    "assert_no_forbidden_keys", "build_benchmark_report", "load_raw_predictions",
    "rescore_predictions", "run_benchmark", "write_raw_predictions",
]
