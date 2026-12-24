# Digital employees

See [Shared parameters](../common/parameters.md) for common flags and [Scope](../common/scope.md) for account confirmation.
This page lists business parameters and specialized differences only. See the [entry-point table](../common/exit-codes.md) for exit codes.

Create, read, update, and delete employee configuration. See separate documents for Skills, MCP, and environment agents. [Shared conventions](../common.md) define scope, merging, credentials, and state directories. --profile/--region may be omitted; never guess accounts.

## create-digital-employee

### Scope

Create an employee with a key, execution role, display fields, tool policy, knowledge sources, attributes, and sandbox outbound policy.

### Steps

1. Complete preflight checks from the group index; verify account, region, and target.
2. Read the exact target first: get-digital-employee with the intended --name in the confirmed scope.
   If an employee with that name already exists, stop and report it.
   Do not overwrite, adopt, or delete it without a new explicit instruction from the user;
   see [Created-resource ownership and conflicts](../common/results.md#created-resource-ownership-and-conflicts).
3. Prepare business parameters. Pass credentials only by user-provided file path.
4. Execute below. The pre-read reduces accidents but is not an atomic create-if-absent guarantee;
   on a name-conflict error, re-read and report instead of retrying blindly.
5. Record the created name and request_id, then query saved configuration as described in Results.

#### Example

```bash
python3 scripts/starops.py resources create-digital-employee --name <EMPLOYEE> --role-arn <ROLE_ARN> --display-name '<DISPLAY_NAME>' --json
```

#### Parameters

| Parameter | Required | Type | Description |
| --- | --- | --- | --- |
| `--name` | Yes | String | Employee key used by all subsequent commands |
| `--role-arn` | Yes | String | Employee execution role ARN in the verified account; do not copy from another account |
| `--display-name` / `--description` | No | String | Display name and description |
| `--default-rule` | No | String | Default rule text |
| `--tool-policy` | No | object | Tool execution policy (default denial / automatic approval scope); see --help for nested fields |
| `--knowledges` | No | object | Knowledge source configuration |
| `--attributes` | No | map | Writable values are a string map; see [update-digital-employee](#update-digital-employee) |
| `--sandbox-network-policy` | No | object | Sandbox outbound policy; see [Sandbox outbound policy](#sandbox-outbound-policy) |
| `--channel` / `--tags` / `--resource-group-id` | No | String / Array / String | Creation ownership and tags |

### Results

- Normal return is the current call result; request_id indicates acceptance.
- Verify saved fields using get-digital-employee with the same account/region/--name.
  Creation is confirmed only by all of: a pre-read returning DigitalEmployeeNotExist, a successful create response,
  and a same-scope get whose fields match this employee — a prior not-found followed by a same-name get is not enough,
  especially under concurrent runs, and neither request_id alone nor the name alone proves this invocation created it.
- Use the recorded account/region/--name for all later employee steps and attached
  Skill/MCP/Satellite/thread work; never reselect "the latest" employee, per
  [Created-resource ownership and conflicts](../common/results.md#created-resource-ownership-and-conflicts).
- Creation does not prove task readiness. Collect actual execution, tool-call, and notification evidence separately; see [Verification levels](../common/results.md).

### Limits and failure handling

- Confirm account, region, and role source before creation. Plans and quotas limit employee count; inspect error.error_code along with error.kind. See [subscription.md](../subscription.md).
- Do not put real credentials in creation requests. Commands without credential input fields reject --credentials-file.

## get-digital-employee

### Scope

Read one employee's full configuration as the update location and merge base.

### Steps

1. Verify target, account, and region; follow the group preflight checks.
2. Query; follow nextToken with unchanged conditions when returned.
3. Inspect returned fields. On failure, check coordinates and permissions.

#### Example

```bash
python3 scripts/starops.py resources get-digital-employee --name <EMPLOYEE> --json
```

#### Parameters

| Parameter | Required | Type | Description |
| --- | --- | --- | --- |
| `--name` | Yes | String | Employee key |

### Results

- Returns employee configuration. data has no result wrapper; use the actual response structure.
- Response types may differ from update input. Writable attributes are a string map; convert get booleans/numbers to strings before resubmitting. See [update-digital-employee](#update-digital-employee).
- An exact get returning 404 with DigitalEmployeeNotExist verifies deletion. Empty lists and other 404s do not.
- Official [GetDigitalEmployee](https://help.aliyun.com/zh/starops/developer-reference/api-starops-2026-04-28-getdigitalemployee.md): empty denyPolicy makes no active denials; empty autoPassPolicy automatically approves queries only, requiring confirmation otherwise. statements is deprecated. Inspect fields and read official details as needed; do not infer behavior from names.

### Limits and failure handling

- Employee configuration checks are not a full RAM audit. Without policy and execution evidence, report unverified; see [Permission layers](../ram-policies.md) and [Official permission guidance](../knowledge/index.md#choose-material-by-question).
- Read-only commands do not return exit 4.

## list-digital-employees

### Scope

List employees in the current account/region with pagination for discovery and inventory.

### Steps

1. Verify target, account, and region; follow the group preflight checks.
2. Query; follow nextToken with unchanged conditions when returned.
3. Inspect returned fields. On failure, check coordinates and permissions.

#### Example

```bash
python3 scripts/starops.py resources list-digital-employees --max-results 50 --json
```

#### Parameters

| Parameter | Required | Type | Description |
| --- | --- | --- | --- |
| `--name` | No | String | Filter employee name; this is the only employee command without required --name |
| `--display-name` / `--employee-type` / `--channel` / `--resource-group-id` / `--tags` | No | String / String / String / String / Array | Filters |
| `--max-results` / `--next-token` | No | Integer / String | Pagination; continue with the same filters on nextToken |

### Results

- Returns employees and pagination. Only fully paginated results form complete inventory. An empty list may reflect region/permission differences.

### Limits and failure handling

- Use get-digital-employee for details missing from lists.

## update-digital-employee

### Scope

Update employee configuration. The native API clears omitted fields, so the script always reads live configuration, merges, and submits the complete body.

### Steps

1. Verify employee, account, and region. Explain changed fields, execution/network policies, and effects.
2. Prepare changes from the table. attributes use a string map; arrays are complete final lists.
3. Execute below. The script gets and merges writable configuration; read failure prevents writing.
4. Get target and preserved fields. Verify actual network access using shared rules.

#### Example

```bash
python3 scripts/starops.py resources update-digital-employee --name <EMPLOYEE> --display-name '<NEW_DISPLAY_NAME>'
```

#### Parameters

| Parameter | Required | Type | Description |
| --- | --- | --- | --- |
| `--name` | Yes | String | Employee key for mandatory pre-reading too |
| `--display-name` / `--description` / `--default-rule` | No | String | Display and rule text |
| `--role-arn` | No (server requires it) | String | Optional in help, required by the real API; pre-reading preserves current value if omitted. Absence returns MissingParameter |
| `--tool-policy` / `--knowledges` | No | object | Execution policy and knowledge sources; see --help |
| `--attributes` | No | map | String map; see [Shared conventions](../common.md) for replacement semantics |
| `--sandbox-network-policy` | No | object | See [Sandbox outbound policy](#sandbox-outbound-policy) |

### Results

- Successful preserved includes read (prior query), fields (unchanged current fields), and note (no version guard between read/write; concurrent changes may be overwritten).
- Failed pre-reading, non-object responses, redaction placeholders, or no writable fields prevent updates. Exit 2 (CLI unavailable: 5), error.request_state=not_sent, and error.reason describe the read. Fix it before retrying.
- Full merged bodies use temporary 0600 files, keeping configuration out of process arguments. Convert boolean/numeric attributes from get into string-map values.
- Batch employee updates use the same protection, reading fresh configuration once per item. See [Batch operations](../common/batch.md).
- Get with the same account/region/--name to verify target fields and preservation. Scripts do not read back automatically.

### Limits and failure handling

- Native minimal requests with only --attributes '{"newField":"added"}' clear displayName/description/defaultRule and replace attributes. The wrapper preserves omitted fields. Follow actual API behavior; see [APIs clearing omitted fields](../common.md).
- Writable attributes are a string map. See [Findings](#findings) for the switch, verification, and employee/Mission/console distinctions.
- Execution-policy enable/disable and sandbox network changes require specific confirmation of objects, changes, and consequences. See [Shared conventions](../common.md).
- Submit policy arrays as complete final lists. Objects merge recursively; arrays replace; omitted fields remain.
- No version guard exists between reading/writing. Combine changes and compare changed/preserved fields afterward. Report concurrency risks from preserved.note.

## delete-digital-employee

### Scope

Delete a digital employee irreversibly.

### Steps

1. List targets and affected resources; verify authorized scope.
   Enumerate the employee's attached Skills, MCP services, Satellites, and threads
   and report their coordinates and effects in the confirmation;
   if any child belongs to another instance or lies outside the authorized scope,
   stop and report instead of cascade-deleting.
2. Execute below; use batch for multiple objects of the same type.
3. Query the exact same employee as described in Results to verify deletion/unbinding.

#### Example

```bash
python3 scripts/starops.py resources delete-digital-employee --name <EMPLOYEE>
```

#### Parameters

| Parameter | Required | Type | Description |
| --- | --- | --- | --- |
| `--name` | Yes | String | Employee to delete |

### Results

- Normal return is this call's result. For unknown outcomes, verify actual deletion before resending.
- Exact get-digital-employee returning 404 with DigitalEmployeeNotExist verifies deletion.

### Limits and failure handling

- Deletion affects the employee's Skills/MCP/Satellites/threads. List coordinates and effects and obtain specific confirmation first. Do not rebuild automatically.

## Sandbox outbound policy

sandbox-network-policy applies to create-digital-employee and update-digital-employee. [Three separate network controls](../common/network.md) defines defaults and the distinction between saved configuration and actual access. This section lists employee fields only.

Official documentation: [Sandbox network policy](https://help.aliyun.com/zh/starops/user-guide/sandbox-network-policy-configuration.md).

```bash
python3 scripts/starops.py resources update-digital-employee --name <EMPLOYEE> --sandbox-network-policy '{"enableAcl":true,"allowFqdns":["api.example.com"]}'
```

| Field | Required | Type | Description |
| --- | --- | --- | --- |
| `enableAcl` | No (default false) | Boolean | Outbound access control; omission defaults to false on creation and preserves the current value on updates. Enabling requires explicit true |
| `allowFqdns` | At least one entry when enabled | array | Complete domains; no wildcards, URLs, ports, or paths. Whole-array replacement |
| `allowCidrs` | At least one entry when enabled | array | IPv4/CIDR; 0.0.0.0/0 allows the public network. Do not submit unless explicitly requested |

- Pre-reading preserves omitted enableAcl. network_note flags allowlist/switch mismatches without rewriting input.
- Exact get checks these three fields at configuration level. Actual usability requires target access and execution records in the employee's conversation. Without evidence, state unverified.

## Findings

Distinguish the employee switch, Mission subtasks, and console work items. Saving the switch does not prove findings were generated or handled.

### Employee switch

1. Check employee/role requirements in [update-digital-employee](#update-digital-employee). attributes is a string map; send findingsEnabled as "true"/"false" through --attributes. Disable example: --attributes '{"findingsEnabled":"false"}'.
2. Get with the same account/region/name to check the switch. This verifies saved configuration only.
3. Actual finding generation is unverified; inspect finding records after the employee runs.

### Mission subtasks

Installed create-mission/update-mission help has no findings field, and scripts provide no findings-subtask configuration entry. Ordinary Mission configuration cannot make this setting.

### Console work items

Create, view, and handle these items in the console; no script entry exists here. The console workflow is unverified and requires separate execution and result checks.

## Writing and configuring default rules

### Scope

Default rules define responsibilities, sources, analysis order, and report requirements. Set them on creation or update existing employees. For scope, time windows, or output affecting only the current question, prefer [Conversation questions](../conversations/question-format.md).

Rules support Markdown headings, lists, and tables. The structure/examples below adapt [official guidance](https://help.aliyun.com/zh/starops/user-guide/configure-default-rules.md); they are not official verbatim templates. Rules do not replace source permissions, Skills, or MCP configuration.

### Steps

1. Verify responsibilities and readable sources; organize rules into four sections. Replace example objects, time windows, and criteria with actual needs. Mark unreadable data unverified.

   | Section | Contents |
   | --- | --- |
   | Role | Responsibilities and scope |
   | Sources | Actual data to read first and filters |
   | Analysis constraints | Investigation order, evidence, allowed actions |
   | Output | Report fields, ordering, insufficient-evidence handling |

#### Example 1: Kubernetes inspection assistant

For daily cluster inspection and component diagnosis. Supply real clusters, log/metric sources, and time windows before use.

```markdown
# Role
You are a Kubernetes inspection assistant. Inspect only the specified clusters and time window, using read-only operations.

# Sources
- Query K8s APIServer AuditLog first, focusing on delete, patch, and update;
  inspect ConfigMap, Secret, and Deployment, ignoring get, list, and watch.
- Correlate k8s.event for OOMKilled, Evicted, and CrashLoopBackOff,
  FailedScheduling.
- Read related Node/Pod CPU and Memory metrics.
- Record Secret changes without revealing contents or credentials.

# Analysis constraints
- Inspect audit logs, events, then resource metrics; match entities and timestamps.
- Correlate entities using ownerReferences (ownership information), verified topology, or explicit relationships. Similar names are clues only. Mark unproven relationships unverified rather than confirmed impact chains.
- Judge saturation from actual metrics and criteria; missing data does not mean healthy.
- Query and suggest only. Do not change clusters or send notifications automatically.

# Output
- List abnormal entities, evidence, change actors, and times. Mark missing fields unverified.
- For OOMKilled, use usage and current configuration to suggest Request/Limit changes;
  without usage evidence, state the data still needed.
- Separate confirmed problems, candidate causes, and unverified items.
```

#### Example 2: Change-impact diagnosis assistant

For post-release failures, configuration-related problems, and change review. Supply the real service, failure time, and timezone.

```markdown
# Role
You are a change-impact diagnosis assistant. Check whether changes relate to failures in the specified service.

# Sources
- By default inspect changes in the hour before failure; use a different time window when provided.
- Inspect Deployment Image versions, ConfigMap or Nacos changes,
  HPA scaling, ECS restarts, and network-policy changes.
- Read related error rates and resource metrics. Mark missing/unreadable sources unverified.

# Analysis constraints
- Compare change times with error-rate increases; prioritize changes within 2 minutes.
- Nearby timestamps are candidate clues only. Use entity types, topology, and metric evidence;
  do not treat temporal correlation as causation.
- Read-only analysis; no automatic rollback, configuration changes, or notifications.

# Output
- List suspicious changes newest first, including entity, time, action, actor, and metric changes.
- Calculate metric changes only with data. Mark missing values unverified; never invent percentages.
- For each candidate cause, list supporting evidence, checks needed, and next steps.
```

2. Complete [preflight checks](../checks.md) and verify employee/account/region/change scope. Short rules can use create/update --default-rule '<RULE_TEXT>'; see [create](#create-digital-employee) and [update](#update-digital-employee).
3. For multiline rules, prepare UTF-8 JSON with the complete template in defaultRule. Minimal update structure below; adapt content to responsibilities:

```json
{
  "name": "<EMPLOYEE>",
  "defaultRule": "# Role\nInspect specified resources read-only.\n\n# Sources\nRead specified logs and metrics.\n\n# Analysis constraints\nCheck logs, then metrics; mark missing data unverified.\n\n# Output\nList problems, evidence, unverified items, and suggestions."
}
```

JSON \n must decode as real newlines, not literal \\n. Creation files also need roleArn and name per the creation table. Update name locates the object; see [Merge rules](../common/configuration.md#apis-that-clear-omitted-fields) for omissions. Do not submit empty strings for convenience.

4. Create new employees or update existing ones; choose one. Do not rebuild an employee to change rules.

```bash
python3 scripts/starops.py resources create-digital-employee --input-file <RULE_JSON_FILE> --profile <PROFILE> --region <REGION> --json
```

```bash
python3 scripts/starops.py resources update-digital-employee --input-file <RULE_JSON_FILE> --profile <PROFILE> --region <REGION> --json
```

5. After success, read back with the same account/region/name. Compare defaultRule exactly, including newlines, and verify preserved configuration on updates. Scripts do not read back automatically.

```bash
python3 scripts/starops.py resources get-digital-employee --name <EMPLOYEE> --profile <PROFILE> --region <REGION> --json
```

### Results

Normal create/update returns verify the configuration call. Matching get verifies saved rules, not improved output quality. To evaluate quality, create new conversations on the same employee with identical questions/inputs and compare reports and actual reads. Synthetic attachments verify sample handling only, not real source connectivity.

### Limits and failure handling

- Start with a short role and necessary constraints, then add missing sources/analysis steps. Combine needed changes and read back.
- Add specific constraints for repeated errors, such as never treating missing data as healthy, and check improvement with the same question type.
- Specify real entity types such as Deployment, JVM, and ConfigMap and verify topology. Naming sources does not connect them.
- Rules contain work instructions only, never real credentials. Configure authenticated tools using credential files per their documents.
- Follow [Merge rules](../common/configuration.md#apis-that-clear-omitted-fields) for omission, clearing, and concurrency. Verify unknown writes with exact get before resending; handle other failures by their returned causes.
