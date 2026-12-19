"""Loader and validation for the canonical campaign.yaml contract."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Mapping

import yaml


@dataclass(frozen=True, slots=True)
class CampaignManifest:
    schema: str
    name: str
    description: str
    substrate_owner: str
    substrate_factory: str
    prompt: Path
    skills: tuple[Path, ...]
    input_manifest: Path
    execution: Mapping[str, object]
    authoritative_artifacts: tuple[Path, ...] = ()


def load_campaign_manifest(path: Path) -> CampaignManifest:
    """Load and validate one canonical declarative campaign package."""
    path = path.expanduser().resolve()
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(data, dict):
        raise ValueError(f"campaign manifest root must be a mapping: {path}")
    schema = str(data.get("schema", ""))
    if schema != "rekursiv.campaign.v1":
        raise ValueError(f"unsupported campaign schema {schema!r}: {path}")
    substrate = data.get("substrate")
    inputs = data.get("inputs")
    skills = data.get("skills", [])
    execution = data.get("execution", {})
    raw_artifacts = data.get("authoritative_artifacts", [])
    if not isinstance(substrate, dict) or not substrate.get("owner") or not substrate.get("factory"):
        raise ValueError(f"campaign substrate must declare owner and factory: {path}")
    if not isinstance(inputs, dict) or not inputs.get("manifest"):
        raise ValueError(f"campaign inputs must declare a manifest: {path}")
    if not isinstance(skills, list) or any(not isinstance(item, str) for item in skills):
        raise ValueError(f"campaign skills must be a list of paths: {path}")
    if not isinstance(raw_artifacts, list) or any(not isinstance(item, str) for item in raw_artifacts):
        raise ValueError(f"campaign authoritative_artifacts must be a list of paths: {path}")
    if not isinstance(execution, dict):
        raise ValueError(f"campaign execution must be a mapping: {path}")
    mode = execution.get("mode", "native_cli")
    if not isinstance(mode, str) or not mode.strip():
        raise ValueError(f"campaign execution.mode must be a non-empty string: {path}")
    supported_overrides = execution.get("supported_overrides", [])
    if not isinstance(supported_overrides, list) or any(
        not isinstance(item, str) or not item.strip() for item in supported_overrides
    ):
        raise ValueError(
            f"campaign execution.supported_overrides must be a list of strings: {path}"
        )
    artifact_policy = execution.get("artifact_policy", "log")
    if not isinstance(artifact_policy, str) or not artifact_policy.strip():
        raise ValueError(
            f"campaign execution.artifact_policy must be a non-empty string: {path}"
        )
    values = {
        "name": str(data.get("name", "")),
        "description": str(data.get("description", "")),
        "prompt": str(data.get("prompt", "")),
        "substrate_owner": str(substrate["owner"]),
        "substrate_factory": str(substrate["factory"]),
        "input_manifest": str(inputs["manifest"]),
    }
    missing = [key for key in ("name", "description", "prompt", "input_manifest") if not values[key]]
    if missing:
        raise ValueError(f"campaign manifest missing fields: {', '.join(missing)}")
    root = path.parent
    prompt = (root / values["prompt"]).resolve()
    skills_paths = tuple((root / skill).resolve() for skill in skills)
    input_manifest = (root / values["input_manifest"]).resolve()
    authoritative_artifacts = tuple((root / item).resolve() for item in raw_artifacts)
    path_checks = [
        ("prompt", prompt),
        *((f"skill {skill}", candidate) for skill, candidate in zip(skills, skills_paths)),
        ("input manifest", input_manifest),
    ]
    path_checks.extend(
        (f"authoritative artifact {artifact}", artifact)
        for artifact in authoritative_artifacts
    )
    missing_paths = [label for label, candidate in path_checks if not candidate.is_file()]
    if missing_paths:
        raise FileNotFoundError(f"campaign manifest references missing files: {', '.join(missing_paths)}")
    prompt_text = prompt.read_text(encoding="utf-8")
    unsupported = _unsupported_prompt_overrides(prompt_text, supported_overrides)
    if unsupported:
        raise ValueError(
            "campaign prompt requests native overrides not declared by its execution "
            f"contract: {', '.join(unsupported)}: {path}"
        )
    return CampaignManifest(
        schema=schema,
        name=values["name"],
        description=values["description"],
        substrate_owner=values["substrate_owner"],
        substrate_factory=values["substrate_factory"],
        prompt=prompt,
        skills=skills_paths,
        input_manifest=input_manifest,
        execution={
            **execution,
            "mode": mode,
            "supported_overrides": tuple(supported_overrides),
            "artifact_policy": artifact_policy,
        },
        authoritative_artifacts=authoritative_artifacts,
    )


def _unsupported_prompt_overrides(prompt: str, supported: list[str]) -> tuple[str, ...]:
    """Find Configgle fields a prompt asks agents to override without declaring."""
    import re

    declared = set(supported)
    found = {
        match.group(1)
        for match in re.finditer(r"--override\s+([A-Za-z_][A-Za-z0-9_.-]*)=", prompt)
    }
    return tuple(sorted(found - declared))


__all__ = ["CampaignManifest", "load_campaign_manifest"]
