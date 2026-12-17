"""References and command construction for native PriML experiments.

PriML owns experiment configuration, execution, metrics, checkpoints, and
scoring. This module only identifies a native factory and builds the command
that PriML already supports.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from campaigns.core.definitions.native import FactoryReference

__all__ = [
    "NativeExperimentRef",
    "NativeRunArtifacts",
    "build_native_command",
]


@dataclass(frozen=True, slots=True)
class NativeExperimentRef:
    """A PriML-owned factory plus typed Configgle overrides.

    The factory is stored in Rekursiv's ``module:attribute`` form so manifests
    can be read without importing PriML.  PriML's CLI uses dotted references;
    :func:`build_native_command` performs that mechanical conversion at launch.
    """

    factory: FactoryReference
    overrides: tuple[str, ...] = ()

    def cli_factory(self) -> str:
        """Return the dotted factory syntax accepted by ``python -m priml``."""
        return self.factory.name.replace(":", ".", 1)


@dataclass(frozen=True, slots=True)
class NativeRunArtifacts:
    """References to artifacts emitted by PriML, not a second result model."""

    run_dir: Path
    log: Path | None = None
    config: Path | None = None
    metrics: Path | None = None
    results: Path | None = None
    checkpoints: Path | None = None


def build_native_command(
    python: Path,
    experiment: NativeExperimentRef,
) -> list[str]:
    """Build PriML's public launcher command without executing it."""
    command = [str(python), "-m", "priml", experiment.cli_factory()]
    for override in experiment.overrides:
        command.extend(("--override", override))
    return command

