"""Typed reference records for campaigns."""

from campaigns.core.definitions.inputs import InputRef
from campaigns.core.definitions.integrations import IntegrationSpec
from campaigns.core.definitions.native import (
    FactoryReference,
    NativeReference,
    NativeRuntimeTarget,
    RepositoryReference,
)

__all__ = [
    "FactoryReference",
    "InputRef",
    "IntegrationSpec",
    "NativeReference",
    "NativeRuntimeTarget",
    "RepositoryReference",
]
