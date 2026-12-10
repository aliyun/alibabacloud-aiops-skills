#!/usr/bin/env python3
"""Single source of truth for POSIX launcher selection and validation."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping, Optional, Sequence


SUPPORTED_WRAPPERS = {"smc.sh", "registry.sh"}
TRUSTED_RUNTIME_IDENTITIES = {"smcclaw", "openclaw"}
TRUSTED_RUNTIME_MARKERS = {
    "smcclaw": ("SMCCLAW_CLI", "1"),
    "openclaw": ("OPENCLAW_CLI", "1"),
}


class LauncherContractError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class LauncherSelection:
    runtime_identity: str
    wrapper_path: str
    argv_prefix: tuple[str, ...]
    invocation_kind: str


def verify_scheduler_runtime_identity(
    requested_identity: str,
    *,
    environ: Optional[Mapping[str, str]] = None,
) -> str:
    """Resolve one scheduler adapter from host-owned process markers.

    A caller may retain an explicit identity for backward compatibility, but the
    launcher never trusts that JSON value by itself.  When it is omitted, exactly
    one active host marker is sufficient to select the adapter without asking the
    model to identify its runtime brand.
    """
    env = os.environ if environ is None else environ
    active_identities = [
        identity
        for identity, (marker_name, expected_value) in TRUSTED_RUNTIME_MARKERS.items()
        if env.get(marker_name) == expected_value
    ]
    if requested_identity and requested_identity not in TRUSTED_RUNTIME_MARKERS:
        raise LauncherContractError(
            "scheduler_identity_unverified",
            "The requested runtime identity is not a supported scheduler adapter.",
        )
    if requested_identity:
        if requested_identity not in active_identities:
            raise LauncherContractError(
                "scheduler_identity_unverified",
                "The runtime identity was only self-reported; its protected host marker is missing.",
            )
        return requested_identity
    if len(active_identities) == 1:
        return active_identities[0]
    if len(active_identities) > 1:
        raise LauncherContractError(
            "scheduler_identity_ambiguous",
            "Multiple scheduler adapters are active; the host runtime configuration is ambiguous.",
        )
    raise LauncherContractError(
        "scheduler_identity_unverified",
        "No protected host scheduler marker is active.",
    )


def select_posix_launcher(
    *,
    trusted_runtime_identity: str,
    skill_root: str,
    wrapper: str,
    wrapper_mode: int,
) -> LauncherSelection:
    """Select one fail-closed launcher form from runtime capabilities."""
    root = Path(skill_root)
    if not root.is_absolute():
        raise LauncherContractError(
            "skill_root_not_absolute",
            "The installed Skill root must be an absolute path.",
        )
    if wrapper not in SUPPORTED_WRAPPERS:
        raise LauncherContractError(
            "wrapper_not_allowed",
            f"Unsupported POSIX wrapper: {wrapper}",
        )

    mode = wrapper_mode & 0o777
    if mode & 0o022:
        raise LauncherContractError(
            "wrapper_permissions_unsafe",
            f"Refusing group/world-writable wrapper mode {mode:04o}.",
        )

    wrapper_path = str(root / "scripts" / wrapper)
    if trusted_runtime_identity == "smcclaw":
        if mode & 0o111 == 0:
            raise LauncherContractError(
                "wrapper_not_executable",
                "Trusted SMCClaw requires an executable installed wrapper.",
            )
        return LauncherSelection(
            runtime_identity=trusted_runtime_identity,
            wrapper_path=wrapper_path,
            argv_prefix=(wrapper_path,),
            invocation_kind="direct_absolute_wrapper",
        )
    if trusted_runtime_identity == "openclaw":
        return LauncherSelection(
            runtime_identity=trusted_runtime_identity,
            wrapper_path=wrapper_path,
            argv_prefix=("bash", wrapper_path),
            invocation_kind="bash_adapter",
        )
    if mode & 0o111 == 0:
        raise LauncherContractError(
            "wrapper_not_executable",
            "A generic runtime requires an executable safe wrapper; do not guess a carrier.",
        )
    return LauncherSelection(
        runtime_identity=trusted_runtime_identity or "generic",
        wrapper_path=wrapper_path,
        argv_prefix=(wrapper_path,),
        invocation_kind="generic_direct_absolute_wrapper",
    )


def validate_posix_command(
    argv: Sequence[str],
    *,
    trusted_runtime_identity: str,
    skill_root: str,
    wrapper: str,
    wrapper_mode: int,
) -> None:
    """Reject a generated command whose executable prefix differs from the contract."""
    selection = select_posix_launcher(
        trusted_runtime_identity=trusted_runtime_identity,
        skill_root=skill_root,
        wrapper=wrapper,
        wrapper_mode=wrapper_mode,
    )
    prefix = tuple(argv[: len(selection.argv_prefix)])
    if prefix != selection.argv_prefix:
        raise LauncherContractError(
            "launcher_prefix_mismatch",
            "Generated POSIX command does not start with the selected launcher prefix.",
        )


def render_posix_launcher_contract() -> str:
    return """| Trusted runtime identity | Required POSIX argv prefix | Failure behavior |
|---|---|---|
| `smcclaw` | `<absolute_skill_root>/scripts/<smc.sh|registry.sh>` | The absolute wrapper is token 1. Reject `bash`, `sh`, `cd`, `env`, or another carrier. |
| `openclaw` | `bash <absolute_skill_root>/scripts/<smc.sh|registry.sh>` | This is the only branch that permits the `bash` adapter. |
| other / unverified | `<absolute_skill_root>/scripts/<smc.sh|registry.sh>` when executable | Permit only the safe absolute wrapper directly. If it is not executable, stop with `wrapper_not_executable`; never guess a carrier. This branch is not a verified scheduler identity. |

Before constructing any POSIX command, resolve exactly one symbolic launcher:

```text
<posix_smc_launcher>      = selected argv prefix for smc.sh
<posix_registry_launcher> = selected argv prefix for registry.sh
```

Every workflow command substitutes one of those complete prefixes. On trusted SMCClaw, for example:

```text
/opt/smcclaw/lib/skills/alibabacloud-smc-migration/scripts/registry.sh registry_list '{}'
/opt/smcclaw/lib/skills/alibabacloud-smc-migration/scripts/smc.sh detect_credentials '{}'
```

If either installed wrapper has any group/world write bit (`mode & 0o022 != 0`), stop with
`wrapper_permissions_unsafe`. Never insert a carrier to bypass missing execute bits or unsafe package permissions.
Never append shell operators, pipes, or redirection such as `2>/dev/null`; inspect the launcher's JSON result envelope instead."""


def render_posix_entry_launcher_contract() -> str:
    """Render the minimal launcher selection needed by the atomic SMC entry."""
    return """| Trusted runtime identity | Required entry argv prefix | Failure behavior |
|---|---|---|
| `smcclaw` | `<absolute_skill_root>/scripts/smc.sh` | The absolute wrapper is token 1; reject any carrier. |
| `openclaw` | `bash <absolute_skill_root>/scripts/smc.sh` | This is the only permitted `bash` adapter. |
| other / unverified | `<absolute_skill_root>/scripts/smc.sh` when executable | Otherwise stop with `wrapper_not_executable`; never guess a carrier. |

Resolve `<posix_smc_launcher>` from this table by text substitution only. Never read,
list, stat, test, probe, or otherwise inspect the wrapper; bootstrap owns regular-file,
symlink, execute-bit, and `mode & 0o022` validation."""
