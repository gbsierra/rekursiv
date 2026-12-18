"""Canonical evaluation reporting namespace."""

from campaigns.core.evaluation.reports import EvalReport, build_report

__all__ = [
    "EvalReport",
    "build_report",
]
from campaigns.core.evaluation.reports import EvalReport, build_report, write_report

__all__ = ["EvalReport", "build_report", "write_report"]
