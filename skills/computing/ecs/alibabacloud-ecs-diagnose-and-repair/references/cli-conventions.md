# CLI Conventions

This file is the **sole authority** for `aliyun` command syntax. Reference resolution: paths in `SKILL.md` are relative to the skill root; abbreviated rule filenames in `references/` and `domains/` refer to files under `references/`, and `domains/*.md` to that subdirectory. Commands in `cli-commands.md`, `collect-checklists.md`, domain documents, and `repair.md` follow this file. For syntax conflicts, this file wins; workflow and error gates follow the mandatory rules in `SKILL.md`.

> Versions: Aliyun CLI ≥ 3.3.3, plugin mode (ecs / vpc / cms / ebs / actiontrail plugins 0.9.x or later).

---

## 1. General Rules

| Rule | Correct | Incorrect |
|------|------|------|
| kebab-case commands for product plugins | `describe-instances` | PascalCase action names for ECS plugin calls |
| kebab-case flags for product plugins | `--security-group-id sg-xxx` | `--SecurityGroupId sg-xxx` for ECS plugin calls |
| User-Agent on every cloud API command | `--user-agent "AlibabaCloud-Agent-Skills/alibabacloud-ecs-diagnose-and-repair/{session-id} skill-version/{skill-version}"` | Missing `--user-agent` |
| No User-Agent on local commands | `aliyun configure list`, `aliyun plugin update`, `aliyun version` | Adding `--user-agent` to local commands |

- For Resource Center, use `aliyun resourcecenter search-resources` with the JSON `--filter` and kebab-case flags in `cli-commands.md` §1.2. The CLI maps this to the `SearchResources` API; do not pass `--biz-region-id`.
- Follow "Observability" in `SKILL.md` to obtain `{skill-version}` and reuse the diagnostic session ID. Keep the slash before the session ID and quote the entire value as one argument.

### Parameter Self-Correction

On `unknown flag` or `Missing/Invalid parameter`, **do not guess variants and retry**. Run once:

```bash
aliyun <product> <command> --help
```

Rewrite strictly according to the listed parameters and retry once. If it still fails, classify under "4. Permissions and Error Handling"; do not keep probing.

---

## 2. Region Parameters

| Parameter | Meaning | Usage |
|------|------|------|
| `--biz-region-id <region>` | The API's own `RegionId` | **Required** for `ecs` / `vpc` / `ebs`, except the commands listed below |
| `--region <region>` | Global parameter selecting the request endpoint region | Pass **together** with `--biz-region-id`, with the same value |
| `--biz-region-id` on `cms` | ❌ Does not exist (`unknown flag`) | Never use; cms takes its own parameters and global `--region` when needed |
| `--region-id` | Not used by this skill's current ecs/vpc/ebs plugin commands | Do not extend this assertion to security products; follow their plugin help |

**Skill convention: always pass both `--region <r> --biz-region-id <r>` for `ecs` / `vpc` / `ebs`, except the following APIs without a RegionId parameter.**

| Commands taking only `--region <r>`, not `--biz-region-id` | Notes |
|------|------|
| `ecs describe-instance-monitor-data`, `describe-disk-monitor-data` | Monitoring region is selected by `--region` |
| `ecs describe-regions` | `--region` selects the region-discovery endpoint only |
| `ecs start-instance`, `ecs stop-instance`, `ecs reboot-instance`, `ecs create-snapshot` | Remediation writes; user-provided commands also omit `--biz-region-id` |
| `actiontrail lookup-events` | Queries operations in the endpoint region; specify the instance region with `--region` |

The above was checked against CLI 3.5.3 plugin `--help`. After upgrades, help remains authoritative; handle `unknown flag` under "Parameter Self-Correction".

Reason: if the target differs from the CLI profile's default region, passing only `--biz-region-id` sends the request to the profile region's endpoint, which rejects it with `InvalidOperation.NotSupportedEndpoint`, resembling a missing instance. Passing both prevents this misclassification.

```bash
# ✅ Correct
aliyun ecs describe-instances --region cn-shanghai --biz-region-id cn-shanghai \
  --instance-ids '["i-xxx"]' \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-ecs-diagnose-and-repair/{session-id} skill-version/{skill-version}"

# ❌ Incorrect: biz-region-id alone causes NotSupportedEndpoint if the profile defaults to cn-hangzhou
aliyun ecs describe-instances --biz-region-id cn-shanghai --instance-ids '["i-xxx"]' ...

# ❌ Incorrect: this flag does not exist
aliyun ecs describe-instances --region-id cn-shanghai ...
```

---

## Security Product Command and Endpoint Verification

Security API contracts are in [security-checks.md](security-checks.md). Do not apply the ecs/vpc/ebs paired-region convention. DDoS DdosRegionId is the asset's business region; verify it separately from the CLI endpoint region. WAF and Security Center may select endpoints by service region/version. Do not guess endpoints or assume they match the ECS region.

1. Read the official API and endpoint documentation for the relevant version, then use local `aliyun <product> <command> --help` to verify plugin name, command, rawName/parameter format, version, UA, and region/endpoint support. Without plugin help, do not invent executable commands or silently switch to legacy RPC/PascalCase calls.
2. For an installed plugin with incorrect parameters, allow one self-correction. If missing, mark the security check not checked and provide official API/console paths. Installation changes the local environment: inform the user, obtain consent, and use the installation command explicitly supplied by the CLI. Do not automatically enable cloud products or change credentials.
3. After verification, execute only scope-limited read-only queries with the session's CLI User-Agent from §1. If that value cannot be passed or reliable target filtering is impossible, stop that check and use the fallback; do not scan the whole account.

CLI 3.3.3 + aliyun-cli-sas 0.9.26 were tested with DescribeCriteria and instance-filtered DescribeCloudCenterInstances: `--endpoint` MUST be a bare hostname, `tds.cn-shanghai.aliyuncs.com`, without `https://` (the plugin otherwise duplicates the scheme, despite its help example). Mainland China assets use the Shanghai service endpoint; `--region cn-shanghai` is the service region, not evidence that the target ECS is in Shanghai. This rule applies only to the tested plugin; verify others using help and actual behavior. The earlier calls succeeded with a previous User-Agent format, but request headers were not captured. Those tests do not verify receipt of the User-Agent defined in §1.

The DDoS plugin has not been installed/integration-tested. Other security commands remain subject to the official contracts and pre-use verification gates.

## 3. Parameter Formats

### 3.1 Instance IDs (Command-Specific)

| Command | Parameter format | Example |
|------|---------|------|
| `describe-instances` | `--instance-ids` (JSON array string) | `--instance-ids '["i-xxx"]'` |
| `run-command`, `describe-instance-status`, `describe-instances-full-status`, `describe-cloud-assistant-status` | `--instance-id` (space-separated list) | `--instance-id i-xxx i-yyy` |
| `describe-instance-attribute`, `describe-instance-history-events`, `describe-instance-monitor-data`, `describe-disks`, `get-instance-screenshot`, `get-instance-console-output` | `--instance-id` (single value) | `--instance-id i-xxx` |

> Indexed forms such as `--instance-id.1` were removed in plugin mode and return `unknown flag`.

### 3.2 Other Lists and Objects

- **Lists:** space-separated values (`--report-ids id1 id2`), or repeated flags (`--report-ids id1 --report-ids id2`). **Do not** use JSON arrays, except parameters explicitly defined as JSON strings, such as `ecs describe-instances --instance-ids`, `ecs describe-disks --disk-ids`, and `ecs describe-security-groups --security-group-ids`. The `--disk-ids` flag on `ebs` commands is an ordinary list.
- **Objects:** `FieldName=Value` pairs with field names matching `rawName` in `--help` (initial capitals), e.g., `--lookup-attribute Key=ResourceName Value=i-xxx`. Lowercase `key=` returns `unknown field: key`. Repeat the flag for multiple objects.

### 3.3 Time Parameters

| Command | Format | Example |
|------|------|------|
| `ecs describe-instance-monitor-data` / `describe-disk-monitor-data`, `vpc describe-eip-monitor-data` | UTC, ISO8601, **seconds set to 00** | `2026-08-06T06:00:00Z` |
| `actiontrail lookup-events` | UTC, ISO8601 | `2026-08-06T06:00:00Z` |
| `ebs create-diagnose-report` | UTC, ISO8601; explicitly pass the main workflow's window, not the server default | `2026-08-06T06:00:00Z` |
| `cms describe-metric-list` | **Millisecond timestamp** | `1785996000000` |
| `ecs create-diagnostic-report` | UTC, ISO8601 | `2026-08-06T06:00:00Z` |

- China Standard Time = UTC+08:00. Interpret user-provided times in this timezone by default and convert to UTC before passing parameters.
- macOS BSD `date` does not support `-d`; use python3 consistently:

```bash
# Last hour, ISO8601 UTC (seconds 00)
python3 -c "import datetime as d;n=d.datetime.utcnow().replace(second=0,microsecond=0);print((n-d.timedelta(hours=1)).strftime('%Y-%m-%dT%H:%M:%SZ'), n.strftime('%Y-%m-%dT%H:%M:%SZ'))"
# Last hour, millisecond timestamps (cms)
python3 -c "import time;n=int(time.time());print((n-3600)*1000, n*1000)"
```

### 3.4 Monitoring Granularity (Period)

- `ecs describe-instance-monitor-data` / `describe-disk-monitor-data`: `--period` is 60 / 600 / 3600; **at most 400 points per response**. Choose the smallest valid period satisfying `(end-start)/Period ≤ 400`.
- `vpc describe-eip-monitor-data`: `--period` is 60 / 300 / 900 / 3600, also at most 400 points.
- Platform monitoring covers only the last 30 days. Mark earlier periods "not checked"; never substitute recent data.

### 3.5 Cloud Assistant

- Pass **plaintext** to `run-command --command-content`; the plugin encodes it. **Do not** Base64-encode beforehand: double encoding makes the guest execute a Base64 string, potentially returning `Success` with empty output and causing a silent false negative.
- `Output` from `describe-invocation-results` **is** Base64; decode before analysis.
- Polling is an exception to the no-identical-repeat rule. Match the target instance ID and wait for instance-level `InvocationStatus=Success` (values: `Running`/`Success`/`Failed`/`Timeout`/`Stopped`) before reading `Output`. Premature empty output **does not** mean the system is healthy. Invocation-record field `InvokeRecordStatus=Finished` is not the instance-level status.
- Linux uses `--type RunShellScript`; Windows uses `--type RunPowerShellScript`.

---

## 4. Permissions and Error Handling

### 4.1 Permission Failure Decision Table

For `403` / `Forbidden.RAM` / `Forbidden.Unauthorized` / `NoPermission`, including permission subcodes, **classify using the loaded checklist first, then apply the matching row**. Do not mix branches. This section implements the `SKILL.md` error-handling gates.

| Failed check | Classification | Handling |
|-----------|------|------|
| Instance identification with `describe-instances` | **Required** | Immediately stop subsequent calls for the entire diagnosis. Follow the required-check permission gate in `SKILL.md` ("Error-Handling Gates") for permission guidance and confirmation before retrying. |
| Check marked **required** in the matched domain's initial checklist | **Required** | Same: stop subsequent calls, guide permission requests, wait for confirmation; do not downgrade it to optional evidence and continue. |
| Supplementary evidence marked **optional** (e.g., additional CMS metrics, EIP information outside network scenarios) | **Optional evidence** | Record failure, mark "insufficient permissions, not checked", and continue other checks. **Do not** mark it normal or use it to rule out a fault. |

**Never bypass permission failures using another API.** Do not redo the denied check using another command, region, Endpoint, identity, or CLI/SDK path. After a required denial, do not query other APIs, current health, or monitoring to replace missing evidence and continue diagnosis. Results from parallel requests already sent may be recorded, but must not trigger new calls. Only read permission guidance, summarize existing evidence, and wait for confirmed authorization. Do not automatically change RAM policies or create service-linked roles.

**Required-check execution:** Each required check uses an independent tool call containing one cloud API command. Do not append other cloud APIs in the same shell through `;`, `&&`, `||`, newlines, loops, or scripts. Backslash continuation within a single command is allowed. Inspect exit code, error code, and response before deciding the next check. Permission denial does not enter parameter self-correction or query-backoff branches. Otherwise later calls would execute before the gate can be evaluated, making a pause merely retrospective.

Independent required checks may run as separate tool calls in the same parallel batch. Only requests actually sent before denial returns may be collected; unsent requests must be cancelled. Serialized follow-up calls in the same shell, and calls started after denial, are not exceptions. Optional checks wait for preceding required gates to pass, then may run in parallel with one another. For `instance-status`, complete and evaluate S3 separately before sending A1 or other supplementary requests.

Always report unperformed checks and reasons. Missing required evidence must remain "not checked / insufficient evidence"; do not assert no outages, reboots, or performance problems. Adding a permission disclaimer does not replace pausing and confirming authorization.

### 4.2 Other Errors

| Response | Meaning | Handling |
|------|------|------|
| `unknown flag` / parameter error | Command syntax issue | Run `--help` once and correct under "Parameter Self-Correction"; not a permission failure |
| `InvalidOperation.NotSupportedEndpoint` | Endpoint rejected; one known cause is `--biz-region-id` without `--region` | If omitted, add `--region <same-region>` and retry once; otherwise report the error without changing regions |
| `InvalidInstanceId.NotFound` or empty instance list | Instance not found in that region, or not visible to this identity | Follow the empty-result protocol under SKILL.md "Instance Identification" |
| Other errors | Undetermined | Report the actual error code/message; do not speculate |

---

## 5. Empty-Result Protocol

If `describe-instances` returns `TotalCount = 0` / empty `Instances.Instance` and the disk exception does not apply:

1. **Immediately terminate** diagnosis for a supplied or Resource Center-resolved region. The only exception is an exact-ID regional fallback already authorized by the user: continue past successful empty results or `InvalidInstanceId.NotFound`, and report no match only after all candidates are checked. A permission or unknown error is not an empty result. A Resource Center-only miss is not covered by this protocol.
2. **Never** list other instances in the account, suggest selecting another visible instance, or switch to an unspecified target. Do not start a regional fallback after ECS validation in a supplied or resolved region fails.
3. In the report language, state the exact target ID, queried region(s) and count when known, that the resource was not found or not visible within that scope, and that diagnosis stopped without validating it. Give the relevant possible causes, not a definitive cause: wrong ID/region, released resource, different account, limited visibility, or, for instances, non-standard hybrid/third-party managed ECS outside `DescribeInstances` coverage. Ask the user to verify the ID and region. Retain any actual API error code or RequestId verbatim.
4. When the empty result terminates the diagnosis, output the complete Diagnostic Report under SKILL.md in the same chat response. State the unconfirmed verdict in Diagnosis Results; record the exact check, scoped failure, and outcome in Diagnostic Details. Do not offer a repair to an unvalidated target. This does not apply to an intermediate miss during an authorized regional fallback.

Apply the same rules to disk validation by DiskId, using the disk identifier, the executed disk check, and disk-specific causes.
