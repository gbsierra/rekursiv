"""Reusable immutable inputs consumed by campaigns and benchmarks."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class InputRef:
    """A named input owned by a native source or this repository."""

    name: str
    kind: str
    source: str
    digest: str | None = None
    owner: str | None = None
    required: bool = True

    def __post_init__(self) -> None:
        if not self.name.strip() or not self.kind.strip() or not self.source.strip():
            raise ValueError("input name, kind, and source must not be empty")
        if self.digest is not None and not self.digest.strip():
            raise ValueError("input digest must not be empty when provided")


__all__ = ["InputRef"]
