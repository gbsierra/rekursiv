"""Evidence identity, manifests, and artifact persistence."""

from campaigns.core.evidence.artifacts import copy_if_exists, describe, write_json
from campaigns.core.evidence.manifests import write_manifest
from campaigns.core.evidence.revisions import git_revision, git_state, sha256
from campaigns.core.evidence.receipts import RunReceipt, load_receipts, merge_receipts
from campaigns.core.evidence.inputs import InputResolver, resolve_input, verify_input, verify_inputs

__all__ = [
    "copy_if_exists",
    "describe",
    "git_revision",
    "git_state",
    "sha256",
    "RunReceipt",
    "load_receipts",
    "merge_receipts",
    "verify_input",
    "verify_inputs",
    "InputResolver",
    "resolve_input",
    "write_json",
    "write_manifest",
]
