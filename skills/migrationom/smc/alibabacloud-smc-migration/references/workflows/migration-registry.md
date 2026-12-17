## Migration Registry — Runtime Recovery Contract

This runtime card exposes only fields and actions required to resume, route, and report migrations.
The complete record schema is a separate development-only reference and is not a runtime read gate.

## Contents

- [First operation and runtime view](#first-operation-and-runtime-view)
- [Stage Checkpoint Contract](#stage-checkpoint-contract)
- [Source identity and cost gates](#source-identity-and-cost-gates)
- [Reusable Connection Schema and authority](#reusable-connection-schema-and-authority)
- [Session resumption](#session-resumption)
- [Migration record query](#migration-record-query)

Use the complete `<posix_registry_launcher>` prefix selected by
`references/command-reference.md`. Inline JSON remains supported for short non-sensitive launcher
commands. Sensitive `connection_save` input uses a consumed `0600` args file. Inline sensitive JSON is rejected.
Passwordless SSH may use non-sensitive `auth_type:"default"` inline; it delegates identity selection
to the Agent process's normal OpenSSH configuration and never scans or reports private-key files.

## First operation and runtime view

`inspect_migration_context` invokes `registry_list` alone as the first Registry operation in each new migration conversation.
Never call or parallelize it separately on that path. An unfinished record has `resume_stage` not null, including a
finished cloud job whose report delivery is pending.

The aggregate Guided Migration entry passes internally
`{"entry_mode":"guided_migration","locked_language":"<zh-CN_or_en-US>"}`. A history query omits
`entry_mode` but still passes the detected `locked_language`. The code-owned `entry_route` has exactly these outcomes:

| Kind | Next action | Reply |
|---|---|---|
| `empty` | `start_stage_1` | Continue silently to Stage 1. |
| `single_unfinished` | `inspect_single_candidate` | Compare the candidate with supplied identity; resume silently only on an exact match. |
| `completed_only` | `start_stage_1` | Treat completed records as history and continue silently. |
| `ambiguous` | `select_registry_record` | Select only among unfinished records and stop. |

For the first three routes, never add a readiness/continue question; the next code-owned import,
missing-information, cost, recovery, or completion boundary supplies the first visible reply. Only
`ambiguous` is terminal: `assistant_turn_terminal:true` and
`message_contract.render:verbatim_terminal` forbid any prefix, suffix, summary, reconstruction, or
later launcher operation in that turn.

Fixed entry-choice outputs use code values only. `registry_list` owns the localized unfinished-only
ambiguous choice message, row selection, missing values, escaping and reply instruction. Completed
records remain available to explicit history queries but never enter this choice table. The Agent
renders a returned selection message verbatim and never fills a parallel documentation table.
Each displayed record number has one code-owned continuation whose fixed arguments preserve the
original Stage 1 request and bind that number to the exact persisted record ID. The Agent selects
only the continuation accepting the exact latest reply; it never maps the number with another
Registry read or inserts a record ID itself.

When multiple unfinished records are displayed, the same fixed message also accepts
the localized `start new migration` choice. Its code-owned continuation preserves the original request
and exact Registry revision, keeps every listed record, and initializes a separate migration only
if the revision is unchanged. The Agent never calculates or reconstructs that revision.

When exactly one unfinished record does not match the current source or target region,
`inspect_migration_context` owns a second fixed terminal template:

An `entry_context` match is valid only when its `target_region_id` also agrees with the record's
persisted `region_id`. The persisted region is authoritative once the workflow has bound a job;
a stale entry context or record name must not silently resume a task for another region. Such a
record follows the same fixed resume-versus-new boundary below.

| Output part | Fixed contract | Owner |
|---|---|---|
| Title | `Choose How to Continue` (localized) | `code` |
| Record table | migration source, current stage/state, resume stage, status, updated time | `code`, from the sanitized Registry candidate |
| Resume option | `resume existing` (localized) | `code`; resumes only the bound record from `resume_stage` |
| New option | the localized `start new migration` choice | `code`; preserves the old record and initializes separately |
| Reply instruction | exactly one localized option | `code` |

Render this message verbatim and stop. A later exact reply executes only the matching continuation.
Both continuations carry the original request context and selected record ID; the Agent never
reconstructs them. The new-migration continuation is atomic with Registry selection validation: if
the single unfinished set changed or the record now exactly matches, it returns to inspection and
does not create a record.

Runtime routing reads only:

| Purpose | Fields |
|---|---|
| identity | `id`, `source_id`, `job_id`, `region_id`, `source_identity` |
| resume | `resume_stage`, `stage_key`, `stage_state`, `return_stage`, `stage_reason` |
| gates | `cost_gate.status/purpose/subject_id/fingerprint`, `test_run_mode` |
| evidence | `source_analysis`, `test_run_performance`, `status`, `error_code` |
| delivery | `image_id`, `image_name`, `updated_at` |

Do not infer the next stage from cloud `status`, conversation memory, or the largest completed
stage. `resume_stage` is authoritative.
Import success → fill `source_id`, `status:"ready"`; do not fill `region_id`, which
belongs to `job_id` and remains empty until a job is known.
Job-scoped calls resolve only from an exact Registry `job_id` match.

`source_analysis` is the last successful controlled analysis; successful analysis writes its
canonical shape. `test_run_performance` is the cross-session Stage 4 cost baseline.

## Stage Checkpoint Contract

| Stage | Key | Unique completion |
|---|---|---|
| 1 | `intent` | `complete` → Stage 2 |
| 2 | `feasibility` | confirmed creation cost → `complete` → Stage 3 |
| 3 | `test_run` | authoritative pass → Stage 4, or `auto_running` → Stage 5 with 4 skipped |
| 4 | `migration` | formal start → Stage 5 |
| 5 | `monitoring` | `Finished` → Stage 7 |
| 6 | `diagnosis` | `complete` → persisted `return_stage` |
| 7 | `report` | pending delivery → later explicit receipt → terminal |

Agent-owned transitions use `registry_checkpoint`; cloud observations use code-owned
`workflow_event`. Direct workflow-field writes fail with `WORKFLOW_CHECKPOINT_REQUIRED`.
Every `registry_checkpoint` call carries the conversation's literal `locked_language`.
Idempotent repeats are safe; invalid jumps fail closed.

Stages 3, 4, and 5 are cloud-evidence boundaries and cannot be completed through
`registry_checkpoint`. Test pass, formal start, and job finish are persisted only by their owning
SMC commands. When pre-create parameters change at Stage 3, call `registry_reestimate` once; it
preserves connection/source identity and analysis, removes Stage 2 from completed stages,
invalidates the old creation-cost gate, and returns to Stage 2. It is unavailable after a job exists.

Stage 7 is a two-turn delivery protocol: a deferred scheduler renders the prepared body first and cleans up on its own delivery receipt; only the user’s later explicit receipt completes Stage 7. The immediate-cleanup order is:

1. `prepare_completion_report` persists `report_delivery_pending` and returns complete `message`;
2. Remove the current monitor by its persisted current-task ID;
3. Render returned `message`;
4. Only a later explicit receipt passed through a consumed
   `registry_confirm_report_receipt` args file completes with `report_delivered`; generic
   `registry_checkpoint` rejects that reason.

Missing legacy delivery uses `action:"reopen"` + `reason:"report_missing"` before repeating the
sequence. Never use `report_rendered` as receipt evidence.

## Source identity and cost gates

**Source Identity Contract**: `get_local_source_id` binds a `local` connection;
`wait_source` binds only remote `manual`/`ssh`. A different non-empty identity fails with
`SOURCE_IDENTITY_CONFLICT`. Rebinding is allowed only after independent verification via the
explicit `registry_repair` contract. Do not attach a region to the source.

**Persistent Cost Confirmation Contract**: `estimate_cost` stores the exact parameters/message and
returns a fingerprint. Display the message and end the turn. A later explicit user confirmation
calls `registry_cost_confirm` with its verbatim purpose-specific `confirmation_text`; code rejects
generic or scheduled-task text and stores only its SHA-256 evidence hash. The matching mutation consumes it. Identity, analysis, region,
disk/network/mode, or performance changes invalidate the gate. On resume,
`cost_gate.status:"estimated"` still needs display; `confirmed` is reusable only for its exact
operation.

`registry_delete` is never a repair operation. It requires `confirm_delete:true` after an explicit
user request. A record with `job_id` additionally requires `confirm_cloud_binding:true`, confirming
that only local Registry state is removed and the cloud task remains. Prefer `registry_sync`,
`registry_reestimate`, or exact-identity repair instead of deletion.

## Reusable Connection Schema and authority

Stage 1 saves `local`, `ssh`, or `manual` atomically through `initialize_migration_context`;
`connection_save` is a later recovery operation. A pending manual record keeps only
`script_os_type` for script selection and has no source identity or machine facts. Successful
identity resolution may backfill the new `source_id` only when the saved identity is empty or identical.
The initializer owns Registry revision validation inside the transaction. The Agent never calculates
a revision or hashes the Registry file; it only copies a revision already present in a code-owned
multiple-record continuation. An exact context is normally reused. A separately requested record is
created only while the single-record selection or full multiple-record revision is still valid; a
concurrent Registry change returns to the normal Registry choice boundary.
For a password connection, write
`connection_save_<safe_record_id>.json`, then immediately execute the exact `connection_save`
command card; explicit-key connections use the same protected path. When the user says the Agent already has passwordless SSH and supplies no key path,
save `auth_type:"default"` inline instead; never enumerate keys or create an args file for that case.
The import workflow owns the concrete local/remote examples.

Later source operations pass only `connection_id`. `connection_status:ready` means metadata and
credential references are readable, not that SSH is reachable. On the normal Stage 1–2 path,
`prepare_migration_plan` owns SSH import, exact SourceId reading, diagnosis after a read failure,
and at most one SourceId-only retry; do not call those atomic commands around it. A later
code-named atomic recovery may use `diagnose_ssh_connection` and retry only after corrected
metadata/credential. `ssh_client_dependency_missing` stops automatic handling.

`connection_save` is a non-terminal mainline operation. Keep it silent and continue to the next
code-owned import or plan boundary. A future explicit connection-status query may own a separate
renderer; never reconstruct saved connection fields in mainline Assistant prose.

`diagnose_ssh_connection` owns the localized unsupported, success and failure shapes. It fills the
connection identity, address, credential status, classification, authentication reachability,
bounded checks and typed recovery boundary, then returns
`message_contract.render:"verbatim_terminal"`. The Agent never rebuilds those fields here.

## Session resumption

After `inspect_migration_context` (or an explicit history `registry_list`), obey its code-owned
`entry_route`; do not recreate selection prose. For a single candidate, resume silently when it
unambiguously matches the named source. When it does not match, the fixed resume-versus-new
boundary above is the only choice path. Stage 1/2 may return `prepare_migration_plan`. For Stage
3–7, execute only the returned registered call:

```text
resume_migration_record({"registry_record_id":"<returned record ID>","locked_language":"<zh-CN_or_en-US>"})
```

Copy `next_step.arguments` unchanged. The command loads the exact bound record, validates its
authoritative `resume_stage`, `job_id`, and persisted target `region_id`, then delegates one
existing `query_workflow_progress` decision. Do not Read workflow/card files and do not call
`list_jobs`, `registry_list`, `estimate_cost`, `registry_sync`, `reset_deleted_job`, or a raw shell
search afterward. Its result is terminal for the current turn; render `message` verbatim and stop.
Never retry an already-successful cloud operation when Registry sync failed; code repairs or stops
at the existing stable-identity boundary.

If that code-owned resume query proves the persisted Stage 4 test-passed `job_id` or Stage 5/6
formal `job_id` is absent, `resume_migration_record` keeps the selected Registry record and enters
the existing `reset_deleted_job` confirmation boundary; the Agent does not search for or choose
that command; never call `registry_delete`, `registry_upsert`, or restart at Stage 1. For Stage 4,
the reset is allowed only
when the exact record is `blocked` with `stage_reason:"test_passed"` and `status:"ready"`. This rule
also applies in a fresh conversation and after an explicit user request to delete/rebuild: that
request is confirmation evidence for the code-owned reset flow, not authority to erase migration history.

There is no separate unfinished-record output. One exact matching unfinished record resumes
silently. Multiple or ambiguous records use the existing code-owned choice message above.

## Migration record query

For a new history request, use `prepare_smc_request` with `request_kind:"history"`.
Entry code delegates to `registry_list` with the detected `locked_language`, which is authoritative and
returns the complete code-owned terminal `message`. Render it verbatim with nothing before or
after it, then stop. The script formats `display_times` in the current Agent runtime timezone with
an explicit UTC offset; raw timestamps remain available in `sources`. Never rebuild the table,
convert times, or fill missing values from Agent memory. If empty, the code-owned message states
that Registry has no records; only a later user request with an exact region may use `list_jobs` as
a region-specific cloud fallback.

The code-owned history renderer owns the localized columns, rows, start/completion/update display
times, missing values, empty result and data-source label. This workflow intentionally contains no
second dynamic record template.
