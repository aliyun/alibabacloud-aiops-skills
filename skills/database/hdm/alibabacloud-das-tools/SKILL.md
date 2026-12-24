---
name: alibabacloud-das-tools
description: Use when the user names alibabacloud-das-tools or das-sql-trace, or asks to tag application SQL with application, module, action, owner, or trace ID metadata for Alibaba Cloud DAS slow logs, audit logs, or SQL Explorer. Not for querying existing logs or changing DAS service settings.
---

# Alibaba Cloud DAS Tools

## Scenario and Architecture

This package exposes one Skill. Select a tool by intent and read its workflow. The current tool adds source metadata to application SQL without changing DAS service settings.

## Installation and Pre-check

Keep the package directory structure when installing. Check only the prerequisites of the selected tool. SQL tracing runs locally and does not require installing, configuring, or updating the Alibaba Cloud CLI.

For a future tool that requires the cloud CLI, verify `aliyun version` is 3.3.3 or newer. Use the [CLI installation guide](references/cli-installation-guide.md) for a first install or major upgrade; use `aliyun upgrade` for routine updates on versions 3.3.5 and newer. Enable automatic plugin installation with `aliyun configure set --auto-plugin-install true` and update plugins with `aliyun plugin update` only in a CLI workflow that requires them. Do not run the installation guide's examples for the local SQL tracing tool.

## Environment and Authentication

`SKILL_DIR` is the absolute path to the installed directory containing this `SKILL.md`, not the target application directory. There are no global environment variables or cloud credentials required by the current tool. Do not read, print, or request AccessKey values.

## RAM Permissions

See [RAM policies](references/ram-policies.md). The following applies only to commands or APIs that require Alibaba Cloud RAM authorization, not to local file access errors.

> **[MUST] Permission Failure Handling:** When any command or API call fails due to permission errors at any point during execution, follow this process:
> 1. Read `references/ram-policies.md` to get the full list of permissions required by this SKILL
> 2. Use `ram-permission-diagnose` skill to guide the user through requesting the necessary permissions
> 3. Pause and wait until the user confirms that the required permissions have been granted

## Core Workflow

> **IMPORTANT: Parameter Confirmation** — Before executing any command or API call,
> ALL user-customizable parameters (e.g., RegionId, instance names, CIDR blocks,
> passwords, domain names, resource specifications, etc.) MUST be confirmed with the
> user. Do NOT assume or use default values without explicit user approval.

| Tool ID | Route here when | Workflow |
|---|---|---|
| `das-sql-trace` | The user wants DAS SQL comments, tags, or application-side instrumentation to identify `app`, `module`, `action`, `owner`, or `traceId` in DAS logs | [SQL tracing workflow](references/das-sql-trace/workflow.md) |

1. Match an explicit tool ID or a supported intent. If the request names only the Skill, is ambiguous, or matches no tool, explain what is supported and ask before acting. Do not run a default tool.
2. Read only the selected workflow and the references it needs from this entry point. Confirm the tool's target and parameters; run only authorized steps. Confirm before modifying application code or using a test environment.
3. Verify the outcome and follow the selected tool's rollback instructions if needed. Report unperformed checks as unverified.

## SQL Tracing References

| Reference | Use when |
|---|---|
| [SQL exit points](references/das-sql-trace/hook-points.md) | Finding and verifying hooks in the installed driver or framework |
| [Field strategies](references/das-sql-trace/field-strategies.md) | Choosing field sources and fallbacks |
| [Context propagation](references/das-sql-trace/context-propagation.md) | Evaluating concurrency boundaries |
| [Comment contract](references/das-sql-trace/comment-spec.md) | Implementing or testing comment formatting, sanitization, and placement |
| [Hot-path performance](references/das-sql-trace/performance.md) | Choosing an efficient hook and benchmarking it |
| [Plan and report templates](references/das-sql-trace/plan-template.md) | Preparing a proposal and reporting results |
| [SQL tracing commands](references/das-sql-trace/related-commands.md) | Running the read-only helpers |
| [SQL tracing verification](references/das-sql-trace/verification-method.md) | Running tool and application checks |
| [SQL tracing acceptance criteria](references/das-sql-trace/acceptance-criteria.md) | Checking scope, behavior, and evidence |

## Shared References

- [Package verification](references/verification-method.md), [acceptance criteria](references/acceptance-criteria.md), and [maintenance commands](references/related-commands.md).
- [Package manifest](references/manifest.json) and [dependency API inventory](related_apis.yaml).

## Adding a Tool

Use a lowercase, hyphenated tool ID. Add `workflow.md` and optional guides to a tool-ID subdirectory of `references/`. Keep executable helpers and regression tests in matching subdirectories of `scripts/` and `tests/`, respectively. Do not add a new top-level tool directory or another `SKILL.md`.

Register the workflow in the routing table and link its guides directly from this `SKILL.md`; do not link references to other references. Add discovery triggers to the description only when needed. Keep the version at Skill level. Update the API inventory, RAM policies, authentication, and observability only when an added tool actually calls Alibaba Cloud OpenAPI.