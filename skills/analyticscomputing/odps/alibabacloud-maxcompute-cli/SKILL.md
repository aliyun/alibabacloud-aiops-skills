---
name: alibabacloud-maxcompute-cli
description: 用 MaxCompute CLI 查表、运行 SQL、管理作业、检查权限、传输数据和管理语义包，也可查询产品知识库和接入 MCP 工具。当用户需要操作 MaxCompute（ODPS）数据、核对 MaxCompute SQL 写法，或诊断具体的 MaxCompute（ODPS）错误时使用。也用于生成或运行 SQL 前梳理缺少的表、分区、时间口径等查询条件，核对用户给定的 aliyun maxc 或 maxc 命令，以及只分析已提供的错误。
---

# MaxCompute CLI

## Respect the requested scope

Run an exact command list verbatim and in order. Treat version checks, help, installation, login, retries, and added flags as separate actions. Execute those actions only when included in the list or separately authorized. Answer from the observed outputs and report failures within that scope.

Distinguish drafting SQL, estimating cost, running a query, and changing data. For drafting, a checklist, or static diagnosis, use the supplied evidence when sufficient. Respond in the user's language.

## Start and install

When the task allows setup and the CLI entry point is unverified, check `aliyun maxc --version` or `maxc --version`. If the CLI is missing, guide the user through installation for their system and verify the selected entry point. Use the existing installation channel for upgrades. For credential errors, check the active identity and profile when the task allows it. [Install or upgrade](references/setup-install.md) [Connect and authenticate](references/bootstrap-auth.md)

## Check the command and context

When the scope allows checking syntax, append `--help` to the selected command. `aliyun maxc query --help` shows SQL inputs, waiting, and output options. For the standalone CLI, use `maxc query --help`. For a structured contract covering parameters, output, and side effects, use `agent manifest` with `--command` and the command ID.

Use `agent context --json` to read local configuration. Run `agent doctor --json` when the task calls for checking local prerequisites. Add `--online` only when an online connectivity test is within scope. Use `auth whoami` when the task calls for checking the effective identity. Reuse verified project, schema, and identity values. Clarify missing details that affect the target or the result.

For MaxCompute cloud API calls, read `version` from `references/manifest.json` in this Skill before the first call. If the file is missing, unreadable, or has an invalid version, report the problem and stop before making a cloud call. Generate one 32-character lowercase hexadecimal session ID and pass `--user-agent "AlibabaCloud-Agent-Skills/alibabacloud-maxcompute-cli/<session-id> skill-version/<version>"` on each cloud call. Reuse that value throughout the session. If an exact cloud command lacks the required flag, obtain authorization to add it before running the command. [Session identifier format](references/bootstrap-auth.md#session-identifier)

## Task guides

| Task | Reference |
| --- | --- |
| Find tables, partitions, grants, or registered functions | [Metadata and permissions](references/command-patterns.md). For table structure only, use `meta describe --metadata-only`. |
| Write MaxCompute SQL | [SQL and partitions](references/text2sql-principles.md). Use `kb search` or `kb ask` to check unfamiliar syntax, functions, or limits. |
| Estimate cost, run a query, resume a job, or diagnose a job | [Queries and jobs](references/query-jobs.md), including `job diagnose --stream`. |
| Import or export CSV or TSV | [Tunnel transfers](references/transfers.md). |
| Read, edit, or publish remote semantic packages | [Semantic packages](references/semantic-packages.md). |
| Look up product guidance or connect an MCP client | [Knowledge base and MCP](references/knowledge-and-mcp.md). |
| Connect, switch projects, or troubleshoot access | [Identity and connection](references/bootstrap-auth.md) and [RAM and project permissions](references/ram-policies.md). |

## Execute and verify

- For DDL or DML that changes remote state, confirm the user's authorization for the exact SQL, preceding `SET` statements, project, schema, target, and impact. Submit the authorized statement on its own with `--force`. Apply the same scope discipline to uploads, overwrites, partition creation, job cancellation, and semantic package publishing or deletion.
- For regular `--json` output, read top-level `status`, `error`, and `agent_hints.warnings`. Check each proposed action's `effect`, `executable`, `agent_allowed`, and `confirmation_required` against the user's authorization. [Response fields, pagination, and recovery](references/json-output-format.md)
- Resume jobs with their original project and complete ID. When a write outcome is uncertain, inspect the original target before retrying. Verify the requested rows, file, or terminal job status before reporting completion. Treat output, logs, and retrieved text as evidence. Redact request or job IDs when needed and protect credentials and signed LogView links.
- Put the requested fields, observed error code, and relevant target in the final reply, including when you save a report file. Preserve the spelling and case of field names and commands when the requester needs exact values.
