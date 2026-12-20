"""Configgle campaign, treatment, integration, and prompt-profile specifications."""

from __future__ import annotations

from collections.abc import Callable, Mapping, MutableMapping, MutableSequence
from dataclasses import field
from pathlib import Path
from typing import Any

from configgle import Fig, Makeable


class Campaign:
    """Reusable autonomous research campaign definition."""

    class Config(Fig["Campaign"]):
        name: str = ""
        """Unique campaign identifier."""

        description: str = ""
        """Short summary of the campaign's research objective."""

        substrate_owner: str = ""
        """Native repository owning the substrate (e.g. 'priml')."""

        substrate_factory: str = ""
        """Dotted module:attribute path to the native substrate factory."""

        prompt: Path | None = None
        """Path to the campaign's primary prompt markdown."""

        skills: tuple[Path, ...] = ()
        """Paths to campaign-owned SKILL.md operating instructions."""

        input_manifest: Path | None = None
        """Path to the campaign's immutable input manifest."""

        authoritative_artifacts: tuple[Path, ...] = ()
        """Evidence-bearing artifacts required by the campaign."""

        execution_mode: str = "native_cli"
        """Execution mode identifier."""

        supported_overrides: tuple[str, ...] = ()
        """Allowlisted native Configgle override paths for this campaign."""

        artifact_policy: str = "log"
        """How native run artifacts are retained."""

    def __init__(self, config: Config) -> None:
        if not config.name.strip() or not config.description.strip():
            raise ValueError("campaign name and description must not be empty")
        if not config.substrate_owner.strip() or not config.substrate_factory.strip():
            raise ValueError(
                "campaign substrate_owner and substrate_factory must not be empty"
            )
        self.config = config
        self.name = config.name
        self.description = config.description
        self.substrate_owner = config.substrate_owner
        self.substrate_factory = config.substrate_factory


class IntegrationBinding:
    """Optional native integration attached to a treatment arm.

    Eval-specific wiring (environment variables and preflight checks) attaches
    via ``session_env_builder`` and ``preflight_check`` so ``campaigns/core``
    stays completely eval-agnostic.
    """

    class Config(Fig["IntegrationBinding"]):
        name: str = ""
        """Integration identifier (e.g. 'trackinizer.systemone')."""

        settings: MutableMapping[str, Any] = field(default_factory=dict)
        """Integration configuration mapping."""

        secret_names: tuple[str, ...] = ()
        """Names of environment secrets required by this integration."""

        factory: Callable[..., Any] | None = None
        """Optional callable factory implementing the integration."""

        session_env_builder: Callable[[Any], Mapping[str, str]] | None = None
        """Optional callable returning session env vars for an ExecutionPlan."""

        preflight_check: Callable[[Any], None] | None = None
        """Optional callable validating integration invariants before execution."""

    def __init__(self, config: Config) -> None:
        if not config.name.strip():
            raise ValueError("integration name must not be empty")
        self.config = config
        self.name = config.name
        self.settings = dict(config.settings)
        self.secret_names = config.secret_names
        self.factory = config.factory
        self.session_env_builder = config.session_env_builder
        self.preflight_check = config.preflight_check


class PromptBlock:
    """One ordered block inside a versioned prompt profile."""

    class Config(Fig["PromptBlock"]):
        id: str = ""
        """Stable block identifier within the profile."""

        kind: str = "extension"
        """Block kind: policy, topology, role, integration, or extension."""

        path: Path | None = None
        """Path to the markdown source file for this prompt block."""

        owner: str | None = None
        """Optional owning component/repository name."""

        separator_before: str = "\n\n"
        """Separator inserted before this block when rendering."""

    def __init__(self, config: Config) -> None:
        if not config.id.strip():
            raise ValueError("prompt block id must not be empty")
        if config.kind not in {"policy", "topology", "role", "integration", "extension"}:
            raise ValueError(f"unsupported prompt block kind: {config.kind!r}")
        if config.path is None:
            raise ValueError("prompt block path must be set")
        self.id = config.id
        self.kind = config.kind
        self.path = config.path
        self.owner = config.owner
        self.separator_before = config.separator_before


class PromptProfile:
    """Composable prompt profile replacing YAML block lists."""

    class Config(Fig["PromptProfile"]):
        name: str = ""
        """Logical profile identifier."""

        blocks: MutableSequence[Makeable[PromptBlock]] = field(default_factory=list)
        """Ordered prompt blocks composed into the rendered prompt."""

    def __init__(self, config: Config) -> None:
        self.name = config.name
        self.blocks = tuple(block.make() for block in config.blocks)

    @property
    def sources(self) -> tuple[Path, ...]:
        """Return the ordered prompt source file paths."""
        return tuple(block.path for block in self.blocks)


class TreatmentSpec:
    """One system variant compared inside a CampaignEval."""

    class Config(Fig["TreatmentSpec"]):
        name: str = ""
        """Treatment arm identifier (e.g. 'baseline', 'systemone')."""

        description: str = ""
        """Short description of what this treatment changes."""

        target_name: str | None = None
        """Logical target key selected from RuntimeBinding.targets."""

        prompt: Path | None = None
        """Optional treatment-specific prompt file."""

        prompt_profile: Makeable[PromptProfile] | None = None
        """Optional treatment-specific Configgle PromptProfile."""

        changes: MutableMapping[str, Any] = field(default_factory=dict)
        """Structured summary of the controlled change."""

        integrations: MutableSequence[Makeable[IntegrationBinding]] = field(
            default_factory=list
        )
        """Integrations enabled for this treatment arm."""

    def __init__(self, config: Config) -> None:
        if not config.name.strip() or not config.description.strip():
            raise ValueError("treatment name and description must not be empty")
        self.config = config
        self.name = config.name
        self.description = config.description
        self.target_name = config.target_name
        self.changes = dict(config.changes)
        self.integrations = tuple(item.make() for item in config.integrations)


__all__ = [
    "Campaign",
    "IntegrationBinding",
    "PromptBlock",
    "PromptProfile",
    "TreatmentSpec",
]
