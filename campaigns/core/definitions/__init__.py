"""Canonical campaign-level definition namespaces."""

from campaigns.core.definitions.integrations import IntegrationSpec
from campaigns.core.definitions.native import (
    FactoryReference,
    NativeReference,
    RepositoryReference,
)
from campaigns.core.definitions.eval import EvalDefinition, TreatmentBinding, TreatmentDefinition
from campaigns.core.definitions.inputs import InputRef
from campaigns.core.definitions.manifest import CampaignManifest, load_campaign_manifest
from campaigns.core.definitions.campaign_loaders import load_eval, load_input_refs, load_treatment

__all__ = [
    "IntegrationSpec",
    "FactoryReference",
    "CampaignManifest",
    "EvalDefinition",
    "TreatmentBinding",
    "NativeReference",
    "InputRef",
    "load_campaign_manifest",
    "load_eval",
    "load_input_refs",
    "load_treatment",
    "RepositoryReference",
    "TreatmentDefinition",
]
