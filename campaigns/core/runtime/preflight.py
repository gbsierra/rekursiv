"""Deployment preflight checks shared by native campaign executors.

The campaign layer does not provision KnowOp or Trackinizer.  It does, however,
own the contract that must be true before a native session is created.  In
particular, a remote KnowOp host cannot see the operator's local checkout or a
loopback Trackinizer URL unless the deployment explicitly arranged that.
"""

from __future__ import annotations

from typing import Any
from urllib.parse import urlsplit


class DeploymentPreflightError(RuntimeError):
    """The selected native deployment cannot run this campaign safely."""


def validate_knowop_topology(*, runtime: Any, target: Any | None) -> None:
    """Reject remote launches that still point at local-only resources.

    KnowOp owns host placement and file transfer.  Rekursiv therefore does not
    copy a repository or invent a transport here; it fails before a model call
    when the operator has selected a remote host without declaring a host-side
    checkout, or when Sagent would be unable to reach the selected Trackinizer.
    """
    values = runtime.values
    host = values.get("knowop_host")
    if not host:
        return

    if not values.get("knowop_remote_cwd"):
        raise DeploymentPreflightError(
            "remote KnowOp execution requires an explicit host-side cwd; "
            "stage the campaign on the host and set knowop_remote_cwd"
        )

    url = getattr(target, "url", None)
    if url:
        parsed = urlsplit(url)
        if (
            parsed.hostname in {"localhost", "127.0.0.1", "::1"}
            and values.get("knowop_network_scope") != "loopback"
        ):
            raise DeploymentPreflightError(
                "remote KnowOp execution cannot reach the Trackinizer loopback URL "
                f"{url!r}; declare network_scope=loopback for a co-located target "
                "or provide a routable URL"
            )

    session_environment = getattr(runtime, "session_environment", {})
    local_paths = [
        f"{name}={value}"
        for name, value in session_environment.items()
        if isinstance(value, str) and value.startswith(("/home/", "/mnt/", "/tmp/"))
    ]
    if local_paths and values.get("knowop_filesystem_scope") != "shared":
        raise DeploymentPreflightError(
            "remote KnowOp session contains local-only paths: "
            + ", ".join(local_paths)
            + "; declare filesystem_scope=shared only when the selected host "
            "really shares this filesystem"
        )


__all__ = ["DeploymentPreflightError", "validate_knowop_topology"]
