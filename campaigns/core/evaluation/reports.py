"""Offline reports derived from receipts and eval definitions."""

from __future__ import annotations

from dataclasses import dataclass
import math
from pathlib import Path
from typing import Any, Iterable

from treekle import to_plain

from campaigns.core.evidence.receipts import RunReceipt
from campaigns.core.evidence.artifacts import write_json


@dataclass(frozen=True, slots=True)
class EvalReport:
    """Deterministic aggregate over complete receipts for one eval."""

    evaluation: str
    rows: tuple[tuple[str, float, int], ...]
    higher_is_better: bool
    complete: bool = True

    @property
    def winner(self) -> str | None:
        if not self.rows or not self.complete:
            return None
        return (max if self.higher_is_better else min)(self.rows, key=lambda row: row[1])[0]

    def as_dict(self) -> dict[str, object]:
        return {
            "schema": "rekursiv.eval_report.v1",
            "evaluation": self.evaluation,
            "rows": to_plain(self.rows, dialect="json"),
            "winner": self.winner,
            "higher_is_better": self.higher_is_better,
            "complete": self.complete,
        }


def build_report(
    definition: Any,
    receipts: Iterable[RunReceipt],
    *,
    require_all_treatments: bool = False,
) -> EvalReport:
    """Aggregate numeric primary metrics without launching any native job."""
    grouped: dict[str, list[float]] = {}
    raw_treatments = getattr(definition, "treatments", ())
    expected = {treatment.name for treatment in raw_treatments}
    seen: set[str] = set()
    for receipt in receipts:
        if receipt.treatment is not None:
            seen.add(receipt.treatment)
        if receipt.status != "complete" or receipt.treatment is None:
            continue
        value = receipt.metrics.get(definition.primary_metric)
        if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value):
            grouped.setdefault(receipt.treatment, []).append(float(value))
    complete = seen == expected if expected else True
    if require_all_treatments and expected and not complete:
        missing = ", ".join(sorted(expected - seen))
        raise ValueError(f"evaluation did not produce every declared treatment: {missing}")
    missing_metrics = sorted(expected - set(grouped))
    if require_all_treatments and missing_metrics:
        raise ValueError(f"evaluation treatments missing primary metric: {', '.join(missing_metrics)}")
    rows = tuple(
        (name, sum(values) / len(values), len(values))
        for name, values in sorted(grouped.items())
    )
    complete = complete and not missing_metrics
    return EvalReport(definition.name, rows, definition.higher_is_better, complete)


def write_report(report: EvalReport, destination: Path) -> None:
    """Persist the shared report representation."""
    write_json(destination, report.as_dict())


__all__ = ["EvalReport", "build_report", "write_report"]
