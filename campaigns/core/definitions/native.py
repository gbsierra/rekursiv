"""References to native Rekursiv-stack implementations.

These objects identify an implementation owned by another repository.  They
are intentionally references, not replacement PriML, Sagent, or Trackinizer
models.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re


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
class NativeRuntimeTarget:
    """One pinned native runtime selected by a campaign manifest.

    This records how to invoke and preflight an owned repository. It does not
    reimplement that repository's runtime or package manager.
    """

    owner: str
    repository: Path
    revision: str
    python: Path | None = None
    executable: Path | None = None
    source_paths: tuple[Path, ...] = ()
    imports: tuple[str, ...] = ()
    capabilities: tuple[str, ...] = ()
    source_branch: str | None = None
    allow_dirty: bool = False
    approved_dirty_patch_sha256: str | None = None
    allowed_untracked_prefixes: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not self.owner.strip() or not self.revision.strip():
            raise ValueError("native runtime owner and revision must not be empty")
        if not self.repository.is_absolute():
            raise ValueError("native runtime repository must be absolute")
        if self.python is None and self.executable is None:
            raise ValueError("native runtime needs a python or executable entrypoint")
        if self.approved_dirty_patch_sha256 is not None and not re.fullmatch(
            r"[0-9a-fA-F]{64}", self.approved_dirty_patch_sha256
        ):
            raise ValueError("approved_dirty_patch_sha256 must be a SHA-256 hex digest")
        if self.approved_dirty_patch_sha256 is not None and not self.allow_dirty:
            raise ValueError(
                "approved_dirty_patch_sha256 requires allow_dirty=True"
            )


@dataclass(frozen=True, slots=True)
class FactoryReference(NativeReference):
    """A native experiment or campaign factory reference."""

    def __post_init__(self) -> None:
        super().__post_init__()
        module, separator, attribute = self.name.partition(":")
        if (
            not separator
            or not module
            or not attribute
            or any(not part.isidentifier() for part in module.split("."))
            or any(not part.isidentifier() for part in attribute.split("."))
        ):
            raise ValueError(
                "native factory name must use module:attribute syntax: "
                f"{self.name!r}"
            )


@dataclass(frozen=True, slots=True)
class ScorerReference(NativeReference):
    """A native scorer reference used by a benchmark or eval."""


__all__ = [
    "FactoryReference",
    "NativeReference",
    "NativeRuntimeTarget",
    "RepositoryReference",
    "ScorerReference",
]
