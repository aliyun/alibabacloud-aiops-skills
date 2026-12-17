## Workflow: Explicit Post-Migration Cleanup

Trigger phrases: clean migration resources / delete migration job / delete migration source /
clear SMC snapshots.

**Scope**: Execute only user-selected cleanup targets after read-only verification. Every target
is independently identified and confirmed; no “clean everything” default exists.

## Entry and evidence

1. Require the exact Registry record and successful post-migration verification evidence.
2. Resolve exact source/job IDs and target region from Registry; never guess.
3. Show generated-image/snapshot retention and billing impact from `references/notices.md`.
4. Ask which cleanup targets the user wants. An earlier migration/report confirmation is invalid.

Each selected cleanup command owns its confirmation prompt and argument binding in code. Do not
compose a cleanup confirmation template in Assistant prose. Invoke only the first selected command
without `confirmation_text`, render its terminal `message` verbatim, and stop. After a later exact
user reply, replay that command with unchanged arguments through its consumed one-shot args file.
Continue to the next independently selected target only after the prior launcher result succeeds.

On Windows, the snapshot check preserves every existing VSS recovery point because its SMC ownership cannot be established.

## Controlled operations

For each user-selected target, make the first confirmation-producing call with only the exact
operation arguments and `locked_language`:

```bash
<posix_smc_launcher> repair_source '{"fix_type":"clear_snapshots","connection_id":"<source_record_id>","locked_language":"zh-CN"}'
<posix_smc_launcher> delete_job '{"job_id":"j-xxx","region_id":"cn-xxx","locked_language":"zh-CN"}'
<posix_smc_launcher> delete_source '{"source_id":"s-xxx","locked_language":"zh-CN"}'
```

Do not manage activation-token lifecycle through the Skill. Do not delete generated ECS images,
snapshots, instances, disks, VPCs, or other resources through an inferred cleanup request.

## Code-owned atomic cleanup results

After a confirmed operation executes, the launcher returns the complete localized `message` with
the exact operation, target, status, request/error evidence, and next boundary. When
`assistant_turn_terminal:true`, render it verbatim and stop. The model must not aggregate selected
or unselected resources into another result table and must not infer that later targets ran.

Each operation is independent. A later user message may start the confirmation gate for another
explicitly selected target. No cleanup progress or state is persisted outside the original command
receipt and the completed seven-stage Registry checkpoint remains unchanged.

Stop on the first failed operation and report it without claiming later targets were processed.
Cleanup never changes the completed seven-stage migration checkpoint.
