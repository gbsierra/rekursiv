"""Reusable Oscillator campaign definition built with Configgle."""

from __future__ import annotations

from pathlib import Path

from campaigns.core.configs import Campaign

_CAMPAIGN_DIR = Path(__file__).resolve().parent


def oscillator() -> Campaign.Config:
    """Return the canonical Oscillator objective campaign configuration."""
    cfg = Campaign.Config()
    cfg.name = "oscillator"
    cfg.description = (
        "Bounded autonomous research campaign for PriML's Oscillator workload."
    )
    cfg.substrate_owner = "priml"
    cfg.substrate_factory = "priml.baselines.oscillator.experiments:exp031"
    cfg.prompt = _CAMPAIGN_DIR / "prompts" / "campaign.md"
    cfg.skills = (_CAMPAIGN_DIR / "skills" / "record-experiment" / "SKILL.md",)
    cfg.input_manifest = _CAMPAIGN_DIR / "inputs" / "manifest.yaml"
    cfg.authoritative_artifacts = (_CAMPAIGN_DIR / "candidate-catalog.yaml",)
    cfg.supported_overrides = ()
    cfg.artifact_policy = "process_log_and_trackinizer_receipt"
    return cfg


__all__ = ["oscillator"]
