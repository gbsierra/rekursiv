"""Campaign execution mechanics."""

from campaigns.core.runtime.execution import NativeRunOptions, run, run_native
from campaigns.core.runtime.integrations import IntegrationSpec, validate_integrations
from campaigns.core.runtime.pipeline import (
    CampaignExecution,
    CampaignPackage,
    ResolvedExecution,
    EvalPackage,
    NativeExecutor,
    RuntimeBinding,
    bind_runtime,
    run_campaign,
)
from campaigns.core.runtime.native import KnowOpExecutor, PriMLExecutor, native_sequence
from campaigns.core.adapters.runtime_manifest import load_runtime_binding
from campaigns.core.adapters.trackinizer import TrackinizerLifecycleAdapter
from campaigns.core.runtime.preflight import DeploymentPreflightError, validate_knowop_topology
from campaigns.core.runtime.lifecycle import run_target_phases
from campaigns.core.runtime.results import (
    ExecutionResult,
    ResultCollector,
    normalize_execution_result,
)
from campaigns.core.runtime.budget import ExecutionBudget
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

__all__ = [
    "IntegrationSpec",
    "NativeRunOptions",
    "run_native",
    "run",
    "validate_integrations",
    "CampaignExecution",
    "CampaignPackage",
    "ResolvedExecution",
    "EvalPackage",
    "NativeExecutor",
    "RuntimeBinding",
    "bind_runtime",
    "run_campaign",
    "PriMLExecutor",
    "native_sequence",
    "KnowOpExecutor",
    "load_runtime_binding",
    "TrackinizerLifecycleAdapter",
    "DeploymentPreflightError",
    "validate_knowop_topology",
    "ExecutionBudget",
    "TargetEndpoint",
    "TargetArtifactCollection",
    "TargetExecutionContext",
    "TargetIdentity",
    "TargetInspection",
    "TargetPreflight",
    "TargetPreparation",
    "TargetRestoration",
    "run_target_phases",
    "ExecutionResult",
    "ResultCollector",
    "normalize_execution_result",
]
