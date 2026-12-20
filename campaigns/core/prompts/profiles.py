"""Configgle-native versioned prompt profiles.

Replaces ``profiles/*.v1.yaml`` with composable Python factories.
``systemone_aircopbench_v1()`` starts from ``research_swarm_v1()`` and appends
only its role blocks (zero duplication).
"""

from __future__ import annotations

from pathlib import Path

from campaigns.core.configs import PromptBlock, PromptProfile

_PROMPTS_DIR = Path(__file__).resolve().parent
_BLOCKS_DIR = _PROMPTS_DIR / "blocks"
_REPO_ROOT = _PROMPTS_DIR.parents[2]
_SYS1_ROLES_DIR = (
    _REPO_ROOT / "evals" / "systemone_aircopbench" / "prompts" / "roles"
)


def _block(
    block_id: str,
    kind: str,
    path: Path,
    *,
    owner: str | None = None,
    separator_before: str = "\n\n",
) -> PromptBlock.Config:
    cfg = PromptBlock.Config()
    cfg.id = block_id
    cfg.kind = kind
    cfg.path = path
    cfg.owner = owner
    cfg.separator_before = separator_before
    return cfg


def research_swarm_v1() -> PromptProfile.Config:
    """Shared proven research-swarm prompt profile."""
    cfg = PromptProfile.Config()
    cfg.name = "research-swarm.v1"
    cfg.blocks = [
        _block(
            "recursive_swarm.v1",
            "topology",
            _BLOCKS_DIR / "topologies" / "recursive_swarm.v1.md",
        ),
        _block(
            "execution_coordinator.v1",
            "policy",
            _BLOCKS_DIR / "policies" / "execution_coordinator.v1.md",
        ),
        _block(
            "native_evidence.v1",
            "integration",
            _BLOCKS_DIR / "integrations" / "trackinizer" / "native_evidence.v1.md",
            owner="trackinizer",
        ),
        _block(
            "deadline.v1",
            "policy",
            _BLOCKS_DIR / "policies" / "deadline.v1.md",
        ),
    ]
    return cfg


def systemone_aircopbench_v1() -> PromptProfile.Config:
    """System One × AirCopBench profile extending ``research_swarm_v1()``."""
    cfg = research_swarm_v1()
    cfg.name = "systemone-aircopbench.v1"
    cfg.blocks.extend(
        [
            _block(
                "systemone_context.v1",
                "role",
                _SYS1_ROLES_DIR / "systemone_context.v1.md",
            ),
            _block(
                "recursive_verifier_swarm.v1",
                "topology",
                _SYS1_ROLES_DIR / "recursive_verifier_swarm.v1.md",
                separator_before="\n",
            ),
            _block(
                "verifier_invention.v1",
                "role",
                _SYS1_ROLES_DIR / "verifier_invention.v1.md",
                separator_before="\n",
            ),
            _block(
                "verifier_lane.v1",
                "role",
                _SYS1_ROLES_DIR / "verifier_lane.v1.md",
                separator_before="\n",
            ),
            _block(
                "verifier_specification.v1",
                "role",
                _SYS1_ROLES_DIR / "verifier_specification.v1.md",
                separator_before="\n",
            ),
            _block(
                "verifier_advisory_evidence.v1",
                "role",
                _SYS1_ROLES_DIR / "verifier_advisory_evidence.v1.md",
                separator_before="\n",
            ),
            _block(
                "decision_receipts.v1",
                "policy",
                _SYS1_ROLES_DIR / "decision_receipts.v1.md",
                separator_before="\n",
            ),
        ]
    )
    return cfg


__all__ = ["research_swarm_v1", "systemone_aircopbench_v1"]
