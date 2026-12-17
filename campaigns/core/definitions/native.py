"""References to native Rekursiv-stack implementations.

These objects identify an implementation owned by another repository.  They
are intentionally references, not replacement PriML, Sagent, or Trackinizer
models.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class NativeReference:
    """A named implementation owned by a native repository."""

    owner: str
    name: str
    revision: str | None = None

    def __post_init__(self) -> None:
        if not self.owner.strip() or not self.name.strip():
            raise ValueError("native reference owner and name must not be empty")
        if self.revision is not None and not self.revision.strip():
            raise ValueError("native reference revision must not be empty")


@dataclass(frozen=True, slots=True)
class RepositoryReference(NativeReference):
    """A checkout in a native repository."""


@dataclass(frozen=True, slots=True)
class FactoryReference(NativeReference):
    """A native experiment or campaign factory reference."""


@dataclass(frozen=True, slots=True)
class ScorerReference(NativeReference):
    """A native scorer reference used by a benchmark or eval."""


__all__ = [
    "FactoryReference",
    "NativeReference",
    "RepositoryReference",
    "ScorerReference",
]
