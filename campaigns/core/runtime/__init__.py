"""Campaign execution mechanics."""

from campaigns.core.runtime.execution import NativeRunOptions, run, run_native
from campaigns.core.runtime.integrations import IntegrationSpec, validate_integrations
from campaigns.core.runtime.pipeline import (
    CampaignExecution,
    CampaignPackage,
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

__all__ = [
    "IntegrationSpec",
    "NativeRunOptions",
    "run_native",
    "run",
    "validate_integrations",
    "CampaignExecution",
    "CampaignPackage",
    "EvalPackage",
    "NativeExecutor",
    "RuntimeBinding",
    "bind_runtime",
    "run_campaign",
    "PriMLExecutor",
    "native_sequence",
    "KnowOpExecutor",
    "load_runtime_binding",
    "DeploymentPreflightError",
    "validate_knowop_topology",
]
