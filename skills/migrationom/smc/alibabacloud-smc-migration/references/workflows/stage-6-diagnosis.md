### Stage 6 — On-Demand Diagnosis
**Goal**: Diagnose one error, performance, or post-migration issue with minimum evidence, then return
to the persisted mainline stage. Stage 6 is loaded only from Stage 3/4/5 error evidence, the
troubleshooting router, or post-migration verification. The localized `Start diagnosis` reply enters this
stage but is not a mutation confirmation.

## 6.1 Evidence ladder
Read the exact `prepare_diagnosis` command card and choose one evidence identity branch.

With an exact Registry record, call it once:

```bash
<posix_smc_launcher> prepare_diagnosis '{"registry_record_id":"<record_id>","locked_language":"<zh-CN_or_en-US>","diagnosis_kind":"error"}'
```

For a bound record: Query the exact job once; conditionally load the test report; Resolve real cloud/report error codes;
checks source client liveness or invoke the canonical client-log diagnosis;
then resolve again. A cloud snapshot without an error is not client-liveness evidence. Code reuses
the same job snapshot and returns complete retry arguments when evidence collection fails.

Without usable IDs, pass literal user evidence and `resource_identity_status:"unknown"`; the code
prompt is terminal and asked exactly once. A later no-ID reply executes only
`next_step.continuations.unavailable.next_step`; an already explicit no-ID statement may start with
`unavailable`. SourceId-only records continue without another question. Unbound results set
`cloud_evidence_verified:false` and `root_cause_confirmed:false`. Never associate it with a recent
job, claim recovery/success, or require IDs for later exact error or client `Logs` evidence.

Do not repeat or reorder that ladder. Render `message` verbatim and obey `next_step`; no mutating launcher operation is allowed in the same turn.
The command never returns a knowledge-file route.
Client access stays code-selected as `local_direct`, `ssh_remote`, or `manual_user_execution`;
`manual_client_log_delivery` provides the complete `Logs` directory fallback. General exec must never read client
logs. Never inspect Bundle JSON, translate guidance, or combine unknown exact codes with model memory.

`S2_R255` / `S10_R255` identifies a sync-related failure but does not prove a client root cause;
those codes require current-run client evidence. Historical or timestamp-less auxiliary evidence
remains `uncorrelated_evidence`, while exact-job `root_cause_evidence` takes precedence over older
errors. `S2_R126` plus current-run rsync permission evidence means rsync exists but is not
executable; the existing `controlled_repair` wins over generic official guidance or an older
8080/8703 failure. A timestamp-free `sync.log.error.log` may count as current-run evidence only when
the local file mtime falls inside the exact JobId run window, including the bounded correlation
grace period.

## 6.2 Knowledge resolution

The verified Server/job_type=0 Bundle resolver uses real official, API, or log codes such as `S3_F40`,
`SourceServer.Offline`, and `Client.Block.SyncStuck`. A leaf code wins before its parent stage code.
Only when no exact code exists may the reviewed symptom index be considered. An unknown exact code
returns `evidence_insufficient` and never falls back to words such as network, boot, or not found.
Every matched item remains Server/job_type=0 and includes its `knowledge_id`, source URL, update
time, and source snapshot hash in the structured result.

Post-migration diagnosis remains `migration_category:server` with
`lifecycle_stage:post_migration`; it returns to the code-owned post-migration verification workflow
instead of being reclassified as OS/job_type=1.

For `diagnosis_kind:performance`, `prepare_diagnosis` owns the performance evidence selection and
fixed output. `slow-migration-diagnosis.md` documents its evidence limits; do not fill that output
from the document or load it for error/post-migration diagnosis.

## 6.3 Code-owned diagnosis output

`prepare_diagnosis` renders the localized error or performance diagnosis from literal
`locked_language`. It returns separate cloud-state, client-root-cause, product-guidance, and
executable-capability evidence slots, plus the persisted `return_stage` and one typed next boundary.
The product guidance is a reviewed, hash-bound summary rather than copied executable documentation.
Do not fill a template from memory, translate fields, or compose a different recommendation.

The unbound fixed template replaces cloud-state fields with resource-identity, evidence-provenance,
and cloud-verification fields. It explicitly states that no cloud task was queried and that the
guidance does not prove recovery, success, or permission to ignore the error.

## 6.4 Controlled repair

Use only launcher operations. Supported mappings include:

| Category | Controlled operation |
|---|---|
| client stopped | `start_client`; use `restart_client` only for an explicit user-requested restart |
| rsync dependency | `repair_source` + `fix_type:"install_rsync"` |
| rsync exists but is not executable | `repair_source` + `fix_type:"restore_rsync_execute"` |
| ssh exists but is not executable | `repair_source` + `fix_type:"restore_ssh_execute"` |
| SELinux interference | `repair_source` + `fix_type:"disable_selinux"`. Record runtime and boot policy first. Restore and verify the original policy after migration. |
| snapshot residue/pressure | `repair_source` + `fix_type:"clear_snapshots"`. Windows only checks VSS presence and leaves existing snapshots intact. |
| DNS resolution | `repair_source` + `fix_type:"fix_dns"`. Linux adds the public resolver 223.5.5.5 system-wide. Keep the prior settings and undo only the migration change. Windows checks SMC name resolution first. Only a uniquely identified, unmanaged static IPv4 configuration can receive a fallback after its existing servers. If the repair returns `DNS_ROLLBACK_UNVERIFIED`, have the user check that adapter's DNS settings before retrying. |
| GRUB modules | `repair_source` + `fix_type:"install_grub_modules"` |
Explain the exact change and obtain confirmation before a mutating repair. Migration does not automatically restore Linux SELinux or DNS settings. Job/source deletion, task stop, client reinstall, and post-migration cleanup remain separate destructive boundaries. A confirmed local client reinstall must reuse the Registry `connection_id`; the launcher binds it to the existing SourceId and permits only Stage 5 recovery (including Stage 6 with `return_stage:5`).

For a confirmed `*_command_not_executable`, present only its returned `controlled_repair` and confirmation boundary. Never install a package, change SELinux, or print the underlying host command. `repair_source` owns the fixed precheck, one bounded mutation, idempotent handling, and postcondition check. Treat only `status:"success"` with `postcondition_verified:true` as repaired; `skipped`, `failed`, and `error` remain in Stage 6 and must follow the returned `next_step`. A later `retry_job` or `retry_test_run` remains a separate exact confirmation boundary.

For an `only_test` job still in cloud `TestNotPass` after the diagnosed issue is fixed, call
`retry_test_run` for the exact Registry Stage 3 record, or Stage 6 record with `return_stage:3`. Its first call is a terminal code-owned confirmation: render only `message` and stop. Pass only a later exact localized `Retry test run` reply as `confirmation_text`. Success calls `StartReplicationJob` with `testRun:true` on the same JobId, returns to Stage 3, and provides the sole test-run monitor handoff. Never estimate cost, call `start_job` / `retry_job`, manually checkpoint Stage 3, or delete/recreate the task for this recovery. For a formal job still in cloud `InError` after the source fix, call `retry_job` only for the exact Registry Stage 6 record with `return_stage:5`. Source readiness must not overwrite that job error metadata. Its first call is a terminal code-owned confirmation: render only `message` and stop. Pass only a later exact localized `Retry migration job` reply as `confirmation_text`. Success re-enters Stage 5 and returns the sole formal monitor handoff; never use `start_job` for this retry. If the user instead confirms deletion/rebuild and the activation-token runtime cannot delete, external operations may delete only that exact JobId; then `reset_deleted_job` must verify its cloud absence and accept the error-bound Stage 5/6 record before returning it to Stage 2 and a fresh cost gate.

## 6.5 Registry return

Authoritative job errors enter Stage 6 with `workflow_event:"job_error"` and persist the interrupted Stage 3/4/5 in `return_stage`. Non-job evidence uses `registry_checkpoint` with `stage:6`, `action:"enter"`, and the conversation's literal `locked_language`.

After a verified non-job fix, clear the saved error and call `registry_checkpoint` with `stage:6`, `action:"complete"`, and the same `locked_language`. It must return to the persisted `return_stage` and clear it. Never guess the return stage from conversation history.

Post-migration diagnosis returns to read-only verification instead of reopening the completed seven-stage checkpoint.
