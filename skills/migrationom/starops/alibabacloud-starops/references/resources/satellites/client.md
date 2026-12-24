# Local client and services

Scope: local client/services. See [Shared parameters](../../common/parameters.md) and [Exit codes](../../common/exit-codes.md).

## satellited check

### Scope

Generate a target-machine environment report without judging preflight success or selecting an installation mode.

### Steps

1. Run below on the target machine and read installation, process, and environment reports.
2. To decide whether later actions can proceed, follow checks.md for that action.
3. Report successful report retrieval separately from satisfied prerequisites.

#### Example

```bash
python3 scripts/starops.py resources satellited check
```

#### Parameters

| Parameter | Required | Type | Description |
| --- | --- | --- | --- |
| `--timeout` | No | Integer seconds | Override local command timeout |
| `--help` | No | Switch | Show actions and parameters |

### Results

- Reports client presence, platform, architecture, user, and root/sudo availability. Success means report retrieval. Top-level check --group satellited judges local prerequisites. Neither checks service version (top-level version=null, unverified).
- status -json may report a client-provided version; this does not replace independent version verification or cloud online checks.

### Limits and failure handling

- The report describes local state. Use cloud/local preflight checks below to judge later actions; see [checks.md](../../checks.md):

```bash
python3 scripts/starops.py check --group satellited
```

- Local actions never read cloud scope and need no profile/region.

## satellited status

### Scope

Read actual satellited installation mode and runtime state on the target machine.

### Steps

1. Verify the target machine and user/system instance.
2. Execute below. Use data-dir to locate the intended installation when both coexist.
3. Judge local state from returned process/installation information.

#### Example

```bash
python3 scripts/starops.py resources satellited status --mode user
```

#### Parameters

| Parameter | Required | Type | Description |
| --- | --- | --- | --- |
| `--mode` | Yes | user/system | Expected mode, compared with actual state; never selected automatically |
| `--data-dir` | No | Directory | status only; target another installation, such as /var/lib/satellited. Read-only, no sudo |
| `--timeout` | No | Integer seconds | Step timeout, default 60 seconds |

### Results

- Returns actual mode, requested_mode, and mode_matches. Requesting user does not make an existing system installation user-level.
- Unreadable structured state returns service_status_unavailable (5); unverifiable mode returns installation_mode_unknown (5). Never infer actual installation from requested mode.

### Limits and failure handling

- With two installations, CLI default status may prefer the user instance. Use data-dir explicitly; a default-instance mismatch is not evidence of missing administrator permissions.

## satellited start

### Scope

Start the target machine's satellited service.

### Steps

1. Verify machine, mode, and authorized scope.
2. Start the instance with the command below.
3. Verify the process with status, then cloud access using machine inventory.

#### Example

```bash
python3 scripts/starops.py resources satellited start --mode user
```

#### Parameters

| Parameter | Required | Type | Description |
| --- | --- | --- | --- |
| `--mode` | Yes | user/system | Expected mode; must match actual installation |
| `--timeout` | No | Integer seconds | Step timeout, default 60 seconds |

### Results

- Before service changes, scripts read status -json. Mode mismatch returns installation_mode_mismatch; explicit absence returns installation_not_found (both 5). No automatic mode switching.
- system uses sudo -n for the official client, failing immediately if a password is needed. user uses no sudo.
- Verify local service with satellited status and cloud online state with list-satellite-machines separately.
- For unknown outcomes, query status before resending.

### Limits and failure handling

- Service actions change local state only, preserving cloud agent/extension definitions. data-dir is unsupported for start/stop/restart to avoid targeting another instance.

## satellited stop

### Scope

Stop the target machine's satellited service.

### Steps

1. List affected tasks/extensions and obtain explicit confirmation for stopping.
2. Stop the specified instance below.
3. Verify with status and explain that cloud configuration remains.

#### Example

```bash
python3 scripts/starops.py resources satellited stop --mode user
```

#### Parameters

| Parameter | Required | Type | Description |
| --- | --- | --- | --- |
| `--mode` | Yes | user/system | Expected mode; must match actual installation |
| `--timeout` | No | Integer seconds | Step timeout, default 60 seconds |

### Results

- Read actual status before changes; unknown/mismatched mode or absent installation prevents execution (5).
- Stopping makes the cloud machine offline. Verify local state using status and cloud state using list-satellite-machines.

### Limits and failure handling

- Stopping interrupts all tasks on that agent and needs explicit user confirmation. Do not stop merely to troubleshoot first.

## satellited restart

### Scope

Restart the target machine's satellited service.

### Steps

1. Verify instance and agent configRevision; establish necessity and authorization.
2. Restart below.
3. Verify runtime and applied configuration with status and machine inventory.

#### Example

```bash
python3 scripts/starops.py resources satellited restart --mode user
```

#### Parameters

| Parameter | Required | Type | Description |
| --- | --- | --- | --- |
| `--mode` | Yes | user/system | Expected mode; must match actual installation |
| `--timeout` | No | Integer seconds | Step timeout, default 60 seconds |

### Results

- Preflight state rules match [Start](#satellited-start). Restart does not prove extension readiness; follow [Shared verification order](../extensions.md#shared-verification-order).

### Limits and failure handling

- Check whether agent configRevision is applied before restarting repeatedly to apply extension configuration.
