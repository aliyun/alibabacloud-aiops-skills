---
name: alibabacloud-ecs-guestos-ops
description: Manage Alibaba Cloud ECS guest operating systems. Use when users ask to install Docker CE or the free BaoTa Linux Panel, expand cloud disks or filesystems, mount data disks or NFS/SMB shares, configure Linux swap, patch an OS or a specific CVE, upgrade Cloud Assistant Agent, or check cloud-init and other in-guest cloud components.
---

# ECS guest OS operations

For application installs or removals, check [application scope](#application-scope) first. Read only the guides needed for the user's goal. Follow the [operating procedure](#operating-procedure) and verify the result where the workload or client uses the resource. Apply the [final reply rules](#final-reply) to every scenario. Use the language of the user's request throughout. For a Chinese request, ask questions and report progress and results in Chinese.

- To install or configure Docker Community Edition on Linux, read [Deploy Docker CE](references/deploy-docker.md).
- To install the free BaoTa Linux Panel or configure its management endpoint, read [Deploy BaoTa Linux Panel](references/deploy-baota.md).
- When installing either application as an ECS public extension, read [Install a public extension with OOS](references/install-oos-extension.md).
- When a client needs access through a Linux host firewall or an ECS security group, read [Allow access to an application port](references/allow-application-port.md).
- To increase space available at a Linux path or Windows drive letter, read [Grow an existing filesystem](references/grow-filesystem.md). Check the underlying capacity, [resize the cloud disk](references/resize-cloud-disk.md) if needed, then [extend the guest volume and filesystem](references/grow-filesystem.md).
- For a cloud-disk-only resize, read [Resize an ECS cloud disk](references/resize-cloud-disk.md) and verify capacity on the cloud disk.
- To attach a data disk and access it through a directory or drive letter, read [Mount an ECS data disk](references/mount-data-disk.md).
- To map an ECS disk ID to a guest device or trace a workload path back to its disk ID, read [Identify a disk by serial number](references/identify-disk-by-serial.md).
- For a NAS mount target, NFS export or SMB share, read [Mount network storage](references/mount-network-storage.md).
- If a Linux data disk or network share must mount at boot, also read [Persist a Linux mount](references/persist-mount.md).
- To scan for missing security patches, fix a specific CVE or install Windows security updates, read [Install OS security updates](references/security-updates.md).
- To inventory in-guest Alibaba Cloud components, check their versions and status, or install, upgrade or repair a named component, read [Manage cloud components](references/cloud-components.md).
- To inspect or configure Linux swap, read [Configure Linux swap](references/swap.md).

## Application scope

Only Docker CE and the free BaoTa Linux Panel have installation procedures validated by this skill. Standalone application removal is unsupported. These limits do not affect the cloud component guide, required dependencies of supported operations or rollback of a failed change.

Clarify an ambiguous name only if it could change whether the request is supported. For an unsupported installation, name the product, explain that this skill has no validated installation procedure for it and list the two supported applications. For standalone removal, explain that this skill does not support it. Stop there for that request, even if the user only wants a plan. Do not ask for a target, inspect resources, research installers, suggest a plan, link to instructions, give commands, seek approval or make changes.

For supported applications, use the default installation method when compatible. Ask the user to choose only when alternatives materially affect requirements, costs, access or recovery. Honor a requested version. Otherwise use the supported stable default and flag compatibility constraints. Distinguish the extension revision from the application version. If the installer selects a version at runtime, disclose this before installation and verify the installed version afterward.

## Prerequisites

When installing an ECS public extension, run [the OOS target checker](scripts/check-oos-target.py) on the host that submits the OOS request. The script requires Python 3.6 or later (`python3`) and uses only the Python standard library. Check the interpreter with `python3 --version`.

## Alibaba Cloud CLI version

Cloud API calls in plugin mode require Alibaba Cloud CLI >= 3.3.3. Before the first call, run `aliyun version` where the CLI will execute. If the command is missing or the version is older, follow the [official installation and update guide](https://help.aliyun.com/zh/cli/install-update-alibaba-cloud-cli) for that OS. Run `aliyun version` again to verify the minimum version before proceeding.

## User-Agent for cloud API requests

1. Before the first cloud API call through `aliyun` in this session, read the skill's [version manifest](references/manifest.json). Use its top-level `version` as `{skill-version}`. If it is missing or is not a nonempty string, report the manifest error and suspend cloud API calls.
2. Generate a random 32-character lowercase hexadecimal `{session-id}` for this skill. Reuse it throughout the session. Generate a separate value for each new session or other skill.
3. Append `--user-agent "AlibabaCloud-Agent-Skills/alibabacloud-ecs-guestos-ops/{session-id} skill-version/{skill-version}"` to every cloud API command, substituting both values before execution. This includes queries, writes, polls, retries and rollbacks. Local CLI help and guest OS commands do not require the parameter.

## Operating procedure

1. **Clarify intent.** Identify the target and expected outcome from context. Resolve facts through read-only checks where possible. Ask for missing details before making changes if ambiguity remains. For example, if the user says "the disk is full, expand it," ask which instance if it is unknown. If the instance and mount point are known, trace the mount to its disk. Ask which disk or what final size the user wants only if still unclear.
2. **Choose where to execute.** When the user supplies an ECS instance ID, use Alibaba Cloud CLI plugin mode to operate on that instance. When the user intends a local operation, execute on the local machine. For cloud operations, check the [RAM permissions required for the operation](references/ram-policies.md).
3. **Show the plan.** Check feasibility, risks, confirmation points, acceptance checks and recovery options before writing. Explain any gaps in recovery. For a long procedure or one spanning multiple guides, use the agent's plan or task-list tool to track steps in dependency order. If no such tool is available, maintain the checklist in the conversation.
4. **Confirm impact and scope.** Proceed with read-only checks. An authorized, low-impact change with a clear reversal procedure can proceed directly. For other changes, especially service interruptions, broader access, additional charges or changes that are hard to reverse, explain the target, scope, impact, recovery method and any irreversible consequences. Proceed if the user has explicitly accepted those impacts. Otherwise wait for confirmation. Each confirmation covers only the resources and operations listed.
5. **Execute and verify each step.** Prepare agreed backups before the affected change. Treat even a temporary file probe as a write. Verify each step before marking it complete. After a clarification, reuse valid observations. Recheck stale facts and verify the target and live state before resuming writes. Rebuild stale changes against the latest state. If the target, scope, cost or recovery conditions change, pause the affected step, explain the difference and confirm the revised scope. Verify the user's workload-level outcome at the end.
6. **Recover on failure.** Check which changes took effect, reverse them according to the recovery plan and retest. Report what was restored, any remaining changes and outstanding work.

## Efficient execution

- Batch independent read-only checks on the same target. Reuse valid observations and instructions within the task. Return only the fields needed for the next decision or verification. For diagnostics, read the relevant log excerpt around the failure.
- Poll the original asynchronous task at intervals appropriate to its duration. Back off while its status is unchanged and stop at a terminal state or deadline. If the outcome is unknown, report it as unverified.
- Finish after the required checks pass. Skip unrelated diagnostics and duplicate reports. Create extra files only when required for execution, recovery, verification or a requested deliverable.

## Communicating with the user

- **Progress.** Give a short plan with the main risk before a change. At each milestone, state what changed and how it affects the workload. Keep operational evidence in redacted records.
- **Decisions.** Ask only for missing information that affects the requested outcome. Group independent choices in a short list. For each, state the action, impact and input needed. Resolve dependent choices in order. Reuse an explicit decision while its scope and risks remain unchanged.

## Final reply

Start with the answer to the user's request. For a change, name the target and state the verified outcome, including when no change was needed. For a query, diagnosis or walkthrough, give the requested findings or instructions. For a plan only, include cost and recovery implications, state that nothing changed and stop without seeking execution approval.

Include only the following when applicable. A single sentence can be enough.

- **Requested results.** Honor the requested fields, format and safe deliverables. Save requested receipts separately unless the user asks to see them in the reply.
- **Key changes.** Compare only values that matter to the goal. Use a small table if it helps. Skip unchanged rows unless they answer a question or confirm an explicit constraint.
- **How to use the result.** Give the access point or instruction needed to get started. For an application install, include the verified version and program location. Mention a missing version only if requested or material to use.
- **Impact and action.** Always disclose partial or unverified results, unintended changes, service impact and unresolved risks to the task. On failure, include the cause if known, rollback outcome and remaining impact. Ask for a decision only if required to finish the task.

Perform every required check. Unless explicitly requested, keep verification steps, command output, trace IDs, checksums, configuration internals, script and backup paths, resolved errors and unrelated environment notices out of the reply. On routine success, stop after the result. Do not append optional maintenance, repeat earlier decisions or restate accepted risks unless conditions changed.

Before sending, check each sentence and table row. If removing it leaves the user equally able to judge completion, use the result and decide what to do, remove it. Preserve explicitly requested information and material risks.

### Output examples

Adapt these examples to the user's language and task. Tables, bullets and icons are optional. Use only evidence from the current task for all values and claims.

#### Disk expansion

> ✅ **Expanded disk `d-example` and the filesystem mounted at `/data` online on `orders-01`.**
>
> | Capacity | Before | After |
> | --- | ---: | ---: |
> | Cloud disk | 80 GiB | 100 GiB |
> | Filesystem | 79 GiB | 99 GiB |
> | Available on `/data` | 15 GiB | 35 GiB |

#### Incomplete expansion

> **The cloud disk grew to 100 GiB, but `/data` still has its original 79 GiB filesystem.** The instance has yet to detect the extra capacity. Billing for the additional 20 GiB has started.

#### Application installation

> ✅ **Docker CE 26.1.3 is running on `build-01`.**
>
> The client and daemon are installed in `/usr/bin`. Run `docker ps` on the instance to list running containers.

#### Swap configuration

> ✅ **1 GiB of swap is active on `web-01` and configured to start at boot.**
>
> `vm.swappiness` changed from 0 to 20 for the current session and future boots. Only root can now read or write `/www/swap`.

#### Security updates after reboot

> ✅ **All 3 requested Important security advisories on `web-01` are resolved.**
>
> The new kernel is running. Services recovered after 40 seconds of downtime.
>
> Two Moderate advisories remain deferred as requested.

#### Security updates pending reboot

> ⚠️ **Installed 12 security updates on `web-01`. The kernel fix takes effect after a reboot.**
>
> The reboot will briefly interrupt service. Which maintenance window should we use?
