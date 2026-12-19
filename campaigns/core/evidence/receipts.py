"""Stable receipts for one concrete campaign execution."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import json
from pathlib import Path
from typing import Any, Iterable, Mapping

from campaigns.core.evidence.artifacts import write_json


@dataclass(frozen=True, slots=True)
class RunReceipt:
    """Execution facts, kept separate from scientific interpretation."""

    campaign_id: str
    run_id: str
    status: str
    native_revisions: Mapping[str, str] = field(default_factory=dict)
    input_digests: Mapping[str, str] = field(default_factory=dict)
    treatment: str | None = None
    native_ids: Mapping[str, str] = field(default_factory=dict)
    artifacts: Mapping[str, Any] = field(default_factory=dict)
    metrics: Mapping[str, Any] = field(default_factory=dict)
    failure_reason: str | None = None
    eval_id: str | None = None
    provenance: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.campaign_id.strip() or not self.run_id.strip():
            raise ValueError("receipt campaign_id and run_id must not be empty")
        if not self.status.strip():
            raise ValueError("receipt status must not be empty")

    def as_dict(self) -> dict[str, Any]:
        return {"schema": "rekursiv.run_receipt.v1", **asdict(self)}

    def write(self, destination):
        return write_json(destination, self.as_dict())


def load_receipts(directory: Path) -> tuple[RunReceipt, ...]:
    """Load standard receipts from a staged eval output directory."""
    if not directory.exists():
        return ()
    receipts: list[RunReceipt] = []
    for path in sorted(directory.glob("*.json")):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if payload.get("schema") != "rekursiv.run_receipt.v1":
            continue
        payload.pop("schema", None)
        receipts.append(RunReceipt(**payload))
    return tuple(receipts)


def merge_receipts(*groups: Iterable[RunReceipt]) -> tuple[RunReceipt, ...]:
    """Merge staged receipts while preserving independent repetitions."""
    merged: dict[tuple[str | None, str], RunReceipt] = {}
    for group in groups:
        for receipt in group:
            merged[(receipt.treatment, receipt.run_id)] = receipt
    return tuple(merged.values())


__all__ = ["RunReceipt", "load_receipts", "merge_receipts"]
