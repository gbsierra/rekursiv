"""Resolve versioned prompt profiles into ordered prompt sources.

This module is intentionally outside the runtime package. Manifest loaders and
execution code must validate and resolve the same reusable prompt contract
without importing each other's package initializers.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml


@dataclass(frozen=True, slots=True)
class ResolvedPromptProfile:
    path: Path
    sources: tuple[Path, ...]
    separators: tuple[str, ...]
    block_ids: tuple[str, ...]
    block_kinds: tuple[str, ...]
    block_owners: tuple[str | None, ...]


def load_prompt_profile(path: Path) -> ResolvedPromptProfile:
    path = path.expanduser().resolve()
    if not path.is_file():
        raise FileNotFoundError(f"prompt profile does not exist: {path}")
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if data.get("schema") != "rekursiv.prompt_profile.v1":
        raise ValueError(f"unsupported prompt profile schema: {path}")
    raw_blocks = data.get("blocks")
    if raw_blocks is None:
        raw_prompts = data.get("prompts", [])
        if not isinstance(raw_prompts, list) or any(
            not isinstance(item, str) for item in raw_prompts
        ):
            raise ValueError(f"prompt profile prompts must be a list of paths: {path}")
        raw_blocks = [
            {"id": Path(item).stem, "kind": "extension", "path": item}
            for item in raw_prompts
        ]
    if not isinstance(raw_blocks, list) or any(
        not isinstance(item, dict) for item in raw_blocks
    ):
        raise ValueError(f"prompt profile blocks must be a list of mappings: {path}")

    sources: list[Path] = []
    separators: list[str] = []
    ids: list[str] = []
    kinds: list[str] = []
    owners: list[str | None] = []
    for block in raw_blocks:
        block_id = block.get("id")
        kind = block.get("kind")
        source = block.get("path")
        if not isinstance(block_id, str) or not block_id.strip():
            raise ValueError(f"prompt profile block needs an id: {path}")
        if kind not in {"policy", "topology", "role", "integration", "extension"}:
            raise ValueError(f"unsupported prompt profile block kind: {path}")
        owner = block.get("owner")
        if owner is not None and (not isinstance(owner, str) or not owner.strip()):
            raise ValueError(
                f"prompt profile block owner must be a non-empty string: {path}"
            )
        if not isinstance(source, str) or not source.strip():
            raise ValueError(f"prompt profile block needs a path: {path}")
        resolved = (path.parent / source).resolve()
        if not resolved.is_file():
            raise FileNotFoundError(f"prompt profile references missing file: {resolved}")
        separator = block.get("separator_before", "\n\n")
        if not isinstance(separator, str):
            raise ValueError(f"prompt profile block separator must be a string: {path}")
        sources.append(resolved)
        separators.append(separator)
        ids.append(block_id)
        kinds.append(kind)
        owners.append(owner)
    return ResolvedPromptProfile(
        path,
        tuple(sources),
        tuple(separators),
        tuple(ids),
        tuple(kinds),
        tuple(owners),
    )


__all__ = ["ResolvedPromptProfile", "load_prompt_profile"]
