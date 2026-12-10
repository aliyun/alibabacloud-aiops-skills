## Workflow: Post-Migration Read-Only Verification

Trigger phrases: verify migration result / post-migration check / target system check / image boot
verification / data disk missing after migration.

**Scope**: Verify the migrated target without modifying or deleting source, job, snapshot,
credential, or target resources. Cleanup is a separate workflow and confirmation boundary.

## Entry gate

Load the exact Registry record. Verification requires terminal job evidence and
`resume_stage:null`. When report delivery is still pending, return
`next_route:"stage_7_report"` and stop; do not copy the Stage 7 protocol here.

The user must identify a target ECS instance created from the migrated image and provide or select
its saved connection record. Image existence alone does not prove that the target boots.

## Read-only operation

```bash
<posix_smc_launcher> prepare_post_migration_verification '{"migration_registry_record_id":"<source_record_id>","connection_id":"<target_record_id>","locked_language":"<zh-CN_or_en-US>"}'
```

The aggregate command verifies the exact completed Registry record, reads the exact cloud JobId
without synchronizing or reopening Registry state, then invokes the existing controlled
`verify_target` checks through the saved target connection. Do not run direct disk, mount,
hostname, service, network, registry, or system-configuration commands.

## Code-owned verification output

The command owns the complete localized `message`: JobId/ImageId, target connection, disk, mount or
drive-letter, network, hostname and service evidence, missing checks, overall result and exactly one
next route. Render `message` verbatim and stop; do not rebuild the table or convert missing evidence
to success in model prose.

Do not turn missing evidence into success. Post-migration boot/OS issues route to Stage 6 with
`diagnosis_kind:"post_migration"`; Stage 6 preserves Server/job_type=0 scope and returns through the
typed post-migration verification boundary. It does not load OS/job_type=1 knowledge.

## Endpoint

Return exactly one `next_route`: `none`, `stage_6_diagnosis`, or `stage_7_report`. Verification
never returns `post_migration_cleanup`; merely mentioning cleanup does not authorize it. Do not load
or execute the cleanup workflow until the user explicitly asks to clean specific resources.
