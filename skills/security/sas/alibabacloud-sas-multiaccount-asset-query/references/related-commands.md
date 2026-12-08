# Complete Command Reference (related-commands)

The execution vehicle of this skill is three Python scripts (all calling the aliyun CLI in plugin mode internally). The scripts read the environment variable `SKILL_SESSION_ID` (default empty) and automatically attach `--user-agent "AlibabaCloud-Agent-Skills/alibabacloud-sas-multiaccount-asset-query/{session-id} skill-version/{skill-version}"` to every cloud API call (`{skill-version}` comes from the skill manifest, currently `1.0.0`). When the agent runs aliyun CLI commands directly (self-check / troubleshooting), it [MUST] carry the same `--user-agent` explicitly; local commands `aliyun configure` / `aliyun plugin` / `aliyun version` are excluded.

Conventions: `PY=<skill-path>/scripts/.venv/bin/python`; scripts are always invoked by absolute path, artifacts land in the current working directory; `--region` is required and restricted to `cn-shanghai` / `ap-southeast-1` (must be confirmed with the user).

## 1. Member Management (accounts.py)

| Command | Purpose | Underlying API |
|------|------|----------|
| `$PY accounts.py refresh --region <region> [--skip-free]` | Enumerate all RD members into accounts.json (existing enable states preserved) | `aliyun sas list-accounts-in-resource-directory` |
| `$PY accounts.py list` | List all members and enable states | local accounts.json |
| `$PY accounts.py search <keyword>` | Fuzzy search on DisplayName / AccountId | local accounts.json |
| `$PY accounts.py enable <AccountId>` | Include in subsequent queries | local accounts.json |
| `$PY accounts.py disable <AccountId>` | Exclude from subsequent queries | local accounts.json |
| `$PY accounts.py monitors --region <region>` | Governed account list (DA-self view, no RD parameter) | `aliyun sas describe-monitor-accounts` |
| `$PY accounts.py rd-tree --region <region>` | Resource directory tree (DA-self view, JSON output) | `aliyun sas get-rd-tree` |

Underlying identity command: `aliyun sts get-caller-identity` (plugin mode; requires the aliyun-cli-sts plugin, auto-installed via `--auto-plugin-install true`).

## 2. Collection (query.py)

General form: `$PY query.py --type <type> --region <region> [--account-id <member-AccountId>] [--concurrency 1-5]`

| --type | Underlying aliyun sas commands (kebab-action) | Key parameters |
|--------|--------------------------------------|----------|
| ai-asset | `describe-ai-asset-summary` | RD parameter only |
| asset-overview | all 10 blocks below in one pass | — |
| cloud-asset | `get-cloud-asset-summary` | no filter parameters by default |
| field-statistics | `describe-field-statistics` | `--machine-types ecs` |
| grouped-instances | `describe-grouped-instances` | `--group-field osName --page-size 100` |
| client-ratio | `get-client-ratio-statistic` | `--time-start/--time-end` (last-7-day millisecond timestamps, generated at runtime) |
| cspm | `get-check-summary` | `--is-item-statistic true` |
| backup-storage | `get-backup-storage-count` | RD parameter only |
| once-task | `describe-once-task` | `--task-type ASSET_EXPOSURE_SCAN --page-size 100 --pager path=TaskManageResponseList` |
| exposure | `describe-exposed-statistics` | RD parameter only |
| exposure-detail | `describe-exposed-statistics-detail` | `--statistics-type` (4 types iterated), manual paging, cap 500/member |
| version-config | `describe-version-config` | RD parameter only |
| grouped-vul | `describe-grouped-vul` | `--type cve --dealed n --necessity asap,later,nntf --lang zh --page-size 100 --pager` |
| asset-extra | `describe-asset-summary` / `describe-all-regions-statistics` / `describe-container-field-statistics` | no required business parameters |
| property-detail | `describe-property-port-detail` / `-proc-` / `-user-` / `-sca-` / `-cron-detail` | manual paging page-size 100, cap 500/member/block |
| exposure-instance | `describe-exposed-instance-list` / `-criteria` / `-detail` | list paging cap 500; detail requires `--uuid` (list first, then chained per-uuid collection, cap 50 uuids) |
| vul-stat | `get-vul-statistics` / `describe-vul-num-statistics` / `describe-vul-fix-statistics` / `describe-image-risk-level-statistic` / `describe-image-statistics` | get-vul-statistics requires `--type-list cve --group-id-list 0` |
| baseline-stat | `list-check-item-warning-summary` / `describe-risk-check-summary` | list single page `--current-page 1 --page-size 100`, truncation judged by TotalCount |
| check-warnings | `describe-check-warnings` | `--uuid` required (passed via the script's `--uuid`), `--risk-id` recommended; `--page-size 100` |
| alert-stat | `get-suspicious-statistics` / `describe-suspicious-security-eventy-statistics` / `describe-event-level-count` / `describe-event-on-stage` / `get-instance-alarm-statistics` / `get-alarm-machine-count` / `query-attack-count` / `get-attack-path-event-statistics` / `get-defence-count` | get-suspicious-statistics requires `--group-id-list 0` |
| auth | `get-auth-summary` / `get-auth-version-statistic` | no required business parameters |

RD delegated common parameter: `--resource-directory-account-id <member-AccountId>` (the script omits it automatically when target == caller itself).

## 3. Merge (merge.py)

| Command | Purpose |
|------|------|
| `$PY merge.py --tmp-dir .asset-query-tmp-<type>-<YYYYMMDD>` | Merge a specific intermediate directory |
| `$PY merge.py` | Auto-pick the latest intermediate directory in cwd |
| `$PY merge.py --keep-tmp` | Keep intermediate JSON after merging (debug) |

merge.py calls no cloud API — local JSON → xlsx only (openpyxl).

## 4. Self-Check / Troubleshooting (CLI run directly by the agent)

```bash
aliyun version                                        # >= 3.3.3
aliyun configure list                                 # credential status (the ONLY allowed credential inspection)
aliyun sts get-caller-identity --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-sas-multiaccount-asset-query/{session-id} skill-version/1.0.0"
aliyun sas describe-ai-asset-summary --help           # output must contain --resource-directory-account-id (plugin >= 0.9.25)
aliyun configure set --auto-plugin-install true       # local config command, no --user-agent
aliyun plugin update                                  # same; on exit code 1 caused by unrelated plugins, check whether the sas plugin succeeded
```

## 5. Commands Explicitly NOT Used (boundary)

- Write operations: `enable-service-access-resource-directory` / `mark-monitor-accounts`, etc. — guide only, never execute.
- Bulk detail export: `export-record` / `export-vul` — belongs to alibabacloud-sas-multiaccount-manage.
- RD-unsupported API: `describe-property-usage-top` — server-side confirmed not delegatable; never called by this skill.
- Not purchased, not included: `get-check-time-dimension-statistic` — real call returned "did not purchase".
- Deprecated approaches: `aliyun configure ai-mode ...`, `export ALIBABA_CLOUD_USER_AGENT=...` — never used.