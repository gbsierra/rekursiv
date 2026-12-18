"""Reusable mechanics for bounded Rekursiv research campaigns."""

from campaigns.core.evidence import (
    InputResolver,
    git_revision,
    git_state,
    load_receipts,
    merge_receipts,
    resolve_input,
    sha256,
    verify_input,
    verify_inputs,
    write_manifest,
)
from campaigns.core.definitions.integrations import IntegrationSpec
from campaigns.core.runtime.integrations import validate_integrations
from campaigns.core.adapters.knowop import KnowOpRunResult, KnowOpRunSpec, run_knowop
from campaigns.core.adapters.trackinizer import (
    TrackinizerTarget,
    inspect_trackinizer_target,
    probe_trackinizer_server,
)
from campaigns.core.runtime.execution import NativeRunOptions, run, run_native
from campaigns.core.adapters.priml import NativeExperimentRef, NativeRunArtifacts, build_native_command
from campaigns.core.runtime.pipeline import (
    CampaignExecution,
    CampaignContext,
    CampaignPackage,
    EvalPackage,
    NativeExecutor,
    RuntimeBinding,
    bind_runtime,
    run_campaign,
)
from campaigns.core.runtime.native import KnowOpExecutor, PriMLExecutor, native_sequence
from campaigns.core.runtime.native_runtime import validate_native_runtime, validate_native_runtimes
from campaigns.core.definitions.native import NativeRuntimeTarget
from campaigns.core.evaluation.reports import EvalReport, build_report, write_report
from campaigns.core.adapters.trackinizer_runtime import load_runtime_binding
from campaigns.core.definitions.loaders import (
    load_benchmark,
    load_eval,
    load_input_refs,
    load_treatment,
)
from campaigns.core.definitions.inputs import InputRef

__all__ = [
    "NativeExperimentRef",
    "NativeRunArtifacts",
    "IntegrationSpec",
    "build_native_command",
    "NativeRunOptions",
    "run_native",
    "git_revision",
    "git_state",
    "KnowOpRunResult",
    "KnowOpRunSpec",
    "run_knowop",
    "TrackinizerTarget",
    "inspect_trackinizer_target",
    "probe_trackinizer_server",
    "run",
    "CampaignExecution",
    "CampaignContext",
    "CampaignPackage",
    "EvalPackage",
    "NativeExecutor",
    "RuntimeBinding",
    "bind_runtime",
    "run_campaign",
    "PriMLExecutor",
    "native_sequence",
    "KnowOpExecutor",
    "NativeRuntimeTarget",
    "validate_native_runtime",
    "validate_native_runtimes",
    "load_runtime_binding",
    "sha256",
    "write_manifest",
    "verify_input",
    "verify_inputs",
    "InputResolver",
    "resolve_input",
    "load_receipts",
    "merge_receipts",
    "EvalReport",
    "build_report",
    "write_report",
    "validate_integrations",
    "load_benchmark",
    "load_eval",
    "load_input_refs",
    "load_treatment",
    "InputRef",
]
