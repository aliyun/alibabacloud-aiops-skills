# Machine inventory and unbinding

Scope: machine inventory/unbinding. See [Shared parameters](../../common/parameters.md) and [Exit codes](../../common/exit-codes.md).

## list-satellite-machines

### Scope

List machines bound to an agent.

### Steps

1. Verify target, account, and region; follow the group preflight checks.
2. Query; follow nextToken with unchanged conditions when returned.
3. Inspect returned fields. On failure, check coordinates and permissions.

#### Example

```bash
python3 scripts/starops.py resources list-satellite-machines --name <EMPLOYEE> --satellite-id <SAT_ID>
```

#### Parameters

| Parameter | Required | Type | Description |
| --- | --- | --- | --- |
| `--name` | Yes | String | Parent employee |
| `--satellite-id` | Yes | String | Agent ID |
| `--max-results` / `--next-token` | No | Integer / String | Pagination; unbinding verification needs the complete list |

### Results

- Provides cloud online state and machineId. Each agent supports at most one bound machine.
- Online does not prove extension usability; see [Extensions](../extensions.md).

### Limits and failure handling

- Read all pages for complete counts; check single machines by exact machineId.

## unbind-satellite-machine

### Scope

Unbind a machine from an agent.

### Steps

1. List targets and affected resources; verify authorized scope.
2. Execute below; use batch for multiple objects of the same type.
3. Query exact objects as described in Results to verify deletion/unbinding.

#### Example

```bash
python3 scripts/starops.py resources unbind-satellite-machine --name <EMPLOYEE> --satellite-id <SAT_ID> --machine-id <MACHINE_ID>
```

#### Parameters

| Parameter | Required | Type | Description |
| --- | --- | --- | --- |
| `--name` | Yes | String | Parent employee |
| `--satellite-id` | Yes | String | Agent ID |
| `--machine-id` | Yes | String | Machine to unbind, from list-satellite-machines |

### Results

- Normal return is this call's result.
- Verify target machineId absence in the **complete** list. Incomplete pagination is insufficient.

### Limits and failure handling

- List employee/Satellite/machine coordinates and impact; obtain specific confirmation. Unbinding stops cloud task delivery but does not stop local satellited. The user decides whether to stop services on the machine; see [satellited stop](client.md#satellited-stop).
