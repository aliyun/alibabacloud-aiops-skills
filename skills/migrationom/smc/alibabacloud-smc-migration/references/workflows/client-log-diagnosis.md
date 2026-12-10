# SMC Client Log Diagnosis

This workflow is the authority for locating, collecting, and interpreting SMC client logs. It is
not a default error-stage read.

## Table of contents

- [Non-negotiable rules](#non-negotiable-rules)
- [Evidence-insufficiency entry gate](#evidence-insufficiency-entry-gate)
- [Access scenario routing](#access-scenario-routing)
- [Controlled command flow](#controlled-command-flow)
- [Authoritative location order](#authoritative-location-order)
- [Log inventory and priority](#log-inventory-and-priority)
- [Lifecycle decision tree](#lifecycle-decision-tree)
- [Current-run correlation contract](#current-run-correlation-contract)
- [Stage 5 auxiliary routing](#stage-5-auxiliary-routing)
- [Evidence precedence and conflicts](#evidence-precedence-and-conflicts)
- [Code-owned client log output](#code-owned-client-log-output)

## Evidence-insufficiency entry gate

Stage 6 must query exact job evidence first and obtain the relevant test report when required.
Load this entire file only when one of these conditions remains:

- API/report evidence cannot establish the error category or required root cause;
- evidence points to client lifecycle, sync engine, snapshot, partition, GRUB, crash, or transit
  behavior that the API does not explain;
- the source is offline and client reachability/lifecycle evidence is required;
- Stage 6 needs current-run evidence before selecting a controlled repair.

Do not load client logs for a complete quota, permission, account, naming, or other cloud-side
error that already identifies its supported next action. Return the resulting diagnosis to Stage 6;
this workflow never advances or completes a migration stage itself.

## Non-negotiable rules

1. Query `query_job` first and `query_test_run_reports` for a failed test run. Client logs complement API evidence; they do not replace it.
2. Use `diagnose_client_logs` as the first log command. `view_client_logs` is only for a targeted follow-up file view. Never read client logs through general exec, raw `tail`, `cat`, `Get-Content`, pipes, or redirection; an approval request for such a command is not log evidence and must not be replaced by stale output.
3. Never invent a client path, ask the user to run an ad-hoc search command, or request an arbitrary “last 100 lines.”
4. The main log is `go2aliyun_client_YYYY-MM-DD.log` or `go2aliyun_client_YYYYMMDD.log`, not `go2aliyun_client.out`. The `.out` file is only a Linux background-mode fallback.
5. Diagnose only the last client run: start at the final `go2aliyun_client <version>` marker and ignore errors from earlier runs.
6. Preserve timestamps and filenames. Auxiliary and crash evidence may affect the diagnosis only after its log-line timestamp is correlated with the final main-log run.
7. A currently healthy `query_job` result does not erase a recent transient client error. For a user report such as “the network was unstable a moment ago”, query the exact job and then call `diagnose_client_logs`; report `error_evidence` together with `latest_error_at`, `latest_activity_at`, and `post_error_activity_evidence`. Treat later activity as recovery only when the current job/source state is also healthy. Never use a clean `view_client_logs` tail as proof that no recent error occurred.
8. For a speed or stalled-progress question, call `diagnose_client_logs` with the exact `job_id`, `region_id`, and connection in one invocation. The command queries `ReplicationParameters` and derives `bandwidth_mbps` before reading logs; `query_job` alone is terminally insufficient, so do not answer or estimate from it, an earlier raw log, or a test-run report. Report `job_evidence`, `transfer_progress`, and `bandwidth_consistency`. A configured limit is an upper bound, not guaranteed or expected throughput, so low speed alone proves nothing. When the command returns `unit_mismatch_suspected`, call it only an **unconfirmed external client/driver candidate**: never state that the client has a confirmed bug, that normal speed should equal the limit, or that changing/removing the limit will fix it. Use the observed sample for duration risk, preserve the user's requested limit, and do not recommend a parameter change unless the user separately asks for one.

## Access scenario routing

The parser retains check names, statuses and log levels in `check_items`. The diagnosis
displays `warning_checks` separately. Exact-code lookup uses actual error-code evidence.

Choose exactly one access scenario before collecting logs. `mode:"local"` means the launcher is running on the **SMC migration source itself**; it must not be used merely because the Skill is local to the Agent.

| Access scenario | When it applies | Invocation | Required result field |
|---|---|---|---|
| `local_direct` | The trusted launcher runs directly on the migration source | `mode:"local"`, without `logs_path` | `access_scenario: local_direct` |
| `ssh_remote` | The Linux/macOS Agent can reach a Linux source through a saved SSH connection | `connection_id`; the Registry resolves SSH | `access_scenario: ssh_remote` |
| `manual_user_execution` | The connection is manual, SSH is unsupported/failed, or the user delivered Logs | User runs the trusted launcher on the source; otherwise use `mode:"local"` + `logs_path` for the delivered directory | `access_scenario: manual_user_execution` |

Routing order: direct local when the launcher is already on the source; otherwise try saved SSH once; when automatic retrieval is unavailable, stop probing and switch to `manual_user_execution`. That result must set `manual_execution_required:true`, `manual_delivery_required:false`, and `delivery_fallback_available:true`. First ask the user to run the trusted launcher on the source and return its complete JSON. Request the entire `Logs` directory only when the launcher is unavailable there.

## Controlled command flow

Linux/macOS launcher:

```bash
<posix_smc_launcher> diagnose_client_logs '{"connection_id":"<source_record_id>","job_id":"<exact_job_id>","region_id":"<exact_region_id>","locked_language":"<zh-CN_or_en-US>"}'
<posix_smc_launcher> diagnose_client_logs '{"mode":"local","locked_language":"<zh-CN_or_en-US>"}'
<posix_smc_launcher> diagnose_client_logs '{"mode":"local","logs_path":"<delivered_Logs_directory>","locked_language":"<zh-CN_or_en-US>"}'
```

Windows launcher: write a uniquely named JSON args file in the trusted workspace, then call the wrapper by its absolute installed path. A relative `scripts\smc.cmd` is allowed only when the exec tool explicitly sets cwd to the skill root.

```text
<install>\lib\skills\alibabacloud-smc-migration\scripts\smc.cmd diagnose_client_logs --args-file <trusted_workspace>\diagnose_client_logs_<unique_id>.json
```

Example args-file content for a local Windows source:

```json
{"mode":"local","locked_language":"<zh-CN_or_en-US>"}
```

Example args-file content after a remote source's Logs directory is delivered into the workspace:

```json
{"mode":"local","logs_path":"<delivered_Logs_directory>","locked_language":"<zh-CN_or_en-US>"}
```

The command performs four bounded operations: discover approved locations, select the latest main run, extract `Error` / `Fatal` evidence and error codes, then return the auxiliary-log chain needed for that stage.

`view_client_logs` is a bounded raw-log follow-up: each file contributes at most 12 KiB and the complete `logs` field at most 64 KiB. It returns `truncated`, `output_bytes`, `output_budget_bytes`, `per_file_budget_bytes`, `truncated_files`, and `omitted_files`. These presentation limits are applied only after structured diagnosis; they must not discard internal evidence before correlation and classification.

## Authoritative location order

| Platform | Search order |
|---|---|
| Windows | `C:\smc\go2aliyun_client*\Logs` |
| Linux | `/smc/go2aliyun_client*/Logs` → `/root/go2aliyun_client*/Logs` |

If none exists, stop automatic diagnosis. Ask for the directory where the user originally ran the SMC client. Do not broaden the path search by guessing.

When the source cannot be reached remotely, first return the `manual_user_execution` contract and ask the user to run the trusted launcher on the source. If the launcher is unavailable there, ask the user to open the locations above in order and deliver the **entire `Logs` directory with original filenames**. Once delivered, call `diagnose_client_logs` with `mode:"local"` and `logs_path`; this is still `manual_user_execution`, not `local_direct`. Do not ask for a hand-selected tail.

## Log inventory and priority

| File | Role | When to use |
|---|---|---|
| `go2aliyun_client_YYYY-MM-DD.log` / `go2aliyun_client_YYYYMMDD.log` | Client lifecycle main log | Always first |
| `go2aliyun_client_crash_<pid>_<ts>.log` | Signal, backtrace, maps, build ID | Any crash file exists |
| `client_check.log` | OS, SELinux, virtio, rsync, SSH, GRUB checks | Environment-check failure |
| `sync.log.error.log` | Sync tool stderr | Sync error first |
| `sync.log` | Sync tool stdout | Sync context and progress |
| `FSBClient_YYYY-MM-DD.log` | FSBC client data channel | FSB/block copy |
| `FSBServer_YYYY-MM-DD.log` | FSBC Server data channel | Pair with FSBClient by time |
| `FSBitmap.log` | Incremental bitmap state | FSB incremental anomaly |
| `smcss.log` | Snapshot module | Snapshot creation/release |
| `OSMProgress.json` | OSM progress | OS migration |
| `osm.log` / `osm_err.log` | Linux OSM tool output | OS conversion/upgrade |
| `var/log/leapp/leapp-report.json` | leapp inhibitors | OSM error 138-141 |
| `a2c.log` / `a2c_err.log` | A2C script output | Container analysis |
| `p2vs_tool_err.log` | Transit tool stderr | Disk init/update/GRUB first |
| `p2vs_tool.log` | Transit tool stdout | Disk init/update/GRUB context |
| `p2vs_node_module.log` | Native disk I/O module | Low-level target disk issue |
| `p2vs_node.log` | Transit scheduling/process | Connect and orchestration |
| `p2vs_cr_image.log` / `app2container.log` | Container image stage | A2C build failure |

## Lifecycle decision tree

`diagnose_client_logs` determines the last marker reached in the final run:

| Stage | Markers | Primary branch |
|---|---|---|
| 0 startup | version / background-mode marker | startup or crash |
| 1 configuration | `Load Client Data`, `Load User Config` | config parse/write |
| 2 authentication | `Verify User Account` | token/account/time/API |
| 3 environment check | `Check Source Server`, import-success marker | `client_check.log` |
| 4 task polling | `Goto Aliyun Begin`, `Replication Job` | API status/error code |
| 5 synchronization | `Do P2V Work`, `DoOSMSync`, disk/GRUB markers | auxiliary log chain |
| 6 completion | `Goto Aliyun Finished` | completed |

Branch order:

1. If a crash log is timestamp-correlated with the final main-log run, diagnose it first. A historical or timestamp-less crash file is uncorrelated evidence and must not trigger `client_crash`.
2. Otherwise use the first `Error` / `Fatal` after the final version marker and the last lifecycle marker before it.
3. If there is no `Error` / `Fatal`, check the completion marker, then `Warn` lines and abrupt end.
4. Never claim a root cause from a generic client-side “operation failed” line when the operation ran on the transit Server.

## Current-run correlation contract

Parse `run_start_at` from the timestamp on the final `go2aliyun_client <version>` marker. The final timestamp in that run is `run_end_at`; auxiliary evidence is eligible through `run_end_at + 5 minutes` to tolerate short flush or crash delays.

- Only timestamped auxiliary lines inside that window may contribute to `error_codes`, `matched_patterns`, crash classification, auxiliary error evidence, or recommended-log routing.
- Put historical files, timestamp-less files, and lines outside the window into `uncorrelated_evidence` with filename, observed time bounds, and reason. Do not copy their content into the current-run classification input.
- File modification time may help order collection but is not proof of correlation because copied Logs directories may have changed metadata.
- If the final version marker has no parseable timestamp, set `correlation_status: unavailable`; keep main-log lifecycle analysis, but do not derive a root cause from auxiliary files.

### Branch interpretation

| Branch evidence | Interpretation / next evidence |
|---|---|
| crash `SIGSEGV` | Invalid memory access; preserve `fault_addr`, `build_id`, backtrace, and matching main-log timestamp |
| crash `SIGABRT` | Active abort/assert; prioritize the final main-log errors before the crash |
| crash `SIGBUS` | Alignment or storage-pressure candidate; verify source resources through `analyze_source` before concluding |
| crash `SIGFPE` | Arithmetic failure; use the operation immediately preceding the crash as context |
| config parse/write failure | Validate the config structure and directory writability |
| authentication failure | Separate invalid/expired activation token, account authorization, system-time, and temporary service errors by exact code |
| environment-check failure | Read `client_check.log`; codes 100-108 map to unsupported OS, SELinux, virtio, rsync, SSH, GRUB binary/config/module checks |
| job `Stopped` / `Expired` | Treat as job-state evidence, not a client root cause |
| heartbeat retry exhaustion | Network continuity candidate; require timestamp-correlated evidence before recommending a network change |
| no Error/Fatal + completion marker | Completed current run |
| no Error/Fatal + abrupt end | Process termination, resource pressure, or reboot remain candidates; do not choose one without system evidence |

### Transient 8080/8703 recovery gate

When the current run shows `Connection refused`, `code=255`, or an active sync retry but the exact
cloud job remains `Running` without an error code, report only that the end-to-end path failed. This
does not prove whether the source egress, an intermediate policy, or the transit service caused it.
Obey `network_recovery_guidance`: wait for the bounded client retry, then call the controlled
diagnosis again. Do not suggest stopping, recreating, or replacing the job, and never promise that a
job mutation will allocate a different transit instance. Only after current-run retries are
exhausted and the exact job reports `InError` may Stage 6 recovery be considered.

This gate also applies when the user directly asks whether stopping/recreating would obtain another
transit instance. Do not present it as a choice, benefit, likely outcome, or fallback while the exact
job is healthy or retrying. The fixed answer is to keep the current job and observe bounded retries.

OSM error routing: 120 indicates image-repository reachability; 121-122 resource shortage; 123 security-agent conflict; 131-132 package acquisition; 133 unsupported source/target combination; 134-137 migration-tool conversion; 138-141 leapp/upgrade blockers. For 138-141, read `var/log/leapp/leapp-report.json` and report its inhibitor evidence.

## Stage 5 auxiliary routing

| Main-log evidence | Required follow-up order |
|---|---|
| `Do Connect Test` | `p2vs_node.log` |
| `InitDiskPart` / `PrepareSyncDiskPart` | `p2vs_tool_err.log` → `p2vs_tool.log` → `p2vs_node_module.log` → `p2vs_node.log` |
| FSB / FSBC | `sync.log.error.log` → `sync.log` → `FSBClient_*` ↔ `FSBServer_*` |
| rsync / `S2_*` / `S10_*` | `sync.log.error.log` → `sync.log` |
| OSM / `DoOSMSync` | `osm_err.log` → `osm.log` → `OSMProgress.json`; leapp report when applicable |
| update disk/partition | `p2vs_tool_err.log` → `p2vs_tool.log` → `p2vs_node_module.log` |
| snapshot / smcss | `smcss.log` |
| `DoGrub` | `p2vs_tool_err.log` → `p2vs_tool.log` → `p2vs_node.log` |
| A2C / `DoAnalyze` | `sync.log.error.log` → `a2c_err.log` → `app2container.log` → `p2vs_cr_image.log` |

Core interpretation: the client main log identifies **which step failed**; transit `p2vs_*` / `FSBServer_*` logs often identify **why** a synchronization step failed.

## Evidence precedence and conflicts

Use this precedence when existing error documentation differs:

1. Current-run raw log evidence with timestamp and filename.
2. `query_job` and `query_test_run_reports` for the same job/run.
3. The routing and file meanings in this workflow.
4. Generic ERR knowledge-base suggestions.

Do not use old documentation that treats every sync failure as rsync, treats `go2aliyun_client.out` as the main log, or tells the user to search an unverified path. Do not treat `S2_R255` / `S10_R255` as a proven rsync cause until `sync.log.error.log` or `sync.log` confirms it.

## Code-owned client log output

Pass literal `locked_language` to `diagnose_client_logs`. The command renders the complete localized
`message` for both the diagnosis report and the `manual_user_execution` boundary. Render that field
verbatim and stop when `assistant_turn_terminal:true`; do not rebuild, translate, summarize, or fill
any report field in model prose.

The code-owned report contains access scenario, source and log locations, current-run window,
lifecycle stage, diagnosis status, error codes, transfer sample, configured limit, bandwidth
consistency, evidence-supported conclusion, duration risk, correlated and uncorrelated evidence,
and the next boundary. Missing values and language selection are code decisions.

The code-owned manual boundary contains the original and current access scenario, automatic-read
failure classification, execution location, platform launcher, required JSON including
`locked_language`, default Logs locations, complete-JSON return requirement, and complete-directory
fallback. The model only routes the user's returned JSON or delivered directory into the next
controlled call.
