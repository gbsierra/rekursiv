"""Declarative evaluation definitions and treatment arms."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping

from campaigns.core.definitions.inputs import InputRef
from campaigns.core.definitions.integrations import IntegrationSpec
from campaigns.core.definitions.native import NativeReference


@dataclass(frozen=True, slots=True)
class TreatmentDefinition:
    """One system variant compared by an evaluation.

    Native configuration is namespaced by owner so a PriML override can never
    accidentally be sent to Sagent, KnowOp, or Trackinizer.
    """

    name: str
    description: str
    native_references: tuple[NativeReference, ...] = ()
    native_overrides: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    native_args: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    changes: Mapping[str, Any] = field(default_factory=dict)
    prompt: Path | None = None
    integrations: tuple[IntegrationSpec, ...] = ()
    trackinizer_target: str | None = None

    def __post_init__(self) -> None:
        if not self.name.strip() or not self.description.strip():
            raise ValueError("treatment name and description must not be empty")
        for field_name, values in (
            ("native_overrides", self.native_overrides),
            ("native_args", self.native_args),
        ):
            for owner, args in values.items():
                if not owner.strip() or any(not isinstance(arg, str) for arg in args):
                    raise ValueError(f"{field_name} must map owners to string sequences")
        if self.prompt is not None and not self.prompt.is_file():
            raise FileNotFoundError(f"treatment prompt does not exist: {self.prompt}")
        if self.trackinizer_target is not None and not self.trackinizer_target.strip():
            raise ValueError("Trackinizer target name must not be empty")


@dataclass(frozen=True, slots=True)
class EvalDefinition:
    """A reproducible protocol for evaluating a campaign, benchmark, or both."""

    name: str
    objective: str
    campaign: str | None = None
    benchmark: str | None = None
    runtime: str | None = None
    inputs: tuple[InputRef, ...] = ()
    treatments: tuple[TreatmentDefinition, ...] = ()
    primary_metric: str = "score"
    higher_is_better: bool = True
    budget_usd: float | None = None
    controls: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.name.strip() or not self.objective.strip():
            raise ValueError("eval name and objective must not be empty")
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


__all__ = ["EvalDefinition", "TreatmentDefinition"]
