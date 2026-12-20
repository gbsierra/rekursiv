"""Re-export barrel for Configgle campaign, runtime, and eval building blocks.

The implementation is split into focused modules:

- ``campaigns.core.runtime_configs`` — budgets, Sagent, native & Trackinizer targets, KnowOp, RuntimeBinding.
- ``campaigns.core.campaign_configs`` — Campaign, IntegrationBinding, TreatmentSpec, PromptBlock, PromptProfile.
- ``campaigns.core.eval_config`` — ExecutionPlan, CampaignEval, executor/collector protocols & defaults.
- ``campaigns.core.local_runtime`` — treekle-backed factual data loaders (``allow_imports=False``).
"""

from campaigns.core.campaign_configs import (
    Campaign,
    IntegrationBinding,
    PromptBlock,
    PromptProfile,
    TreatmentSpec,
)
from campaigns.core.eval_config import (
    CampaignEval,
    CollectorProtocol,
    ExecutionPlan,
    ExecutorProtocol,
    NoOpExecutor,
    PassthroughCollector,
)
from campaigns.core.local_runtime import (
    InputRefData,
    LocalRuntimeData,
    load_local_runtime,
)
from campaigns.core.runtime_configs import (
    ExecutionBudget,
    KnowOpRuntime,
    NativeRuntimeTarget,
    RuntimeBinding,
    SagentSettings,
    TrackinizerTarget,
)

__all__ = [
    "Campaign",
    "CampaignEval",
    "CollectorProtocol",
    "ExecutionBudget",
    "ExecutionPlan",
    "ExecutorProtocol",
    "InputRefData",
    "IntegrationBinding",
    "KnowOpRuntime",
    "LocalRuntimeData",
    "NativeRuntimeTarget",
    "NoOpExecutor",
    "PassthroughCollector",
    "PromptBlock",
    "PromptProfile",
    "RuntimeBinding",
    "SagentSettings",
    "TrackinizerTarget",
    "TreatmentSpec",
    "load_local_runtime",
]
