"""Small, deterministic evidence manifests for reusable campaigns."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
import json

from campaigns.core.evidence.artifacts import copy_if_exists, describe, write_json


def write_manifest(
    destination: Path,
    *,
    campaign_id: str,
    artifacts: Mapping[str, Path],
    metadata: Mapping[str, Any] | None = None,
) -> Path:
    """Write one manifest linking campaign artifacts without copying them.

    The manifest records hashes and paths. It does not duplicate large logs or
    journals, and it never serializes credential-bearing environment values.
    """
    destination = destination.expanduser().resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    root = destination.parent
    payload = {
        "schema": "rekursiv.research_campaign.evidence.v1",
        "campaign_id": campaign_id,
        "created_at": datetime.now(UTC).isoformat(),
        "metadata": dict(metadata or {}),
        "artifacts": {
            name: describe(path, root=root) for name, path in sorted(artifacts.items())
        },
    }
    destination.write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return destination


__all__ = ["write_manifest", "describe", "copy_if_exists", "write_json"]
