# Scenario: Rebuild configuration in another account or region

Follow [Scenario boundaries](index.md#loading-and-execution-boundaries) for confirmation/gaps and [Scope](../common/scope.md) for accounts.

Related: [Setup](setup.md), [Private access](intranet.md), [Missions](diagnosis-to-mission.md).

Supporting documents by step:

| Current step | Read |
| --- | --- |
| Employee/tool/agent inventory | Relevant [Resource documents](../resources/index.md) |
| Target machines | [Private access](intranet.md) |
| Missions/notifications | [Configuration](../missions/configuration.md), [Notifications](../resources/notifications.md) |
| Trials/reports | [Execution](../missions/execution.md) |
| Checks/credentials/merging/batches | Relevant [checks.md](../checks.md)/[common.md](../common.md) topics |

## Scope

Use to rebuild verified non-sensitive configuration in another scope. Compare, map resources, rebuild by dependency, then verify.

### Out of scope

Skip whole-account/infrastructure cloning, verbatim credentials, binding migration, or one fully specified object. No one-click clone command exists.

### Safety boundaries

Inventory both sides read-only. Write selected targets only; do not copy source roles/network/bindings/credentials unchanged. List cross-scope/batch impacts first.

## Steps

### Object coordinates and prerequisites

| Required information | Source and gap handling |
| --- | --- |
| Exact objects | Source/target profile/region/employees/object lists from actual queries |
| Prerequisites | Dependency mappings, target credential paths, conflicts, trial authorization |


### Read-only inspection

1. Define source/target scope and retained source configuration. Explicitly include/exclude enabling, installation, and trials; copying does not authorize them by default.
2. Check source and query complete relevant configuration/dependencies only. Skip unneeded notifications and absent-agent dependents. Agents handle redacted structure only and provide exported credential paths without reading/copying/reusing authentication.
3. Recheck target scope and query resources/permissions/conflicts. Map role ARN/VPC/machine/notification/resourceGroupId/acs:rm:rgId tags/data targets individually. List unqueryable plan/connector gaps.
4. List target names, reuse/create, dependencies, ordinary differences, and prerequisites. Do not overwrite same names automatically. Users prepare target credentials; export metadata is not direct credential input.

### Decide from the evidence

| Evidence | Assessment | Next step |
| --- | --- | --- |
| Same target name exists | Reuse/change decision | List differences without overwriting |
| Missing target roles/network/notifications/credentials | Unmet dependencies | Map and pause dependent writes |
| All configuration/dependencies mapped | Ready to rebuild | Verify whole target list |
| Failed/unknown writes | Partial rebuild | Preserve successes; verify unknowns |
| Configuration without real access/Task evidence | Effects unverified | Verify exact authorized targets/runs |

### Confirm the changes

Show both scopes, mappings, reuse/create/change choices, and credential sources. Verify whole target authorization once. Install/enable/trial/notify only included items.


### Apply changes and verify

1. Rebuild employees, Skills/MCP, agents/extensions, then Missions/notifications. Bind target machines separately. Batch same actions in one account/region with shared-state protection; never mix source writes.
2. Verify target references do not point to unsuitable source resources. Preserve successes, pause dependencies, and verify unknown requests without automatic recreation or source changes/deletion.
3. Trial specified targets only, tracking exact threads/Tasks/reports. Notifications/future schedules require authorization. Report results/mappings/gaps/unverified effects.

### Commands for the current step

Inventory source read-only, check target independently, then create mapped gaps. Never copy source credentials/identity blindly. Commands are optional by step.

Explicit source scope:

```bash
python3 scripts/starops.py resources get-digital-employee --name <SOURCE_EMPLOYEE> --profile <SOURCE_P> --region <SOURCE_R>
```

Independent target checks:

```bash
python3 scripts/starops.py check --group resources --profile <TARGET_P> --region <TARGET_R>
```

Create target gaps with one scope per batch:

```bash
python3 scripts/starops.py resources create-digital-employee --input-file <MAPPED_NON_SENSITIVE_JSON> --profile <TARGET_P> --region <TARGET_R>
```

Use explicit scopes on both sides, not defaults. Batches remain one account/region; see [Shared conventions](../common.md).

## Results

### Completion checks

- Map or flag all references/identities; do not assume equivalence across scopes.
- Credentials stay out of Agent context; source remains unchanged.
- Separate rebuild, real access, execution, and delivery evidence.

## Limits and failure handling

- Never read/copy real credentials. Users prepare target values. Map roles/networks; handle plans/connectors/bindings in target environment.
- List reuse/create/change choices for conflicts; follow authorization and one scope per batch.
- Preserve successes and remaining dependencies. Confirm exact objects/current state before cleanup/recovery to avoid overwriting concurrent changes.

### Recommendations

- Verify one employee/representative target before expansion; reuse target resources.
- Unless immediate execution is requested, suggest initially disabling future schedules until trials are confirmed. Do not override user requests.
- Retain non-sensitive mappings/changes; confirm separate cleanup objects/impact.
