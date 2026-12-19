"""Generic execution-budget resolution for native campaign adapters.

The campaign layer does not price or schedule native work.  It only resolves
the protocol's declared bounds so each native adapter can enforce the same
deadline and cost ceiling without every campaign reimplementing conversion
logic.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Mapping


_DURATION_SUFFIX = re.compile(r"^(?P<amount>\d+(?:\.\d+)?)\s*(?P<unit>[smh])$")


@dataclass(frozen=True, slots=True)
class ExecutionBudget:
    """Normalized bounds declared by an eval protocol."""

    max_duration_seconds: float | None = None
    max_cost_usd: float | None = None

    def __post_init__(self) -> None:
        for name, value in (
            ("max_duration_seconds", self.max_duration_seconds),
            ("max_cost_usd", self.max_cost_usd),
        ):
            if value is not None and value < 0:
                raise ValueError(f"{name} must not be negative")

    @classmethod
    def from_controls(
        cls,
        controls: Mapping[str, object],
        *,
        budget_usd: float | None = None,
    ) -> "ExecutionBudget":
        raw = controls.get("resource_budget", {})
        if raw is None:
            raw = {}
        if not isinstance(raw, Mapping):
            raise ValueError("eval controls.resource_budget must be a mapping")

        duration = _number(raw.get("max_duration_seconds"), "max_duration_seconds")
        cost = _number(raw.get("max_cost_usd"), "max_cost_usd")
        if budget_usd is not None:
            if budget_usd < 0:
                raise ValueError("eval budget_usd must not be negative")
            cost = budget_usd if cost is None else min(cost, budget_usd)
        return cls(max_duration_seconds=duration, max_cost_usd=cost)

    def bounded_duration(self, requested: object | None) -> float | None:
        """Return a requested duration, bounded by the protocol when present."""
        value = _number(requested, "time_limit")
        if value is None:
            return self.max_duration_seconds
        if self.max_duration_seconds is not None and value > self.max_duration_seconds:
            raise ValueError(
                "requested execution time exceeds eval max_duration_seconds: "
                f"{value} > {self.max_duration_seconds}"
            )
        return value


def _number(value: object | None, name: str) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool):
        raise ValueError(f"{name} must be a number")
    if isinstance(value, str) and ":" in value:
        try:
            parts = [float(part) for part in value.split(":")]
            if len(parts) == 2:
                result = parts[0] * 60 + parts[1]
            elif len(parts) == 3:
                result = parts[0] * 3600 + parts[1] * 60 + parts[2]
            else:
                raise ValueError
        except ValueError as error:
            raise ValueError(f"{name} must be seconds, H:M:S, or a unit duration") from error
    elif isinstance(value, str):
        match = _DURATION_SUFFIX.fullmatch(value.strip().lower())
        if match:
            amount = float(match.group("amount"))
            result = amount * {"s": 1, "m": 60, "h": 3600}[match.group("unit")]
        else:
            try:
                result = float(value)
            except ValueError as error:
                raise ValueError(f"{name} must be seconds, H:M:S, or a unit duration") from error
    else:
        try:
            result = float(value)
        except (TypeError, ValueError) as error:
            raise ValueError(f"{name} must be a number") from error
    if result < 0:
        raise ValueError(f"{name} must not be negative")
    return result


__all__ = ["ExecutionBudget"]
