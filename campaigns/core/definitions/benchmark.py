"""Declarative benchmark definitions."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping

from campaigns.core.definitions.native import ScorerReference


@dataclass(frozen=True, slots=True)
class BenchmarkComponent:
    """One fixed panel or protocol inside a possibly holistic benchmark."""

    name: str
    tasks: tuple[str, ...]
    scorer: ScorerReference | None = None

    def __post_init__(self) -> None:
        if not self.name.strip() or not self.tasks:
            raise ValueError("benchmark components require a name and tasks")
        if any(not task.strip() for task in self.tasks):
            raise ValueError("benchmark task references must not be empty")


@dataclass(frozen=True, slots=True)
class BenchmarkDefinition:
    """A reusable fixed measurement suite, including holistic suites."""

    name: str
    objective: str
    components: tuple[BenchmarkComponent, ...]
    scorer: ScorerReference | None = None
    aggregation: str = "mean"
    source_locks: Mapping[str, str] = field(default_factory=dict)
    schema: str = "rekursiv.benchmark.v1"
    version: str | None = None
    status: str | None = None
    runner: str | None = None
    acquisition: str | None = None
    metadata: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.name.strip() or not self.objective.strip():
            raise ValueError("benchmark name and objective must not be empty")
        if self.schema != "rekursiv.benchmark.v1":
            raise ValueError(f"unsupported benchmark schema: {self.schema}")
        if not self.components:
            raise ValueError("benchmark requires at least one component")
        names = [component.name for component in self.components]
        if len(names) != len(set(names)):
            raise ValueError("benchmark component names must be unique")
        if not self.aggregation.strip():
            raise ValueError("benchmark aggregation must not be empty")


__all__ = ["BenchmarkComponent", "BenchmarkDefinition"]
