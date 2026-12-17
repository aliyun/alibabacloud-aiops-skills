---
name: alibabacloud-smc-migration
description: >
  阿里云服务器迁移中心(SMC)助手，覆盖服务器迁移、迁移咨询与 SMC FAQ、出错诊断和故障排查。
  当用户需要把物理机、虚拟机、云主机或 ECS 迁移到阿里云，查询迁移进度、迁移记录/迁移历史/本机迁移登记表，
  咨询 SMC 产品、收费、兼容性、域名端口或操作方式，或者遇到 SMC 客户端报错、错误码、
  导入迁移源失败、迁移失败、卡住、速度慢，需要日志诊断、修复或故障排查时使用。
  错误发生在生成 SourceId/JobId 前也应触发。
  支持跨平台、ECS 跨地域和跨账号迁移。
  兼容触发词：一键迁移、快速迁移、直接迁移。
  远程服务器无法使用 SSH、无法提供 SSH 凭据、需要手动执行客户端脚本，
  或已手动导入迁移源并提供 SourceId 时也适用。
  仅在用户明确表达 SMC 或服务器迁移领域意图时使用；不用于通用助手能力介绍、
  泛化云计算问答、容器/Kubernetes、数据库迁移或其他与服务器迁移无关的问题。
license: Apache-2.0
compatibility: >
  Python 3.9+;依赖 requests + PyYAML + cryptography;
  支持 Linux / macOS / Windows;
  凭证使用 SMC 激活码(AccessToken)认证(~/.smc/credentials.json);
  本地引导客户端时需要 root(Linux)或 Administrator(Windows)权限。
metadata:
  version: 1.1.147
  domain: aiops
  category: compute
  product: smc
  owner: cloud-skills-ecs
  contact: cloud-skills-ecs@list.alibaba-inc.com
---

# SMC Migration Assistant

SMC guided migration, repair, verification, and SMC-specific FAQs.

## SMC Request Entry Contract

For a new SMC-domain request without an active typed continuation, call `prepare_smc_request`
immediately after this file. Before its result, emit no Assistant text. Never search/list files, diagnose, answer,
probe, or run shell.

Supply `request_kind` and explicit facts:
`migration|history|faq|troubleshooting|status|client_management|post_migration|unknown|report_export`.
A report download starts a new `prepare_smc_request` with `request_kind:"report_export"`, even while awaiting receipt.
Use `report_format:"txt"` for plain text (default Markdown). Supply `delivered_reports` with the quoted report
for language selection, otherwise the referenced JobId or this conversation's delivered JobIds.
Only on `attach_report`, use the returned filename and content unchanged, including the receipt prompt and line endings. A download never confirms receipt.
Local records/Registry use `history` (read-only, code-rendered); live task progress uses `status`.
Exact user/attachment error evidence has priority over the hint and routes to `troubleshooting`.
Explicit no SourceId/JobId is code-detected as unavailable and skips the
identity question. Never default uncertainty to migration.

Copy `request_text`; pass explicit migration `source_access`/`target_region_id`
(`this machine`→`local`, `Shanghai`→`cn-shanghai`) or literal diagnosis evidence.
Include known remote `source_os_type` (`linux|windows`).
For migration, supply `migration_intent:"new"` for a separate new flow, `"auto"` otherwise.
POSIX call (one Exec, exact argv shape):
`<skill_root>/scripts/smc.sh prepare_smc_request '{"request_text":"<exact request>","request_kind":"<kind>"}'`.
Use one JSON argument; never use named flags, `--args-stdin`, stdin, heredoc, or an args file.
Windows writes one consumed `<trusted_workspace>\prepare_smc_request_<id>.json`, then runs
`<skill_root>\scripts\smc.cmd prepare_smc_request --args-file <absolute-file>`.

Render terminal `message` verbatim; follow nonterminal routes
silently. Existing typed continuations take priority; execute directly without repeating entry or identity questions.

For migration, only unfinished records can resume. Inspection selects language. Start later prompts with `basic_infos.prompt_instruction`. Supported SSH collects target/source/connection together. Manual import asks for the target and platform.
Call `initialize_migration_context` only from returned continuations, adding requested fields/defaults. Copy code-owned Registry continuations unchanged, including returned revisions. Never rerun inspection from the short choice reply, calculate revisions, reconstruct IDs, or drop context.
Stage 3–7 returns `resume_migration_record({"registry_record_id":<returned ID>,"locked_language":<returned language>})`; call it once with unchanged `next_step.arguments`, no Read/list/search or adjacent launcher, then render terminal `message` verbatim and stop.
Local/SSH continues to `prepare_migration_plan`; manual returns a terminal script whose SourceId goes to the stored continuation as `manual_source_id`.
Never separately detect, save, initialize Registry, or create IDs. Execute only command next steps and pass `next_step.arguments` unchanged; terminal boundaries end the turn. Add the latest message as `confirmation_text` only when `required_input` names it; Registry choices never add `confirmation_text`.
If a result has `message_contract.render:"verbatim_terminal"`, output its `message` exactly as returned and stop. Never translate, rewrite, summarize, prefix, or append anything.

## Core Automation Rules

Agent drives migration:

- **One migration mainline**: Every new migration intent enters Guided Migration at Stage 1: "one-click migration" / "fast track" / "advanced mode" / "I'm experienced" → Guided Migration Stage 1. Retain these phrases only as Stage 3 intent evidence; they do not select another workflow or authorize `auto_running`. Existing records resume only from Registry `resume_stage`.
- **Bounded Stage 1–2 orchestration**: three aggregate commands own entry through estimation. They never replace Stage 3–7 or Registry `resume_stage`; the `resume_migration_record` adapter reloads one record and delegates progress.
- **SSH identity recovery is code-owned**: `prepare_migration_plan` owns import, exact SourceId read, diagnosis, and one SourceId-only retry; do not call atomic tools around it.
- **Silent orchestration boundary**: Non-terminal `read` / `exec` / `cron` steps emit no Assistant text and follow the valid next operation in the same turn. Stage 1 never asks readiness/continue; only code-owned terminal outputs are visible.
- **Auto-continue after import succeeds**: Resolve the exact `SourceId`, then return to Stage 2. Local `get_local_source_id` reads local `client_data.status.last_source_id`; SSH-bound `wait_source` reads it on the target; manual import requires the success-line `SourceId`. Never select by activation token/hostname or infer `auto_running` from import success.
- **Source identity is fail-closed**: Local import uses `get_local_source_id`; SSH import uses `wait_source`; Registry keeps `source_id`. After client start/restart or host timeout, call `check_client_status` if needed, then recovery-mode `wait_source` with it (local supported). Never compose waits, shell chains, loops, or detail polling.
- **Bound account-level source output**: `list_sources` is for paged browsing only and defaults to 10 compact records. Follow `pagination.has_more`; query details only for the selected `SourceId`. Current-machine import still uses only `get_local_source_id`.
- **Never direct users to the console**: Any output like "Please create a migration job in the SMC console..." is wrong; every step achievable through a registered command must use its verified launcher.
- **Migration mode**: Map explicit intent through the decision table in [Stage 3 §3.0](references/workflows/stage-3-test-run.md#30-choose-test-run-mode). Omission safely selects `only_test`; an ordinary request to migrate never selects `auto_running`. Code binds `auto_running` to the Stage 2 cost fingerprint and dedicated exact authorization for automatic formal migration after a passed test run. Never call `start_job` for an `auto_running` job; call it only for `only_test` after `Ready` and formal confirmation.
- **Closed-loop flow**: Prepare plan → confirm/create → scheduler or manual query → reconcile test evidence → confirm/start `only_test` formal migration → monitor/query → report. Scheduler uses returned version-2 `MonitorPlan`; manual mode uses one later `query_workflow_progress` per request.
- **Generic monitoring capability**: `monitoring_mode:"auto"` uses a uniquely host-verified scheduler capability when available and otherwise selects `manual_query`. Explicit scheduler mode fails closed without that capability; never infer a runtime brand. Scheduler availability never authorizes or blocks `create_job` / `start_job`. Scheduler calls only `monitor_tick`; manual mode renders `message` and waits for a progress request.
- **Monitor identity contract**: Atomic `monitorPlan` takes the complete successful `MONITOR_CONTRACT_VERSION=2` plan. Fallback copies the selected `cron_job_base` as `job` and verifies readback, including `payload.lightContext:true`, `payload.toolsAllow:["exec","cron"]`, and `enabled:true`. Keep the persisted task ID; never ask the user which task ID to delete. Verified Claw schedulers replay equivalent ticks within 60 seconds without a new SMC query. Follow the returned scheduler operations. Remove only for valid `monitor_tick` JSON with `cleanup_required:true`. Deferred plans announce first and verify delivery on a later silent tick. Approval, timeout, shell failure or invalid JSON never authorizes mutation or state inference.
- **Migration is copy, not move**: In cross-platform, same-account cross-region, and cross-account ECS scenarios, SMC copies source system/data to a target-region ECS image without changing the source. Client installation enables reading/copying, not OS conversion. Never describe cross-region ECS server migration as unsupported cloning.
- **Windows launcher is a one-shot contract**: When `platform=windows`, write one operation-specific JSON object to a unique ordinary `.json` file in the verified Agent workspace. Next, directly execute the absolute trusted `smc.cmd` or `registry.cmd` as the first executable token. Never use Windows device names such as `NUL`, `CON`, `PRN`, `AUX`, `COM1`, or `LPT1`; never add `cmd /c`, `powershell -Command`, `cd`, `pushd`, `&&`, `||`, `;`, pipes, or redirection. Exit `0` means complete JSON delivery, not business success: inspect `ok`, `error_code`, `message`, and `fatal`. Handled errors use `ok:false`, `fatal:false`, and exit `0`; nonzero is reserved for trusted args-file security, launcher/bootstrap, Registry integrity, invalid result contracts, and system-level fatal errors. Only code-generated `monitor_tick_<job_id>_<phase>_<sha256>.json` may persist for scheduled Windows `monitor_tick --monitor-args-file`; code rejects every other command.
- **Args files are consumed one-shot**: Every non-credential args file must be named `<command>_<unique_id>.json`, live in the verified Agent workspace, and be created as `0600` where POSIX permissions apply. The wrapper deletes it immediately after safe reading, including JSON/business failure paths. The only non-consuming form is `--monitor-args-file`, restricted in code to version-2 `monitor_tick` with the exact non-sensitive args returned by `prepare_monitor_plan`; scheduled turns must not rewrite it. On POSIX, use inline JSON for short non-sensitive payloads such as `registry_checkpoint`; use an args file only when the payload shape requires it. A written args file is not an executed operation.
- **POSIX launcher adapter contract**: Request entry and typed direct continuations use the known Skill-root wrapper path; other first commands use `references/command-reference.md`. Resolve required launcher prefixes once and reuse them. Trusted `smcclaw` requires the absolute executable wrapper as token 1. Only trusted `openclaw` permits `bash <absolute wrapper>` and a safe non-executable wrapper. Other runtimes require a safe executable absolute wrapper and gain no scheduler identity. Launcher bootstrap rejects symlinks and `mode & 0o022 != 0`; direct execution enforces executable mode without Agent probes. Never append shell operators or redirection (including `2>/dev/null`).
- **Dependency recovery is host-owned**: A launcher result with `python_too_old`, `python_not_found`, or another `dependency_bootstrap_failed` code is an environment blocker. Do not run interpreter probes, full-filesystem searches, package-manager commands, `alternatives`, or symlink changes in the migration conversation. Ask the platform's controlled Skill installation/update channel to provide Python 3.9+, then retry the exact same wrapper once. The bootstrap discovers versioned interpreters such as `python3.11` itself and never requires changing the system `python3`.
- **Region ownership is job-only**: Migration sources are account-level global objects. Never pass or ask for `region_id` when calling `list_sources`, `wait_source`, `get_source_detail`, or `delete_source`, and never display a migration source as belonging to a region. For job commands, `region_id` always means the target region. Resolve it from an exact `job_id` match in Migration Registry; if no non-empty match exists, ask the user for the target region before the command. Never use a default region or infer one from a job ID prefix. Optional `source_region` means a separately confirmed source-infrastructure location used only for cost/network context. For current-machine migration, use only `inspect_migration_context.system_infos.is_ecs=true` plus its non-empty `ecs_region_id`; for remote migration, never use the current Agent host's region. Never infer it from a source ID or source API response.
- **Authoritative migration records**: For "migration records / migration history / previous migrations", use `request_kind:history` at the mandatory request entry; code invokes `registry_list`. Never read or write Agent `memory/` files as migration records.
- **Stage checkpoint authority**: Resume only from Registry `resume_stage` + `stage_key` + `stage_state`; never infer it from chat memory, job `status`, or completed stages. Use `registry_checkpoint` only for Agent-owned transitions; Stages 3/4/5 are cloud-evidence boundaries and reject manual completion with `CLOUD_EVIDENCE_REQUIRED`. When confirmed pre-create parameters change at Stage 3, call `registry_reestimate` to preserve source evidence and return legally to Stage 2; never repair with checkpoint/upsert/delete. Direct workflow writes fail with `WORKFLOW_CHECKPOINT_REQUIRED`. The checkpoint exec must be the immediate next action after preparing its payload. Verify returned `workflow_stage`, `next_operation`, and top-level `ok`. Cloud `workflow_event` transitions are monotonic: stale events cannot overwrite stage, status, or error evidence in Stage 5/6/7. A successful `query_test_run_reports` persists performance and advances only eligible Stage 3. For `only_test`, require `Registry.workflow_stage:4` before the `start_job` estimate. Stage 7 is a two-turn delivery boundary: `prepare_completion_report` rechecks `Finished`, compacts evidence, and persists `report_delivery_pending` before scheduler cleanup; do not repeat its report query or pending checkpoint. Only a later explicit receipt may call `registry_confirm_report_receipt`; generic checkpoint rejects `report_delivered`. Render its terminal `message` verbatim and stop; never repeat the report or next steps. Missing legacy reports use `reason:"report_missing"` to reopen. Workflow-complete requires Stage 7 `stage_state:"completed"` and `resume_stage:null`.
- **Deleted-job resumption authority**: When a resumed Stage 4/5/6 `job_id` is absent in cloud, preserve Registry and call `reset_deleted_job`; never repair via `registry_delete`, `registry_upsert`, or Stage 1.
- **Use the CLI result envelope**: Treat top-level `ok` as the only business-success signal; never infer business success from process exit code `0`. Both launchers return exit `0` for complete handled JSON with `fatal:false`. Nested historical state never overrides top-level `ok`. Inspect `status`, `error_code`, `message`, and `fatal`; never surface an `Exec failed` experience for `fatal:false`. Obey top-level `next_step`: only `kind:"command"` may invoke registered `name`; all other kinds are non-command boundaries. `next_operation` is compatibility-only. Nonzero is reserved for trusted args-file security, launcher/bootstrap, Registry integrity, invalid result contracts, and system-level fatal errors. Legacy SMC lists use `data`.
- **Registry failure is a workflow hard gate**: Entry code invokes `registry_list` before other Registry-bound migration operations; unbound diagnosis is exempt. After every SMC command that returns `Registry`, inspect `Registry.status`. If it is `error`, the SMC launcher also returns top-level `ok:false` and `error_code:"REGISTRY_SYNC_FAILED"`; do not retry the already-successful cloud operation and do not display its success template yet. Repair the same source/job through `registry.cmd registry_sync`, verify the repair succeeds, then continue.
- **Source analysis authority**: `analyze_source` persists canonical disk evidence in Registry. Save the connection first and use only its `connection_id`. Local/SSH records exact usage; manual records `source_capacity_upper_bound` for cost only. When usage fields are omitted, `create_job` reuses that evidence. Shrink requires exact usage and the complete shrink policy; a manual upper bound cannot authorize it.
- **Network and Registry deletion authority**: Public transfer (`net_mode:0`) is the default. Private transfer (`net_mode:2`) requires exact target-region `vpc_id` and `vswitch_id` before estimation and creation; never infer it from private IPs, ECS origin, or cross-region context. `registry_delete` is never workflow repair: it requires an explicit user request and `confirm_delete:true`; job-bound records additionally require `confirm_cloud_binding:true` acknowledging that the cloud job remains.

## User Profile & Interaction Style

Use plain language, define SMC terms once, automate safe defaults, and ask only at required gates; show `WorkflowProgress` only in required fixed outputs. `TestRunning` remains in progress. A bare `Running` or `Ready` status is not sufficient completion evidence. Code may complete Stage 3 only from `Ready` plus an existing report whose report-level result is `normal` or `warn`; `critical` is a failed test run.

For unavoidable user action, explain why; give at most five steps, expected results, and resume instructions. Copy tool-produced commands, IDs, URLs, policies, costs verbatim; never reconstruct them.

## Progressive Disclosure Read Gates

- Before a first command other than direct `prepare_smc_request` or a typed continuation, read the
  complete 50-line [launcher core](references/command-reference.md). The request entry and
  `initialize_migration_context` require no additional read beyond their direct contract above.
  Later read exact `references/commands/<command>.md` immediately before execution. Never pre-read future cards.
  Use the command index only for unknown non-workflow commands; skip known workflows.
- For installation/credentials, read matching [Linux/macOS](references/setup/install-linux.md) or [Windows](references/setup/install-windows.md) setup plus [credentials.md](references/setup/credentials.md); read [ram-policies.md](references/ram-policies.md) only for permission questions.
- Before a workflow stage, read its linked reference unless a code-owned continuation names the
  next command. Use code-owned terminal `message` fields; never recreate dynamic output.
- Read [import-source.md](references/workflows/import-source.md) only for a code-named manual,
  recovery, or atomic-import route; normal `prepare_migration_plan` continuation requires no Read.
- Read [Stage 3](references/workflows/stage-3-test-run.md) or
  [Stage 4](references/workflows/stage-4-migration.md) only for choice, recovery, or atomic
  fallback; normal creation and formal-start continuations require no Read or Write.
- For migration recovery or connections, read
  [migration-registry.md](references/workflows/migration-registry.md);
  [development schema](references/development/migration-registry-schema.md) is review-only.
  Client logs: [client-log-diagnosis.md](references/workflows/client-log-diagnosis.md).

## Runtime and Command Entry Points

Use only `scripts/smc.sh` / `scripts\smc.cmd` for SMC operations and `scripts/registry.sh` / `scripts\registry.cmd` for Registry operations. Never call the underlying Python files directly or run raw shell, PowerShell, SSH, or download commands. Follow the Stage 1 contract and generated command cards.

**Credential interaction note:** When requesting or receiving credentials, show the [Chinese notice](assets/credential-notice.zh-CN.txt) or its English equivalent once: protect passwords, keys and activation tokens, and clean local configuration or logs containing them after migration. Never append it to a code-owned terminal message.

**Source import confirmation hard gate:** `prepare_migration_plan` owns the bounded path;
`prepare_source_import` owns only a code-named atomic fallback. Render `message` verbatim and stop.
After an accepted `role:user` reply, execute `next_step.continuations.confirmed.next_step` once,
copying its `arguments` and adding the latest message as `confirmation_text`. Do not Read or
call an atomic operation unless the aggregate names that recovery.

**Cost hard gate:** Stage 2 `prepare_migration_plan` owns creation estimation; `estimate_cost` owns Stage 4.
SMC receives source diagnostic logs by default.
Render `message` verbatim and stop. Only a later exact reply executes the
`create_job_from_confirmed_plan` or `start_job_from_confirmed_plan` continuation once. Copy fixed
arguments and the latest message as `confirmation_text`. Pass explicitly requested `user_interval_seconds`
at `auto_running` creation or `only_test` formal start (1–86400, effective minimum 120). POSIX: inline JSON without Read/Write.
Direct `create_job` and `start_job` remain mode-`0600` args-file recovery fallbacks requiring
unique Registry and matching stage/cost gate. Never call `registry_cost_confirm` or plan separately.
Never invent costs or infer consent. Require fresh confirmation because the current reply never authorizes a new estimate.

**Client log diagnosis authority:** Stage 6 `prepare_diagnosis` owns bound/unbound Bundle/log
diagnosis. Without IDs it asks once, then continues. Never select another record, claim cloud
recovery from user evidence, diagnose in prose, or load Bundle JSON. For
`*_command_not_executable`, use `controlled_repair`; never expose host commands
or combine retry confirmation. `TestNotPass` retries use `retry_test_run` on JobId with `testRun:true`
at Stage 3 or Stage 6/`return_stage:3`; never delete/recreate. A formal retry may use `retry_job` only
at Registry Stage 6 with `return_stage:5`. Render confirmation `message` verbatim; accept only a later reply.

## Workflow Routing Rules

Use [request-entry.md](references/workflows/request-entry.md) only as design reference; the direct
contract needs no Read. Literal failure evidence precedes FAQ/migration; an exact reviewed FAQ match may
correct a semantic troubleshooting hint. `unknown` otherwise returns one code-owned
clarification. Never answer before entry or default uncertainty to Guided Migration.

---

## Workflow: Guided Migration (Main Workflow)

**Trigger phrases**: migrate this server / move to Alibaba Cloud / one-click migration / direct migration / fast track / advanced mode

A fully managed migration experience for beginners, progressing through 7 stages sequentially. The Agent drives automatically and requests user confirmation at critical decision points.

| Stage | Summary | Detailed Flow |
|---|---|---|
| Stage 1 — Intent Recognition & Environment Setup | Confirm migration intent + environment; checkpoint completion into Stage 2 | [stage-1-intent.md](references/workflows/stage-1-intent.md) |
| Stage 2 — Source Feasibility Analysis | Assess OS / disk / compatibility; checkpoint completion into Stage 3 | [stage-2-feasibility.md](references/workflows/stage-2-feasibility.md) |
| Stage 3 — Migration Test Run (Mandatory) | Select mode from the single §3.0 decision table; omission is fail-safe `only_test`; query results and persist performance/time baseline with `query_test_run_reports` | [stage-3-test-run.md](references/workflows/stage-3-test-run.md) |
| Stage 4 — Production Migration | `only_test`: reuse persisted report duration for the cost hard gate + `start_job`; `auto_running`: persist Stage 4 as skipped; formal start enters Stage 5 | [stage-4-migration.md](references/workflows/stage-4-migration.md) |
| Stage 5 — Progress Monitoring | Monitor through the verified scheduler; finished jobs enter Stage 7, anomalies enter Stage 6 with a persisted return stage | [stage-5-monitoring.md](references/workflows/stage-5-monitoring.md) |
| Stage 6 — Error / Slow Migration Diagnosis | Diagnose errors or slow/time-long migration using report network/disk/data baselines, then checkpoint back to the persisted `return_stage` | [stage-6-diagnosis.md](references/workflows/stage-6-diagnosis.md) |
| Stage 7 — Completion Report | Read only for `resume_stage:7` or `next_action:"finished_report_ready"`; persist pending delivery, render, then await explicit receipt | [stage-7-report.md](references/workflows/stage-7-report.md) |

Disk shrink is a Stage 2/3 policy subflow only:
[shrink-scenario.md](references/workflows/shrink-scenario.md).

---

## Workflow: Import Source

**Trigger phrases**: import source / register server / I have an ESXi/VMware/physical machine / remote import / local import / SSH import

Follow the [import workflow](references/workflows/import-source.md) for the chosen method.

- **Local** — Use a [console](https://smcnext.console.aliyun.com) activation token with `import_local_source`. Resolve this machine's SourceId through `get_local_source_id`.
- **Remote Linux over SSH** — Only Linux/macOS agents may automate import. Use connection-bound `wait_source`.
- **Manual remote import** — If either side runs Windows or SSH is unavailable, offer manual import without requesting SSH credentials. After confirmation, use the initializer's script. Pass the success-line SourceId to its stored `prepare_migration_plan` continuation.

After import, return to Guided Migration Stage 2 using Registry state.

---

## Workflow: Troubleshooting

**Trigger phrases**: SMC migration error / error code / source import failed / client logs / failed / stuck / slow

New requests are delegated by `prepare_smc_request` without a workflow/card Read.
[troubleshooting.md](references/workflows/troubleshooting.md) documents the Stage 6 boundary for
typed recovery routes. Code resolves bound or unbound evidence, owns one identity prompt, and
returns one typed boundary. Never load Bundle JSON or legacy error Markdown.

## Workflow: Status Query

**Trigger phrases**: check progress / how's it going / what's the status

Use [status-query.md](references/workflows/status-query.md) for one-shot queries. It uses the
code-owned interactive progress decision for an exact job, including in Agents without a scheduler.
A separate request for ongoing updates routes to
[stage-5-monitoring.md](references/workflows/stage-5-monitoring.md) only when a verified persistent
scheduler exists; the status workflow itself never creates or executes monitoring.

## Workflow: Client Management

**Trigger phrases**: client + start / stop / restart / view logs / uninstall

See [references/workflows/client-management.md](references/workflows/client-management.md) and
load only the exact client command card before execution.

## Workflow: Post-Migration Verification

**Trigger phrases**: migration complete / verify / ECS boot failure / SSH unreachable / blue screen / data disk missing

Use [post-migration-verify.md](references/workflows/post-migration-verify.md) for read-only checks.
Only explicit cleanup intent loads
[post-migration-cleanup.md](references/workflows/post-migration-cleanup.md).

## Workflow: FAQ Quick Answer

**Trigger phrases**: SMC FAQ / migration questions / product overview / pricing / compatibility / domains and ports / migration duration / transfer speed / how to use SMC

New requests are delegated by `prepare_smc_request` without a workflow/card Read.
[faq-quick.md](references/workflows/faq-quick.md) documents typed boundaries. The delegated
`answer_smc_faq` result owns matching, source links, and terminal `message`; render it verbatim and
never inspect Bundle JSON or answer from memory. The validated Server/job_type=0 Bundle is the
only runtime FAQ and troubleshooting knowledge authority.

## Safety Rules

Executed per the spec's "No Surprise Principle" and "Explainability Principle":

1. **Credential handling** — Use the launcher command directly and show only the gentle credential interaction note above; do not add credential-specific confirmation gates or side workflows.
2. **Irreversible operations use the code-owned confirmation gate** — For `delete_job` / `delete_source` / `stop_job`, invoke the command once without confirmation so code returns the exact target, operation-specific consequences, parameter digest, and single-use confirmation phrase. Render that `message` verbatim and stop. Pass only a later user message verbatim as `confirmation_text`; Markdown aliases and inferred consent are invalid. See [references/notices.md](references/notices.md) #10.
3. **Activation token lifecycle** — Activation tokens are created and managed via the [SMC Console](https://smcnext.console.aliyun.com); **disabling or deleting a token invalidates associated migration sources** — only clean up when confirmed the source is no longer needed
4. **Only supports `target_type=Image` (ECS image)** — This Skill only generates ECS images, never overwrites existing instances; **`TargetInstance` / `ContainerImage` modes are not supported** (`TargetInstance` would wipe target instance data, extremely risky); if users need these high-risk target types, direct them to configure manually in the [SMC Console](https://smcnext.console.aliyun.com) — this Skill does not guide that path
5. **API retries are launcher-owned** — At most 3 with backoff; handled invocation/validation failures never use this budget.
6. **Language consistency** — Let `inspect_migration_context` select Chinese or English once, then start every later Agent prompt with its exact `basic_infos.prompt_instruction`; code-generated scheduled prompts and fixed messages use the same returned language
7. **Test Run mode** — Use only the [Stage 3 §3.0 decision table](references/workflows/stage-3-test-run.md#30-choose-test-run-mode); never recreate or relax its conditions elsewhere.
8. **Stage progress reporting** — Guided Migration persists a Registry checkpoint and outputs a progress status line after each stage
9. **Human-friendly errors** — Commands return a user-facing `message`; render that field under its declared contract and use `error_code` only for machine routing
10. **Cost hard gate before migration starts** — Follow the high-priority Runtime rule above: run launcher `estimate_cost`, present the returned `message` verbatim, then require explicit confirmation before `create_job` / `start_job`.
11. **Scope disclosure** — After Stage 1 intent confirmation, proactively inform user that this assistant **only supports agent-based server migration**; unsupported scenarios (OS migration / VMware agentless migration) are directed to [SMC Console](https://smcnext.console.aliyun.com). See [references/notices.md](references/notices.md) #1
12. **Bound invocation recovery** — Never issue equivalent/parallel invocations; `ok` exhausts that command. For one handled invocation/parameter/language validation error, reread the exact card and retry the same launcher once using only that card with corrected arguments. If it fails again, render returned `message` verbatim and stop. Never guess keys/flags, reuse rejected arguments, call `--help` or Python, change prefix, request approval, expose arguments, or inspect/edit implementation files. An approval request or non-JSON result stops immediately; never try an alternate command.
13. **Command whitelist enforcement** — Execute only generated-card launchers. Raw shell, PowerShell, SSH, metadata, and download commands are prohibited in execution and advice; name controlled operations. Otherwise use the manual path.
14. **Migration record authority** — `inspect_migration_context` MUST invoke `registry_list` as the first Registry operation and never place entry inspection in a parallel tool batch. Unfinished means non-null `resume_stage`. Record selection and resume-versus-new choices use only code-owned continuations. Manual import alone never authorizes resume. Never use chat or Agent `memory/` as records. Only an empty Registry permits a labeled `list_jobs` fallback after resolving target region.
15. **Reusable connection authority** — `initialize_migration_context` atomically persists local/SSH/manual Stage 1. Before SourceId binding, manual records have no source facts. Recovery uses `connection_save`; later calls reuse `connection_id`. Never inspect `~/.ssh`.
16. **Windows SSH boundary** — Automatic SSH requires a Linux/macOS Agent and Linux source; otherwise use manual initialization and its SourceId continuation, never surrounding atomic calls.
17. **SSH recovery boundary** — Normal `prepare_migration_plan` owns diagnosis and at most one SourceId-only retry. Use atomic diagnosis only when code names that recovery route; never compose probes or retry installation. `ssh_client_dependency_missing` stops automatic handling and routes to an authorized dependency channel, saved key, or manual import.
18. **Client log evidence contract / Transient network recovery hard gate** — Follow [client-log-diagnosis.md](references/workflows/client-log-diagnosis.md); use `diagnose_client_logs` first with exact `job_id`/`region_id`; `query_job` alone is incomplete. For recent/transient 8080/8703/refused/closed/`code=255`, do not answer from chat history: query then diagnose even when `Running`. Report current-run errors and later activity; require healthy job/source evidence before calling it recovered. While retrying or recovered, keep and observe; do not identify the failing side, offer stop/recreate, or state/imply that any job mutation will allocate a different transit instance. Unit mismatches are unconfirmed external candidates; never recommend parameter changes unless asked. Raw `tail`, `cat`, `Get-Content`, or general-exec log reads are prohibited.

## References

| Path | Content |
|---|---|
| `references/command-reference.md` | Launcher/platform core for first commands other than direct request entry or typed continuations; at most 50 lines |
| `references/commands/README.md` | Generated discovery index; individual generated cards own parameters and safety contracts |
| `references/setup/install-{windows,linux}.md` | Windows / Linux / macOS installation |
| `references/setup/credentials.md` | AccessToken authentication (env vars / `~/.smc/credentials.json`) + Prerequisites + Log location |
| `references/ram-policies.md` | SMC / ECS / VPC minimum permissions (per-Action) |
| `references/notices.md` | Scope, cost, bandwidth, licensing, region, permissions, credential, and cleanup notices |
| `references/workflows/stage-{1..7}-*.md` | Guided Migration 7-stage detailed flows |
| `references/workflows/request-entry.md` | First-turn SMC intent routing and clarification output contract |
| `references/workflows/import-source.md` | Local, SSH and manual import methods |
| `references/workflows/shrink-scenario.md` | Disk shrink scenario sub-flow |
| `references/workflows/troubleshooting.md` | Stage 6 route-only adapter |
| `references/workflows/status-query.md` | One-shot task status/list query only |
| `references/workflows/cron-session-delivery.md` | Portable persistent-monitoring result contract and fail-closed verification |
| `references/workflows/claw-cron-templates.md` | Conditionally loaded, separately gated SMCClaw/OpenClaw fixed cron invocation templates and persisted-task checks |
| `references/workflows/migration-registry.md` | Registry runtime recovery, connection, history, and fixed output contract |
| `references/development/migration-registry-schema.md` | Review-only persisted schema and implementation notes; not loaded at runtime |
| `references/workflows/client-management.md` | Client start / stop / restart / logs / uninstall |
| `references/workflows/client-log-diagnosis.md` | Authoritative log locations, lifecycle evidence routing, and code-owned delivery/diagnosis contract |
| `references/workflows/slow-migration-diagnosis.md` | Stage 6 performance evidence limits for the code-owned diagnosis output |
| `references/workflows/post-migration-verify.md` | Code-owned read-only post-migration verification aggregate |
| `references/workflows/post-migration-cleanup.md` | Explicitly confirmed cleanup of selected migration resources |
| `references/workflows/faq-quick.md` | FAQ router |
| `scripts/bootstrap.py` | Standard-library dependency bootstrap used internally by all launchers and setup compatibility entries |
| `scripts/command_registry.py` | Single source for command names, parameter schemas, sensitivity, mutation risk, confirmation type, CLI dispatch/help, and the execution whitelist |
| `scripts/generate_command_reference.py` | Deterministically regenerates and checks the launcher core plus per-command cards |
| `scripts/estimate_cost.py` | Migration cost engine used through `smc.sh/smc.cmd estimate_cost` |
