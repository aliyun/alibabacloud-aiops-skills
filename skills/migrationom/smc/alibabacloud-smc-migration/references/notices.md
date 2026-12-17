# User Notices

> These notices are policy inputs for code-owned user messages. Do not broadcast or reconstruct
> them in Assistant prose. A renderer includes only the notices applicable to the exact source,
> target, operation, and confirmation boundary.

## Table of Contents

1. [Scope Limitations](#1-scope-limitations-must-communicate-after-stage-1-intent-confirmation)
2. [Costs and Production Migration Confirmation](#2-costs-and-production-migration-confirmation-stage-4-hard-gate-before-starting-start_job)
3. [Network Bandwidth and Off-peak Hours](#3-network-bandwidth-and-off-peak-hours-before-stage-4-start)
4. [Source Data Stability](#4-source-data-stability-before-stage-4-start)
5. [Windows Licensing and Commercial Software](#5-windows-licensing-and-commercial-software-stage-2-feasibility-analysis)
6. [Target Region is Immutable](#6-target-region-is-immutable-stage-1--stage-4-region_id-selection)
7. [Test Run Resources Also Incur Charges](#7-test-run-resources-also-incur-charges-must-notify-before-stage-3-start--after-completion)
8. [Client Permission Requirements](#8-client-permission-requirements-stage-1--import-source)
9. [Credential Security](#9-credential-security-stage-1-credential-check)
10. [Resource Cleanup Notice Before Deleting Jobs/Sources](#10-resource-cleanup-notice-before-deleting-jobssources-before-delete_job--delete_source--stop_job)

## 1. Scope Limitations (Must communicate after Stage 1 intent confirmation)

This skill **only supports agent-based server migration** scenarios:

- Supported: To Alibaba Cloud: physical machines / virtual machines / cloud servers from other platforms -> Alibaba Cloud ECS images
- Supported: Within Alibaba Cloud: same-account cross-region ECS server migration / cross-account ECS server migration / disk shrink migration

Always explain the copy model in plain language: SMC reads and copies the source system and data into an ECS image in the target region. It does not rewrite, replace, or overwrite the original server's operating system or business data, and does not shut down or delete the original server. The source remains independently available. Installing and running the SMC client is the controlled mechanism for reading and copying; it is not an OS conversion.

**Not supported** (direct users to the [SMC Console](https://smcnext.console.aliyun.com) when matched):

| Scenario | Description |
|---|---|
| **OS Migration** (OS conversion/upgrade) | e.g., Windows Server 2008 upgrade to 2012, CentOS to Alibaba Cloud Linux |
| **VMware agentless migration** | VMware ESXi VM migration without installing client |
| **Container / Kubernetes migration** | Use other solutions (ACK / Velero) |
| **Database migration** | Use [DTS Data Transmission Service](https://dts.console.aliyun.com) |

For an unsupported intent, the scope-routing result owns the concise explanation and destination.
For a supported, complete request, continue silently; do not add a readiness or “shall we continue”
question. When a material scope fact belongs in the migration plan, `prepare_migration_plan.message`
includes it without creating another confirmation round.

## 2. Costs and Production Migration Confirmation (Stage 4 hard gate before starting start_job)

Creating a migration job enables source diagnostic log uploads to SMC by default for
troubleshooting. The Stage 2 estimate discloses this before confirmation, including for
automatic migration. Direct `create_job` calls can disable uploads with
`replication_parameters.upload_logs_enable=false`. Starting an existing job preserves its setting.

Before a production migration, execute the registered cost operation and render only its returned
`message`. The code computes the estimate, balance threshold, recommended balance, pricing link,
exact operation parameters, fingerprint, and purpose-specific confirmation phrase. The later user
message is passed verbatim to the confirmation gate; Markdown must not define broader aliases such
as “yes”, “continue”, or “start”.

## 3. Network Bandwidth and Off-peak Hours (Before Stage 4 start)

`_build_formal_migration_confirmation` owns this conditional notice. It uses the resolved network
mode and performance evidence. Do not add hand-calculated duration or bandwidth claims.

## 4. Source Data Stability (Before Stage 4 start)

`_build_formal_migration_confirmation` owns this conditional impact statement. It must not claim
that a workload is quiesced unless a controlled check proves it.

## 5. Windows Licensing and Commercial Software (Stage 2 feasibility analysis)

When source analysis proves Windows, `prepare_migration_plan.message` includes the licensing and
hardware-bound software note. It is omitted for non-Windows sources and does not create a separate
confirmation round.

## 6. Target Region is Immutable (Stage 1 / Stage 4 region_id selection)

The creation/formal confirmation renderer includes the exact resolved `region_id` and immutability
impact. Do not emit a generic region lecture or infer a region.

## 7. Test Run Resources Also Incur Charges (Must notify before Stage 3 start + after completion)

Before the test run, `estimate_cost.message` owns the complete cost notice and exact creation
confirmation. Do not add a second lightweight gate or broader confirmation aliases.

After the test run, code returns the next Stage 4 or completed-test boundary. Cleanup consequences
are presented only when the user explicitly requests cleanup, through the code-owned confirmation
for the selected operation. Do not claim release or retention without tool evidence.

## 8. Client Permission Requirements (Stage 1 / Import Source)

The manual-import renderer includes the applicable root/Administrator instruction. Automated
import commands validate privilege and return a code-owned blocker when insufficient; do not ask a
separate permission-confirmation question.

## 9. Credential Reminder (Stage 1 credential check)

Use the single gentle credential interaction note defined in `SKILL.md`; do not add a separate confirmation or warning flow.

## 10. Resource Cleanup Notice Before Deleting Jobs/Sources (Before delete_job / delete_source / stop_job)

The common code-owned confirmation gate renders the exact command, target, parameter digest,
operation-specific consequences, and single-use confirmation phrase. A later user message is
passed verbatim. Markdown does not define generic “yes / delete / pause” aliases and does not claim
that any resource was released; the post-execution result reports only returned evidence.

> **Trigger location**: Each title identifies the owning stage or operation. The corresponding
> script renderer decides whether the notice applies; the Agent does not auto-broadcast this file.
