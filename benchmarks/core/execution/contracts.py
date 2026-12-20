"""Stable boundaries between benchmark orchestration and native adapters."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping, Protocol

from treekle import to_plain

from benchmarks.core.definitions.benchmark import BenchmarkCase, PanelDefinition


@dataclass(frozen=True, slots=True)
class ProvenanceRecord:
    """Machine-readable identity of the code, inputs, and runtime used."""

    sources: Mapping[str, Any] = field(default_factory=dict)
    inputs: Mapping[str, Any] = field(default_factory=dict)
    runtime: Mapping[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        payload = to_plain(self, dialect="json", target=type(self))
        assert isinstance(payload, dict)
        return payload


@dataclass(frozen=True, slots=True)
class BenchmarkExecutionResult:
    """Native execution facts before panel-specific evaluation."""

    status: str
    output: Any = None
    artifacts: Mapping[str, Any] = field(default_factory=dict)
    trace: Mapping[str, Any] = field(default_factory=dict)
    native_ids: Mapping[str, str] = field(default_factory=dict)
    resource_usage: Mapping[str, Any] = field(default_factory=dict)
    provenance: Mapping[str, Any] = field(default_factory=dict)
    failure_reason: str | None = None

    def __post_init__(self) -> None:
        if not self.status.strip():
            raise ValueError("benchmark execution status must not be empty")


@dataclass(frozen=True, slots=True)
class CaseEvaluationResult:
    """One evaluated case, independent of the native execution shape."""

    benchmark: str
    panel: str
    case_id: str
    split: str
    status: str
    validity: str = "valid"
    metrics: Mapping[str, Any] = field(default_factory=dict)
    artifacts: Mapping[str, Any] = field(default_factory=dict)
    trace: Mapping[str, Any] = field(default_factory=dict)
    resource_usage: Mapping[str, Any] = field(default_factory=dict)
    provenance: Mapping[str, Any] = field(default_factory=dict)
    failure_reason: str | None = None

    def __post_init__(self) -> None:
        for name, value in (
            ("benchmark", self.benchmark),
            ("panel", self.panel),
            ("case_id", self.case_id),
            ("split", self.split),
            ("status", self.status),
            ("validity", self.validity),
        ):
            if not value.strip():
                raise ValueError(f"benchmark case {name} must not be empty")

    def as_dict(self) -> dict[str, Any]:
        payload = to_plain(self, dialect="json", target=type(self))
        assert isinstance(payload, dict)
        return {"schema": "rekursiv.case_evaluation_result.v1", **payload}


class BenchmarkExecutor(Protocol):
    """Native boundary that turns one panel case into an output."""

    def execute(
        self,
        *,
        panel: PanelDefinition,
        case: BenchmarkCase,
        candidate: Mapping[str, Any],
        runtime: Mapping[str, Any],
    ) -> BenchmarkExecutionResult: ...


class BenchmarkEvaluator(Protocol):
    """Panel-owned boundary that turns native output into measurements."""

    def evaluate(
        self,
        *,
        panel: PanelDefinition,
        case: BenchmarkCase,
        execution: BenchmarkExecutionResult,
    ) -> CaseEvaluationResult: ...


__all__ = [
    "BenchmarkEvaluator",
    "BenchmarkExecutor",
    "BenchmarkExecutionResult",
    "CaseEvaluationResult",
    "ProvenanceRecord",
]
