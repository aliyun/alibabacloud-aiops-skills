### Stage 2 — Source Feasibility and Cost Gate

**Goal**: Use the original Registry and atomic operations to produce one evidence-backed plan, then stop at the creation-cost confirmation.

On the normal local path, do not read command-reference or a command card. Use the exact
`prepare_migration_plan` tool and arguments returned by `initialize_migration_context`; generated launcher details remain only for a named atomic recovery.

## Default bounded operation

After Stage 1 inspection runs `registry_list` first and initialization atomically saves the Registry record plus local connection, invoke the returned call directly. Its equivalent POSIX shape is:

```bash
<posix_smc_launcher> prepare_migration_plan '{"registry_record_id":"<record_id>","net_mode":0,"test_run":"<only_test_or_auto_running>","instance_type":"<selected_or_empty>","bandwidth_mbps":<explicit_user_limit_or_omit>,"locked_language":"<zh-CN_or_en-US>"}'
```

Do not reconstruct the normal-path object from this example; pass the preceding `next_step.arguments` unchanged. Add only a later explicit user choice permitted by that command.

Omit `system_disk_gb` / `data_disks_gb` without an explicit target disk plan. Code derives the no-shrink plan from the exact bound source. Explicit `data_disks_gb:[]` means no target data disks and is never omission.

Migration sources are account-level global objects. If the user selects an existing source before
the aggregate call, browse compact pages and inspect only the selected exact source:

```bash
<posix_smc_launcher> list_sources '{"page_number":1,"page_size":10,"detail_level":"compact","locked_language":"zh-CN"}'
<posix_smc_launcher> get_source_detail '{"source_id":"s-xxx"}'
```

Follow `pagination.has_more` through the final page. Bind the selected SourceId to the same Registry
record first. `source_region` is optional source-infrastructure context, never a source property.

This command is a bounded facade, not a new workflow. It uses the same Registry record and calls
the existing Stage 1 checkpoint, source-import branch, exact SourceId resolver, `analyze_source`,
and `estimate_cost`. It never confirms cost, creates a job, starts migration, or writes parallel
`guided_operation` / fast-path state. Registry `resume_stage` remains the only resume authority;
Stage 3–7 always use the original workflow.

## Required behavior

- Resolve source identity only through the saved connection: local uses `get_local_source_id`, SSH
  uses bound `wait_source`, and manual requires the exact success-line `SourceId`. Never select the
  latest account source or filter sources by region.
- `analyze_source` persists canonical `source_analysis` in Registry; require `Registry.status:"synced"`; its `actual_data_used_gb` is keyed by string data-disk index. Local/SSH use exact usage. After an exact
  manual SourceId is bound, code gets CPU and memory from the selected source's `SystemInfo` and persists
  `analysis_basis:"source_capacity_upper_bound"` for conservative cost, never shrink evidence; `get_source_detail` exposes only normalized `CpuCores`
  and `MemoryTotalGB`, never raw host/network/path/utilization fields; invalid values stay uncaptured. Do not ask the user to run `df`, PowerShell, or any raw disk command.
- `prepare_migration_plan` runs the shared per-Index shrink evaluator; eligible shrink is normalized, fingerprint-bound and forced to `only_test`; blocked shrink returns exact `required_input` without
  a cost gate. Read `shrink-scenario.md` only to interpret the result; never repeat its calculations.
- Public transfer (`net_mode:0`) is the safe default. Private transfer requires both exact `vpc_id` and `vswitch_id`; both become part of the cost-confirmation fingerprint.
- An explicit Mbps limit is `bandwidth_mbps`; the aggregate binds it to the estimate and returns it as `resolved_creation_parameters.replication_parameters.bandwidth_limit`. Pass the resolved object unchanged; never search source files for this mapping.
- Omitted `test_run` is `only_test`. The Stage 3 decision table supplies the semantic selection, while code binds `auto_running` to the existing cost fingerprint and its dedicated exact formal-migration authorization.
- Require top-level `ok:true`, then obey `assistant_turn_terminal:true`, zero launcher budget, and
  `message_contract.render:"verbatim_terminal"`. Output the code-owned combined feasibility/cost
  `message` verbatim; never prepend or append it.

## Result routing

| Result | Next route |
|---|---|
| `confirmation_purpose:"source_import"` | Wait for a new accepted install confirmation, then execute `next_step.continuations.confirmed.next_step` once |
| `status:"manual_action_required"` | Render its exact script message; after the user reports success, pass only the exact `manual_source_id` |
| `confirmation_purpose:"create_job"` | Preserve `resolved_creation_parameters`, render the combined feasibility + cost message, and wait for the exact mode-specific phrase returned by code (`only_test`: cost confirmation; `auto_running`: cost plus automatic formal-migration authorization) |
| `status:"missing_information"` | Ask only for the one field named by the result |
| `status:"blocked"` | Follow its recovery operation; do not bypass the original atomic policy |
| `status:"resume_existing_workflow"` | Resume from Registry; never rerun Stage 1–2 over Stage 3–7 |

The source-import confirmation envelope keeps `next_operation` as the non-executable compatibility
state `wait_for_new_user_confirmation`; its top-level `next_step.kind` is `user_input`, so the current
assistant turn must still stop. It also returns one deferred command at
`next_step.continuations.confirmed.next_step`. After a later accepted user reply, copy that command's
fixed `arguments`, add only the exact latest user message as `confirmation_text` according to its
`required_input`, and execute it once. Do not read another command card or workflow, and never switch
to an atomic operation unless the aggregate explicitly names that fallback recovery.

A pending creation gate is replayed from Registry byte-for-byte even if the caller supplies a cost
confirmation. This prevents one aggregate call from consuming consent or entering Stage 3.

## Atomic fallback and equivalence

If bounded orchestration stops at a recovery boundary, continue only with its named original
operation. The valid atomic sequence remains: Stage 1 `registry_checkpoint` → import/identity →
`analyze_source` → shrink policy when applicable → `estimate_cost`. Every successful atomic result
must update the same source identity, `source_analysis`, cost fingerprint, and stage checkpoint as
the bounded call. Do not invent another sequence, confirmation, or resume field.

After a later exact cost confirmation, enter Stage 3 and pass that message verbatim to its single
`create_job` call. Pass `resolved_creation_parameters` unchanged and add the exact new `confirmation_text`.
For `auto_running` include `user_interval_seconds` only on explicit request. Omit `monitoring_mode`
for automatic scheduler selection. Never reconstruct disk, region, network, or test-run values from the rendered
message. Do **not** call `registry_cost_confirm` or `registry_checkpoint` separately;
`create_job` atomically confirms, completes Stage 2, creates the task, and consumes the gate.

## Single endpoint

Stage 2 ends only at the persisted creation-cost gate. Any parameter change requires
`registry_reestimate`, a fresh estimate, and a new confirmation.

Use the progress line for `locked_language`. The [Chinese progress lines](../../assets/stage-progress.zh-CN.txt) are indexed by stage. English example:
```text
Current progress: [v Intent confirmed] [v Feasibility analysis] [> Migration test run] [ Formal migration] [ Progress monitoring] [ Completion report]
```
