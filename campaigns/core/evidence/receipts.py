"""Stable receipts for one concrete campaign execution."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Mapping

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

    def __post_init__(self) -> None:
        if not self.campaign_id.strip() or not self.run_id.strip():
            raise ValueError("receipt campaign_id and run_id must not be empty")
        if not self.status.strip():
            raise ValueError("receipt status must not be empty")

    def as_dict(self) -> dict[str, Any]:
        return {"schema": "rekursiv.run_receipt.v1", **asdict(self)}

    def write(self, destination):
        return write_json(destination, self.as_dict())


__all__ = ["RunReceipt"]
