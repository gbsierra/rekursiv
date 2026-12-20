"""Campaign execution helpers."""

from campaigns.core.adapters.trackinizer import TrackinizerLifecycleAdapter
from campaigns.core.runtime.capabilities import (
    TargetArtifactCollection,
    TargetEndpoint,
    TargetExecutionContext,
    TargetIdentity,
    TargetInspection,
    TargetPreflight,
    TargetPreparation,
    TargetRestoration,
)
from campaigns.core.runtime.execution import NativeRunOptions, run, run_native
from campaigns.core.runtime.integrations import IntegrationSpec, validate_integrations
from campaigns.core.runtime.lifecycle import run_target_phases
from campaigns.core.runtime.results import (
    ExecutionResult,
    ResultCollector,
    normalize_execution_result,
)

__all__ = [
    "ExecutionResult",
    "IntegrationSpec",
    "NativeRunOptions",
    "ResultCollector",
    "TargetArtifactCollection",
    "TargetEndpoint",
    "TargetExecutionContext",
    "TargetIdentity",
    "TargetInspection",
    "TargetPreflight",
    "TargetPreparation",
    "TargetRestoration",
    "TrackinizerLifecycleAdapter",
    "normalize_execution_result",
    "run",
    "run_native",
    "run_target_phases",
    "validate_integrations",
]
