# Migration Registry Development Schema

This non-runtime reference documents the persisted format in
`~/.smc/migration_registry.json`. Runtime routing must use
`references/workflows/migration-registry.md` and must not load this full schema by default.

## Record schema

Each record appears in `sources`:

| Field | Type | Default | Meaning |
|---|---|---|---|
| `id` | string | — | Primary key `hostname_IP_MAC` |
| `source_id` | string | `""` | Global SMC source identity |
| `source_name` | string | `""` | Source display name |
| `os_type` / `os_name` | string | `""` | OS family and version |
| `platform` | string | `""` | physical/vmware/other_cloud/alibaba_cloud |
| `connection` | object | local | Local/SSH/manual access metadata |
| `entry_context` | object | `{}` | Stable Stage 1 local/SSH fingerprint or code-generated manual context |
| `source_identity` | object | `{}` | Origin, connection method, bound time |
| `source_analysis` | object | `{}` | Last successful controlled analysis |
| `cost_gate` | object | `{}` | Exact estimate/confirmation/consumption state |
| `mutation_receipts` | object | `{}` | Bounded cloud-mutation idempotency receipts |
| `job_id` | string | `""` | Replication job identity |
| `region_id` | string | `""` | Target region owned by the exact job |
| `test_run_mode` | string | `""` | only_test/auto_running |
| `stage` | int | `1` | Compatibility stage number |
| `stage_key` | string | intent | Stable stage name |
| `stage_state` | string | in_progress | in_progress/blocked/completed |
| `completed_stages` | int[] | `[]` | Persisted completions |
| `skipped_stages` | int[] | `[]` | Deliberately skipped stages |
| `resume_stage` | int/null | `1` | Exact runtime resume point |
| `return_stage` | int | `0` | Stage interrupted by diagnosis |
| `test_run_performance` | object | `{}` | Latest baseline and cost inputs |
| `stage_updated_at` | string | `""` | Latest checkpoint timestamp |
| `stage_reason` | string | `""` | Controlled reason code |
| `stage_history` | object[] | `[]` | Last 100 transitions |
| `status` | string | pending | Local migration status |
| `error_code` | string | `""` | Latest error category |
| `image_id` / `image_name` | string | `""` | Target image |
| `start_time` / `end_time` | string | `""` | Cloud task timestamps |
| `created_at` / `updated_at` | string | — | Record timestamps |
| `notes` | string | `""` | Non-sensitive operator notes |

All persisted timestamp fields remain canonical source values (normally UTC) and are used for
sorting, state, and duration logic. Read commands attach a non-persisted `display_times` object for
user-visible output. Its values are formatted by code in the current Agent runtime timezone and
include an explicit UTC offset; model-side timezone conversion is not part of the contract.

`source_analysis.actual_data_used_gb` uses canonical object shape `{"1":35,"2":60}`.
`test_run_performance` stores the cross-session Stage 4 cost baseline, including
`estimated_duration_minutes` only when `duration_estimate_source != "test_run_report"` validation
permits the corresponding source; report-derived persistence records
`duration_source = "test_run_report"` and the estimated total duration from the test-run report.

## Connection schema

```json
{"method":"local"}
```

```json
{"method":"ssh","host":"10.0.0.8","port":22,"user":"root","auth":{"type":"key","key_file":"/private/key"}}
```

```json
{"method":"manual","script_os_type":"linux","reason":"ssh_unreachable"}
```

`script_os_type` selects only the manual source-side script. It is not authoritative source OS
metadata; before exact SourceId binding, a manual record has no source identity or machine facts.

Passwords are never stored inline in this file; the credential store holds the secret and the
record contains only its reference. `connection_save` owns validation and atomic replacement.

## Checkpoint implementation

`registry_checkpoint` is the public transition API. `registry_sync` accepts only controlled
`workflow_event` values from cloud-operation code. Both converge on the same fields:

- Stage 1 `intent`;
- Stage 2 `feasibility`;
- Stage 3 `test_run`;
- Stage 4 `migration`;
- Stage 5 `monitoring`;
- Stage 6 `diagnosis`;
- Stage 7 `report`.

Public `registry_upsert` and generic `registry_sync` reject direct checkpoint fields with
`WORKFLOW_CHECKPOINT_REQUIRED`. Stage 3→5 is valid only for `auto_running`; Stage 6 returns through
`return_stage`; Stage 7 becomes terminal only after `registry_confirm_report_receipt` validates a
later explicit user receipt and internally records `report_delivered`.

## Source identity implementation

- local lookup persists origin `local_client`;
- SSH remote wait persists origin `remote_client`; manual remote wait persists origin `manual_user_report`;
- mismatches return `SOURCE_IDENTITY_CONFLICT` without partial writes;
- verified repair uses `allow_source_rebind:true`, reason `registry_repair`, and origin
  `registry_repair`.

## Cost gate implementation

The gate stores purpose, subject, canonical parameters, exact message, SHA-256 fingerprint,
status, and timestamps. Valid states are estimated, confirmed, consumed, and invalidated.
Stage 2 completion requires confirmed `create_job` evidence. Mutations validate stage, subject,
region, disks, networking, mode, and fingerprint before the cloud request, then consume only after
success. `registry_require_cost_confirmation` rejects missing or ambiguous bindings; an explicit
record ID never falls back to a different record. Both atomic and aggregate mutation entry points
use `cost_confirmation.validate_cost_confirmation` for exact purpose-specific replies. Whitespace
and English case are normalized; negations, quotes and appended instructions are rejected.
The resolved Registry ID also binds the pre-request mutation receipt.

## Monitor execution ownership

`monitor_guard.monitor_tick_guard` owns a per-execution-key OS file lock for the whole tick.
`file_lock` provides the shared POSIX/Windows primitives; the Registry transaction lock remains
separate and short-lived. Completed results can be replayed for 60 seconds. That window never
expires an active execution; process exit releases its lock and permits immediate retry.
Only a live claim can publish its result, and guard acquisition failures never run an unprotected
tick. Legacy pending files retain their old bounded window during upgrade. No workflow stage is
stored in the guard; the seven-stage Registry remains authoritative.

## Mutation receipt implementation

Before `create_job`, `start_job`, retry, or supported modify operations call a cloud mutation,
the existing Registry record stores one stable ClientToken and canonical request fingerprint.
The receipt advances only through `prepared`, `submitted`, `observed`, and `reconciled`; normal
workflow lifecycle sync remains responsible for stages and status. Replaying the same atomic
operation reuses the token, changed parameters fail closed, and at most 20 receipts are retained.
These receipts are internal idempotency evidence, not a second migration state machine.

## Compatibility

Version-1 records remain readable. Missing checkpoint fields derive only from the persisted legacy
stage; prior completions are never invented. Stage history is bounded to 100 entries. Schema
validation and atomic write behavior live in `scripts/registry_ops.py`; tests in
`tests/test_registry_ops.py` are the executable contract.
