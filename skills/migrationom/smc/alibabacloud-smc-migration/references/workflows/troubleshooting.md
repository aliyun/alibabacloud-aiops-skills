## Workflow: Troubleshooting Router

Trigger phrases: migration error / troubleshoot / migration failed / diagnose issue / error code /
stuck / slow migration.

**Purpose**: Route an abnormal migration into the single Stage 6 authority. This file does not
query cloud state, read logs, load an error knowledge base, classify root causes, or execute fixes.
New requests are delegated directly by `prepare_smc_request`; do not read this router or a command
card before that entry call. This document remains the typed Stage 6 boundary reference.

## Routing decision

| User evidence | Route input | Mainline return |
|---|---|---|
| Task/test failure, explicit error code, source offline | `diagnosis_kind:error` | Persisted `return_stage` |
| Progress stuck or migration slower than expected | `diagnosis_kind:performance` | Persisted `return_stage` |
| Post-migration boot, disk, network, activation issue | `diagnosis_kind:post_migration` | Post-migration verification |
| No exact task/source identity and not yet asked | `resource_identity_status:unknown` | Ask once, then stop for the reply |
| Import failed before an ID existed, or user confirms no usable ID | `resource_identity_status:unavailable` | Continue an unbound evidence-only diagnosis |
| Exact SourceId exists but no JobId exists | Source-bound error evidence | Continue without asking identity again |

Pass only stable IDs and facts already supplied by the user or Registry. Do not infer a target
region, current workflow stage, or error category here. A missing identity never authorizes choosing
another Registry record by recency, timestamp, hostname, or symptom. Preserve only a literal exact
error code shown by the user or extracted by code; do not carry raw error text through a continuation.

## Stage 6 handoff

Read `stage-6-diagnosis.md` and let it own:

1. live API/report evidence collection;
2. real-code resolution against the verified Server/job_type=0 Bundle;
3. the client-log evidence gate;
4. diagnosis output and confirmation boundary;
5. controlled repair and Registry return.

For an unbound diagnosis, Stage 6 owns the one-time identity prompt and the later unavailable
continuation. It resolves user-provided exact error evidence without a cloud query, labels the result
`cloud_evidence_verified:false`, and never claims that a migration job recovered, succeeded, or can
be ignored. Missing or unknown evidence may request an exact error code, complete error text, or the
client `Logs` directory; none of those follow-ups requires a SourceId or JobId.

Do not pre-load packaged Bundle JSON, `client-log-diagnosis.md`, or repair instructions. Do not copy
any later Stage 3/4/5/7 transition into this router.

## Endpoint

The router ends immediately after returning `next_route:"stage_6_diagnosis"` and
`diagnosis_kind`. Stage 6 alone decides whether to request evidence, wait for user confirmation,
repair, or return to the persisted mainline stage.
