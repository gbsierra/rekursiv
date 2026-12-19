"""Declarative evaluation definitions and treatment arms."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping

from campaigns.core.definitions.inputs import InputRef
from campaigns.core.definitions.integrations import IntegrationSpec
from campaigns.core.definitions.native import NativeReference

_LIFECYCLE_PHASES = (
    "preflight",
    "prepare",
    "restore",
    "inspect",
    "collect_artifacts",
)


@dataclass(frozen=True, slots=True)
class TreatmentBinding:
    """Typed native and operator-runtime selection for one treatment."""

    native: Mapping[str, Any] = field(default_factory=dict)
    runtime_target: str | None = None
    lifecycle: tuple[str, ...] = ()

    @classmethod
    def from_mapping(cls, value: Mapping[str, Any]) -> "TreatmentBinding":
        if not isinstance(value, Mapping):
            raise ValueError("treatment binding must be a mapping")
        unknown = set(value) - {"native", "runtime", "lifecycle"}
        if unknown:
            raise ValueError(f"unknown treatment binding fields: {', '.join(sorted(unknown))}")
        native = value.get("native", {})
        if not isinstance(native, Mapping):
            raise ValueError("treatment binding.native must be a mapping")
        runtime = value.get("runtime", {})
        if not isinstance(runtime, Mapping):
            raise ValueError("treatment binding.runtime must be a mapping")
        if set(runtime) - {"target"}:
            unknown_runtime = set(runtime) - {"target"}
            raise ValueError(
                "unknown treatment binding.runtime fields: "
                + ", ".join(sorted(unknown_runtime))
            )
        target = runtime.get("target")
        if target is not None and (not isinstance(target, str) or not target.strip()):
            raise ValueError("treatment binding.runtime.target must be a non-empty string")
        lifecycle = value.get("lifecycle", ())
        if not isinstance(lifecycle, (list, tuple)) or any(
            not isinstance(phase, str) or phase not in _LIFECYCLE_PHASES
            for phase in lifecycle
        ):
            raise ValueError(
                "treatment binding.lifecycle must contain only supported phases: "
                + ", ".join(_LIFECYCLE_PHASES)
            )
        if len(set(lifecycle)) != len(lifecycle):
            raise ValueError("treatment binding.lifecycle phases must be unique")
        return cls(native=dict(native), runtime_target=target, lifecycle=tuple(lifecycle))


@dataclass(frozen=True, slots=True)
class TreatmentDefinition:
    """One system variant compared by an evaluation.

    Native configuration is namespaced by owner so a PriML override can never
    accidentally be sent to Sagent, KnowOp, or Trackinizer.
    """

    name: str
    description: str
    native_references: tuple[NativeReference, ...] = ()
    changes: Mapping[str, Any] = field(default_factory=dict)
    binding: TreatmentBinding = field(default_factory=TreatmentBinding)
    prompt: Path | None = None
    prompt_profile: Path | None = None
    integrations: tuple[IntegrationSpec, ...] = ()

    def __post_init__(self) -> None:
        if not self.name.strip() or not self.description.strip():
            raise ValueError("treatment name and description must not be empty")
        if not isinstance(self.binding, TreatmentBinding):
            raise ValueError("treatment binding must be a TreatmentBinding")
        if self.prompt is not None and not self.prompt.is_file():
            raise FileNotFoundError(f"treatment prompt does not exist: {self.prompt}")
        if self.prompt_profile is not None and not self.prompt_profile.is_file():
            raise FileNotFoundError(f"treatment prompt profile does not exist: {self.prompt_profile}")


@dataclass(frozen=True, slots=True)
class EvalDefinition:
    """A reproducible protocol for evaluating a campaign, benchmark, or both."""

    name: str
    objective: str
    schema: str = "rekursiv.eval.v1"
    version: str | None = None
    status: str | None = None
    runner: str | None = None
    campaign: str | None = None
    benchmark: str | None = None
    runtime: str | None = None
    inputs: tuple[InputRef, ...] = ()
    treatments: tuple[TreatmentDefinition, ...] = ()
    primary_metric: str = "score"
    higher_is_better: bool = True
    budget_usd: float | None = None
    controls: Mapping[str, Any] = field(default_factory=dict)
    execution: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.name.strip() or not self.objective.strip():
            raise ValueError("eval name and objective must not be empty")
        if self.schema != "rekursiv.eval.v1":
            raise ValueError(f"unsupported eval schema: {self.schema}")
        if self.campaign is None and self.benchmark is None:
            raise ValueError("eval must reference a campaign, benchmark, or both")
        if self.campaign is not None and not self.campaign.strip():
            raise ValueError("eval campaign reference must not be empty")
        if self.benchmark is not None and not self.benchmark.strip():
            raise ValueError("eval benchmark reference must not be empty")
        if self.runtime is not None and not self.runtime.strip():
            raise ValueError("eval runtime reference must not be empty")
        if not self.primary_metric.strip():
            raise ValueError("eval primary metric must not be empty")
        names = [treatment.name for treatment in self.treatments]
        if len(names) != len(set(names)):
            raise ValueError("eval treatment names must be unique")
        if self.budget_usd is not None and self.budget_usd < 0:
            raise ValueError("eval budget must not be negative")


__all__ = ["EvalDefinition", "TreatmentBinding", "TreatmentDefinition"]
