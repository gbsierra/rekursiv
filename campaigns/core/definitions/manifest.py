"""Loader and validation for the canonical campaign.yaml contract."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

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
    if not isinstance(substrate, dict) or not substrate.get("owner") or not substrate.get("factory"):
        raise ValueError(f"campaign substrate must declare owner and factory: {path}")
    if not isinstance(inputs, dict) or not inputs.get("manifest"):
        raise ValueError(f"campaign inputs must declare a manifest: {path}")
    if not isinstance(skills, list) or any(not isinstance(item, str) for item in skills):
        raise ValueError(f"campaign skills must be a list of paths: {path}")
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
    missing_paths = [
        label
        for label, candidate in (
            ("prompt", prompt),
            *( (f"skill {skill}", candidate) for skill, candidate in zip(skills, skills_paths) ),
            ("input manifest", input_manifest),
        )
        if not candidate.is_file()
    ]
    if missing_paths:
        raise FileNotFoundError(f"campaign manifest references missing files: {', '.join(missing_paths)}")
    return CampaignManifest(
        schema=schema,
        name=values["name"],
        description=values["description"],
        substrate_owner=values["substrate_owner"],
        substrate_factory=values["substrate_factory"],
        prompt=prompt,
        skills=skills_paths,
        input_manifest=input_manifest,
    )


__all__ = ["CampaignManifest", "load_campaign_manifest"]
