"""References to native implementations used by benchmark packages."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ScorerReference:
    """A named scorer owned by a benchmark or native repository."""

    owner: str
    name: str
    revision: str | None = None

    def __post_init__(self) -> None:
        if not self.owner.strip() or not self.name.strip():
            raise ValueError("scorer reference owner and name must not be empty")
        if self.revision is not None and not self.revision.strip():
            raise ValueError("scorer reference revision must not be empty")


__all__ = ["ScorerReference"]
