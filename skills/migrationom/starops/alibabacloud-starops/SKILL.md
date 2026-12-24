---
name: alibabacloud-starops
description: Use to manage STAROps conversations, missions, digital employees, resources, notifications, and environment agents, or query official STAROps knowledge and best practices. Use when the user asks to diagnose or troubleshoot cloud services with STAROps, manage digital employees or their Skills/MCP/Satellites, run or inspect missions, manage notification contacts/robots/webhooks, or look up STAROps documentation and practices. Excludes local Agent Skill editing, generic MCP configuration, and unrelated host operations.
---

# STAROps CLI Skill

Manage STAROps with `python3 scripts/starops.py <group> <command> [options]`.
Use Alibaba Cloud CLI version >= 3.3.3; verify with `aliyun version` and upgrade with `aliyun upgrade` when needed.
Send all cloud business calls through this project's wrapper. Do not run native STAROps/CMS business commands directly.
Read the index and document for the current task; load only what the current step needs.

Resolve bundled scripts and references from the installation directory provided by the host; invoke scripts using their full paths.
Resolve user-provided attachment, configuration, and credential paths from the current working directory.

| Group | Entry | When to read |
| --- | --- | --- |
| conversations | [Conversation index](references/conversations/index.md) | Create or continue diagnosis, models, attachments, history, reconnect, human confirmation, stop |
| missions | [Mission index](references/missions/index.md) | Objectives, plans, configuration, schedules, manual execution, Tasks, reports |
| resources | [Resource index](references/resources/index.md) | Employees, Skills, MCP, Satellites, extensions, machines, notifications, satellited, artifacts, access tickets |
| knowledge | [Knowledge index](references/knowledge/index.md) | STAROps concepts, usage, limits, API differences |
| practices | [Practice index](references/practices/index.md) | Retrieve official public practices and organize operations |

batch and check are supporting entry points, not capability groups.
resources includes notifications and satellited subgroups. See the group indexes for missions result and specialized conversation actions.
This project has no legacy API compatibility layer.

## Scenarios

For workflows spanning groups, configuration dependencies, or task health, start with the current situation → first step table in the [scenario index](references/scenarios/index.md).
Read the matching workflow, then carry out its current step. Use group documents for individual operations and starting, reading, or stopping the same conversation.

Use the configuration scenario when an existing Skill and Mission work together; use the mission scenario to turn diagnosis or knowledge objectives into a task.
Use the employee and Mission inventory scenario for cross-employee inspection. Before changing employee Skills or other configuration, read [backup before update](references/scenarios/backup-before-update.md).
If no workflow applies, combine groups and load only the documents needed for the current step.

## Shared rules: read as needed

| Current operation | Read directly |
| --- | --- |
| First host setup | [Access and invocation](references/common/access.md) |
| Start a cloud workflow or change scope | [Account and region](references/common/scope.md), [Preflight checks](references/checks.md) |
| Read help or build parameters | [Shared parameters](references/common/parameters.md) |
| Choose models and reasoning efforts | [Model selection](references/common/models.md) |
| Update configuration or merge fields | [Configuration merging](references/common/configuration.md), the resource page |
| Supply or export credentials, clean private files | [Credentials and state directories](references/common/credentials.md) |
| Distinguish sandbox, MCP, and machine networks | [Network rules](references/common/network.md) |
| Operate on multiple objects | [Batch operations](references/common/batch.md) |
| Interpret results, exit codes, and verification after writes | [Exit codes](references/common/exit-codes.md), [Result verification](references/common/results.md) |

For cloud workflows, confirm scope using the account and region document, then follow the check document.
Public knowledge and practices need no account or check; local satellited actions check local prerequisites only.
Every command supports --help. Read it first when a parameter fails.

Updates to employees, Skills, MCP, Missions, Satellites, and extensions first read live configuration. A failed read prevents the write.
See configuration merging for omission, clearing, and preservation rules. Batch updates that pre-read also save private redacted snapshots; snapshot failure prevents that item's update.
For recovery, query, compare, and confirm using the scenario workflow. Scripts do not roll back automatically.
The calling Agent arranges pre-write queries, change confirmation, and post-write verification as described in the relevant document.

Pass credentials only by file path. Agents must not read real credentials or put them in conversations, logs, or command arguments.
Collect separate evidence for API acceptance, saved configuration, machine synchronization, and actual execution. State what remains unverified.

Official public material requires no cloud account:
[STAROps documentation index](https://help.aliyun.com/zh/starops/llms.txt),
[Best practices site](https://sls.aliyun.com/doc/starops/starops.html).
See [RAM permissions](references/ram-policies.md) and [Subscription](references/subscription.md) for permission and plan limits.
