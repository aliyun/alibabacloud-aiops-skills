### Stage 1 — Intent Recognition and Environment Setup

**Goal**: Interpret only migration semantics that require model judgment; let registered code collect
and initialize the deterministic Stage 1 context without changing the seven-stage workflow.

The new-request path is fully declared in the `SMC Request Entry Contract` in `SKILL.md`.
`prepare_smc_request` delegates a migration request to `inspect_migration_context`. Do not load this
workflow, a generated command card, command-reference, launcher source, or Python source first.

## Model-owned input mapping

- Copy the first user request into `request_text` on initial entry. Use returned arguments for continuations.
- Map an explicit current-machine request to `source_access:"local"`; explicit remote SSH to `ssh`;
  explicit manual source-side execution or an unreachable SSH source to `manual`; otherwise use
  `unknown`. Even before the access method is known, map an explicit remote source platform to
  `source_os_type:"linux"` or `"windows"`; this selects the import route or script and is not authoritative
  source metadata.
- Map an unambiguous destination to its exact region ID, such as Shanghai to `cn-shanghai`. Omit an
  uncertain value; code returns all missing inputs together.
- Do not ask again for a fact already present in the request, and do not generate a Registry ID.

If the scenario is database-only, container-only, OS conversion, or agentless VMware migration,
explain that this guided agent-based flow does not apply and route to the appropriate service.
Supported scope includes **Migrate Alibaba Cloud ECS servers across regions or accounts**:
Alibaba Cloud same-account / cross-region migration and Alibaba Cloud cross-account migration.
Server migration copies the source into an image; it does not rewrite, replace, overwrite, shut
down, or delete the original server.

## Result routing

1. A terminal `user_input` or `render` result owns the complete current-turn boundary. Render its
   message under the returned contract and stop.
2. When `next_step.kind:"command"`, copy `next_step.arguments` unchanged to its exact registered
   `launcher` and `tool`. Do not reconstruct the arguments from prose.
3. Call `initialize_migration_context` only when inspection names it. It atomically creates or
   reuses the local, SSH, or manual connection and Stage 1 Registry record. A manual record stores
   no source facts before registration and returns the generated script plus a SourceId-bound
   continuation. Use the named platform field (`source_os_type` for inspection, `os_type` for
   initialization). Registry concurrency is code-owned: never invent or calculate
   `expected_registry_revision`, hash Registry files, or issue a separate Registry query. A
   new-request or multiple-record `start_new` continuation may contain a code-owned revision; copy it unchanged
   and never reconstruct it. Do not surround it with `detect_credentials`, `detect_platform`, `connection_save`, or `registry_upsert`.
4. After initialization, call `prepare_migration_plan` directly for local/SSH with returned
   arguments. Manual initialization stops at the script boundary; after the exact SourceId arrives, execute
   only `next_step.continuations.provided.next_step`, adding `manual_source_id`. That command
   completes the original Stage 1 checkpoint and continues through the existing Stage 2 bounded
   operation.
5. `resume_existing` obeys the returned Registry route. Stage 1/2 records may return directly to
   `prepare_migration_plan`; Stage 3–7 always resume through the original workflow via the registered `resume_migration_record` command with
   only `registry_record_id` and `locked_language`. Execute that command once with the returned
   arguments unchanged. It reloads the exact job and target region and delegates the original
   workflow progress decision. Do not read workflow/card files or call `list_jobs`, `registry_list`,
   `estimate_cost`, `registry_sync`, or a shell search around it.
6. A Registry record-number reply or localized `start_new`/resume-versus-new reply executes only the
   matching `next_step.continuations` entry. That continuation preserves the first request's language,
   source-access mapping, target region, manual script platform, exact record ID, and code-owned
   decision. A multiple-record `start_new` continuation additionally carries the exact code-owned
   Registry revision shown by that choice boundary. Do not call inspection with the short reply as `request_text`,
   reconstruct an ID or revision, or issue an extra `registry_list`. A single-record
   `start_new` remains bound to that mismatched record; a multiple-record `start_new` remains bound
   to the full revision snapshot. All concurrent Registry changes return to inspection.

Completed Registry records are history, not evidence that the currently requested local or SSH
source was already migrated. They never create a choice gate for a new migration. Registry
selection and recovery use unfinished candidates only.

The inspection command calls `registry_list` as the first Registry operation. Registry integrity
failure stops the flow. Optional entry disk information is only a snapshot; Stage 2
`analyze_source` remains authoritative for usage, shrink and cost evidence.

## Non-local compatibility boundary

The aggregate initializer covers `local` and `manual`; SSH continues through the controlled
connection/import compatibility path in `import-source.md`. The original `connection_save` and
atomic import operations remain valid only when explicitly named as recovery operations.

An explicitly named POSIX recovery uses the already selected `<posix_smc_launcher>` or
`<posix_registry_launcher>` prefix; it never discovers another wrapper.

Remote SSH is allowed only for a Linux source when the Agent runs on Linux/macOS. If either the
Agent or remote source is Windows, wait for the explicit manual-import choice. This choice selects
the method only. Resume a manual record only after an explicit record choice. Never inspect SSH keys or run raw probe,
package-manager, disk, metadata, or download commands.

## User visibility contract

Non-terminal launcher results produce no Assistant narration and continue in the same turn. Do not
emit an environment recap, progress sentence, readiness question, or generic acknowledgement.
The first visible response must be a code-owned missing-input, credential, Registry selection,
source-import confirmation, recovery, or cost boundary.

## Atomic recovery equivalence

If a named recovery path cannot use the aggregate initializer, it must still use the same Registry
record and original stage checkpoint. The valid recovery operations are the existing controlled
`connection_save`, `registry_upsert`, and `registry_checkpoint`; they must not create a second
discovery/init state or bypass Stage 1.

After recovery has one record with a saved connection, return to `prepare_migration_plan`. A
successful Stage 1 checkpoint is not user-visible and continues into Stage 2.
