"""Canonical integration-definition import path."""

"""Declarative integration requirements for campaign packages."""

from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Mapping


@dataclass(frozen=True)
class IntegrationSpec:
    """One enabled integration and its non-secret configuration."""

    name: str
    settings: Mapping[str, str | int | bool | tuple[str, ...]] = field(default_factory=dict)
    secret_names: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        name = self.name.strip()
        if not name:
            raise ValueError("integration name must not be empty")
        if name != self.name:
            object.__setattr__(self, "name", name)
        if any(not item.strip() for item in self.secret_names):
            raise ValueError("integration secret names must not be empty")
        object.__setattr__(self, "settings", MappingProxyType(dict(self.settings)))


__all__ = ["IntegrationSpec"]

__all__ = ["IntegrationSpec"]
