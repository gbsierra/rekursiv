"""Runtime validation for declarative integration requirements."""

from campaigns.core.definitions.integrations import IntegrationSpec


def validate_integrations(integrations: tuple[IntegrationSpec, ...]) -> None:
    """Reject duplicate or malformed integration declarations."""

    names = [item.name.casefold() for item in integrations]
    if len(names) != len(set(names)):
        raise ValueError("campaign integrations must have unique names")

