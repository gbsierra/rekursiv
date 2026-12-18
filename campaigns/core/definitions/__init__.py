"""Canonical campaign-level definition namespaces."""

from campaigns.core.definitions.integrations import IntegrationSpec
from campaigns.core.definitions.native import (
    FactoryReference,
    NativeReference,
    RepositoryReference,
    ScorerReference,
)
from campaigns.core.definitions.benchmark import BenchmarkComponent, BenchmarkDefinition
from campaigns.core.definitions.eval import EvalDefinition, TreatmentBinding, TreatmentDefinition
from campaigns.core.definitions.inputs import InputRef
from campaigns.core.definitions.manifest import CampaignManifest, load_campaign_manifest
from campaigns.core.definitions.loaders import load_benchmark, load_eval, load_input_refs, load_treatment

__all__ = [
    "IntegrationSpec",
    "FactoryReference",
    "BenchmarkComponent",
    "BenchmarkDefinition",
    "CampaignManifest",
    "EvalDefinition",
    "TreatmentBinding",
    "NativeReference",
    "InputRef",
    "load_campaign_manifest",
    "load_benchmark",
    "load_eval",
    "load_input_refs",
    "load_treatment",
    "RepositoryReference",
    "ScorerReference",
    "TreatmentDefinition",
]
