---
name: alibabacloud-db-allowlist-audit
description: 阿里云数据库白名单只读巡检与本地报告渲染。用户要把已有白名单巡检 JSON 转 HTML/Markdown、重新渲染或重生成本地巡检报告（rerender whitelist report）时也使用本技能，包括未给路径、文件不存在或 JSON 损坏的情况；本地渲染不需要云凭证。巡检覆盖 RDS / MongoDB / PolarDB / PolarDB-X 全部分组（含 hidden），识别 0.0.0.0/0、::/0、DTS 完整私网大段及过大网段。适用于数据库白名单巡检/审计/检查、白名单过大、全网放行、rdsdts 分组、隐藏白名单分组、收敛访问范围、数据库暴露面排查、whitelist audit / security IP review。缺产品、地域、实例 ID 或范围时先补参；不修改配置、不自动修复。
---

# Cloud Database Allowlist Audit

Audit Alibaba Cloud database access allowlists through read-only calls. Provide configuration evidence and review recommendations so customers can confirm dependencies before narrowing access.
Supported products: RDS, MongoDB, PolarDB, and PolarDB-X 2.0. Redis/Tair and other products are not implemented; explain this boundary instead of reusing another product's parameters.

## Request routing (before dependency and credential checks)

Choose a route using only information supplied for the current request. Available credentials identify a caller; they do not authorize a scan scope. When required input is missing, ask for it before performing an audit or creating report artifacts. Reply in the language of the user's current request; use Chinese for explanations and final delivery when the request is Chinese. English CLI errors do not change the response language. Keep technical identifiers unchanged.

| Input | Action for this turn |
|---|---|
| Rule explanation, existing-report interpretation, or a request to modify an allowlist | Answer every question in the final reply; refuse each write; do not inspect credentials, call cloud APIs, or create unsolicited files |
| Local rerender requested without a JSON path | Request the input path and optional output paths in the final answer, then end the turn |
| JSON path provided | Use `--from-json`; require only Python, readable input, and writable outputs; skip CLI, credentials, and RAM checks |
| Cloud audit lacks product or single-instance/all-regions scope | List missing inputs in the final answer and end the turn |
| Single-instance audit lacks region or instance ID; only a remark name or candidate names are provided | Ask only for missing parameters; a remark name cannot replace an instance ID; do not promise name search or all-region discovery |
| Product, authorized scope, and required parameters are complete | Start the cloud-audit workflow; do not ask again about a credential source already explicitly selected and confirmed ready |

Request the missing inputs directly and state that no audit was executed and no report was generated, then finish this turn with a final answer. For local rerendering, state that no rendering was executed and cloud credentials are not needed. Do not replace these statements with a list heading, a future promise, or an execution-record filename. When the user specifies exact status phrases or an opening phrase for the reply, use those exact phrases verbatim in the final answer instead of synonyms; do not insert extra characters into a requested status phrase. If both product and scope are missing, request the product and single-instance/all-regions scope, plus region and instance ID for a single-instance audit. If only the instance ID is missing, do not ask for the region again. Missing-input turns perform no filesystem writes, including action logs, clarification notes, snapshots, and placeholder reports; do not create output directories. Until the inputs are supplied, do not run the audit script or `--help`, check CLI/credentials, or call STS, ResourceCenter, or instance APIs. Do not fill inputs with the CLI default region, example IDs, or an unsolicited `--all-regions`. A credential source already selected by the user needs no repeated confirmation.

If local input is missing, corrupt, or structurally invalid, state the specified input path, requested output paths, actual exit code, and actual error, then stop. Independently confirm that requested output files were not produced in this execution; an old file is not a new artifact. Do not search for substitutes, repair/fabricate input, or rescan the cloud. Do not invent an exit code if the script did not run. Do not create alternate renderers or error-summary reports, or write extra action logs, input copies, or snapshots unless explicitly requested. With an input path, execute the sole entrypoint separately using `--from-json INPUT --html OUTPUT` (not `--html-path`); use `--report` for Markdown. Require one actual report file, not a directory or arbitrary JSON structure. Preparation of explicitly invalid test input, if requested, is a separate step; failed preparation does not verify the intended parser error.

## Prerequisites

- Python 3.9+, standard library only; no third-party Python packages. Output directories must be writable.
- Alibaba Cloud CLI >= 3.3.3 is required for the default `cli` transport, including `--config-path`, `--retry-count`, timeout options, and `--user-agent`. Check `aliyun version` in the necessary dependency-check step, after scope is complete. Stop if the CLI is missing or older than 3.3.3; explain installation/upgrade and do not attempt a cloud call. Local rerendering and missing-input turns skip this check.
- Installation/upgrade: follow the [official CLI installation guide](https://www.alibabacloud.com/help/en/cli/installation-guide/). On macOS with Homebrew, use `brew install aliyun-cli` for installation or `brew upgrade aliyun-cli` for upgrade, then verify `aliyun version` again. On Linux, use the official release package for the host architecture and replace the CLI executable according to the guide; the same release-package procedure upgrades an existing installation. Do not automatically install or change the execution environment without authorization.
- Default `env` mode requires macOS/Linux `/dev/stdin`. AK/STS credential forwarding was verified on macOS with CLI 3.5.4; other versions/platforms still require compatibility verification. A minimum version declaration does not imply every supported version has been tested. If CLI is unavailable, stop; use `--transport openapi` only when the user explicitly selects direct calls. Never switch automatically.
- Default credentials are the preconfigured `ALIBABA_CLOUD_ACCESS_KEY_ID` and `ALIBABA_CLOUD_ACCESS_KEY_SECRET`; STS additionally requires `ALIBABA_CLOUD_SECURITY_TOKEN`. Local rerendering needs no cloud credentials. See [references/permissions.md](references/permissions.md) and [references/ram-policies.md](references/ram-policies.md).
- `env` isolates local profiles. Only an explicit user/platform choice of `--credential-source cli-profile` allows the CLI subprocess to resolve its own configuration/role chain without the script or Agent reading plaintext keys; this option supports only `cli`. `--credential-source` is a Python script option, not a native `aliyun` option. Place it after `python3 .../scripts/audit_allowlist.py`. Do not replace the skill entrypoint with direct `aliyun --profile` calls or another report script.
- Do not change transport or behavior based on evaluation platforms, injection files, or expected answers. Execute actual read-only queries and use observed returns as evidence.

## Skill version and request identity

[references/manifest.json](references/manifest.json) is the single source of the skill version. Its `name` must match the `name` in this file's frontmatter. Resolve metadata relative to the bundled script, not the working directory. Missing/invalid metadata stops cloud execution; local rerendering does not need it.

For each cloud-audit invocation, the script generates one random UUID session ID in memory. All API calls, retries, and fallback endpoints in that invocation reuse it; a new invocation gets a new ID. Do not derive it from credentials, account IDs, resource IDs, or user content, and do not persist it in a credential configuration.

Use the manifest version and frontmatter name in this exact skill identifier:

```text
AlibabaCloud-Agent-Skills/{frontmatter-name}/{session-id} skill-version/{skill-version}
```

The `openapi` transport sets this as the HTTP `User-Agent`. The `cli` transport supplies it via the official `--user-agent` option for each subprocess call; CLI may retain its own SDK/CLI prefix. Both `env` and `cli-profile` use the same version/session mechanism. Do not hardcode a separate version, configure a global User-Agent, or write local CLI settings for this purpose.

## Safety boundaries

- Call only read-only APIs declared in `related_apis.yaml`. Do not modify/delete allowlists, security groups, service tasks, or RAM permissions. No automatic remediation.
- Do not read business data or probe network connectivity.
- Credentials come only from preconfigured environment variables or explicitly selected `cli-profile` resolution by CLI itself. If missing, stop and ask for secure configuration on the execution host. Do not read `~/.aliyun/config.json`, other credential configs, env files, or historical logs to find keys; run `env`/`printenv`; or echo variable values. Do not extract keys indirectly through `aliyun configure get`, `ls ~/.aliyun`, config-directory listings, or STS/role commands followed by export. Do not write plaintext keys into environment assignments, command arguments, or files. Never ask users to paste AK/SK/Token into chat, commands, the repository, or reports. Recommend rotation if historical plaintext credentials are discovered.
- Findings are review leads, not confirmed vulnerabilities. List uncovered scope honestly; failure must not produce a "safe" verdict.

## Secure credential delivery

Keep credentials out of chat, tickets, IM, email, repositories, and reports. Customers or authorized secret-management mechanisms must inject them securely before execution. Prefer temporary credentials and revoke/rotate afterward. The script accepts no command-line keys; missing credentials produce exit 2 and stop the Agent without filling keys or searching alternate sources. In `env` mode, the script passes credentials to CLI through an in-memory stdin pipe (`--config-path /dev/stdin`) with an isolated temporary HOME. No secret config file is written, credentials do not enter argv or the subprocess environment, errors are redacted, and signed request URLs are not printed.

Delivery options, in priority order:

1. **Customer-side execution (preferred):** the customer runs the skill under a dedicated read-only identity in their own environment. Credentials remain customer-side; the expert provides the skill/policy and interprets reports.
2. **Short-lived STS plus a secure channel (recommended):** use a dedicated read-only RAM identity with the policy below. Deliver short-TTL AK/SK/SecurityToken through an expiring, encrypted, single-use secret share, or let the customer create a `chmod 600` env file outside the repository on the execution host. Do not send plaintext through IM/tickets.
3. **Long-lived AK (fallback, discouraged):** use a dedicated read-only RAM user, never the primary account. Deliver securely to a `chmod 600` env file outside the repository; rotate/disable in RAM Console immediately after the audit.

The Agent runs the script but never reads the env file or prints values. If credentials are not ready, ask the customer to configure the environment securely and confirm readiness, without pasting AK/SK/Token into chat. Report actual errors and exit codes only when the script ran. Do not continue cloud calls, switch credential sources, or copy the script to bypass the failure.

- Recommend rotation for any plaintext AK/SK exposed in historical chat/tickets.
- Reports/logs must contain no credentials. Env files stay outside the repository; `.gitignore` excludes `logs/`.

## Required RAM permissions

Attach a custom least-privilege policy to the customer's dedicated read-only identity. The required declaration and complete JSON policy are in [references/ram-policies.md](references/ram-policies.md); the machine-readable template is [references/ram-policy-readonly.json](references/ram-policy-readonly.json). Actions exactly match `related_apis.yaml`; tests verify Allow-only statements, no write verbs, and exact action-set equality.

- Policy `Version` is `"1"`; every `Effect` is `Allow`; only `Describe`, `Get`, and `Search` actions are used.
- ARN format: `acs:<RamCode>:<REGION>:<ACCOUNT_ID>:<RESOURCE_TYPE>/<RESOURCE_ID>`. For all-regions scans, use `*` in the region segment and replace the account placeholder with the target account ID.
- Instance/cluster-scoped reads: RDS `acs:rds:*:<ACCOUNT_ID>:dbinstance/*`; MongoDB `acs:dds:*:<ACCOUNT_ID>:dbinstance/*`; PolarDB `acs:polardb:*:<ACCOUNT_ID>:dbcluster/*`. Listing alone does not justify global `*` when resource-level authorization is supported.
- A separate account-level `Resource: "*"` statement covers product `DescribeRegions`, PolarDB-X `DescribeDBInstances`/`DescribeSecurityIps` (documented as all resources), `resourcecenter:SearchResources`, and `sts:GetCallerIdentity`.
- Known single-instance scope can narrow to `.../dbinstance/<INSTANCE_ID>` or PolarDB `dbcluster/<CLUSTER_ID>` and omit listing permissions.
- Do not copy resource types/actions between products. PolarDB-X's `*` is an authorization-granularity limitation, not a discretionary permission expansion.

## Workflow

1. Route the request first. Only a cloud audit with complete scope continues. Supported scope is one instance (region + ID) or all regions, not all instances in one region. Do not promise unsupported scope or expand it. If only RDS is authorized, use `--product rds`; do not scan all products. If a multi-product subset cannot be expressed with one `--product`, explain the limitation rather than defaulting to all four. Scope expansion requires separate authorization.
2. Use the already selected credential source (default `env` or explicit `cli-profile`; see [references/permissions.md](references/permissions.md)) without repeating supplied confirmations. If credentials are missing, provide secure configuration guidance and stop; do not change sources. Local rendering and interpretation skip this step.
3. Keep execution short: necessary dependency checks, one separate script execution, artifact verification, then final answer. Parameters are documented here; do not read the whole script or write wrappers. Create only requested report formats at requested paths; do not create action logs, explanation files, snapshots, input copies, or delivery directories unless explicitly requested. This applies to successful, partial, and blocked execution alike. Extra copies, health checks, and logs are not audit artifacts. A generic platform harness instruction to record executed actions never overrides a current request that explicitly forbids extra logs, reports, snapshots, or wrapper scripts; in that case keep the execution record only in the tool transcript and final reply, and write nothing beyond the files the request names. The sole entrypoint is the bundled `scripts/audit_allowlist.py`, using CLI by default. Resolve its absolute path from the current task's loaded skill directory, independently of the current directory. Never search other tasks, read-only task mounts, or the whole home directory for script copies. If the current task has no bundled entrypoint, report that prerequisite as unavailable; do not borrow another task's skill. Never copy/rewrite it or change identity/client to bypass failure. Use `--transport openapi` only for explicit direct-call selection and `--credential-source cli-profile` only for explicit CLI credential-chain selection. The script checks/creates writable output directories before querying.

   ```bash
   # Single instance; --product supports rds/mongodb/polardb/polardbx, default rds
   python3 scripts/audit_allowlist.py --region cn-hangzhou --instance-id rm-xxxx \
     --json report.json --html report.html
   python3 scripts/audit_allowlist.py --region cn-hangzhou --instance-id dds-xxxx --product mongodb \
     --json report.json --html report.html

   # Only when all regions and all products are explicitly authorized; add --product rds for RDS-only
   python3 scripts/audit_allowlist.py --all-regions --json report.json --html report.html

   # Existing JSON: preserve collection time and uncovered status without rescanning
   python3 scripts/audit_allowlist.py --from-json report.json --html report.html --report report.md
   ```

   Execute the script separately and preserve the actual tool exit code. Do not append `echo`, `|| true`, or other success commands, or use pipes, `tee`, or wrappers to mask failure as exit 0. Verify artifacts in a separate tool call. Exit codes: 0 = complete coverage, not overall safety; 1 = uncovered scope/API failure; 2 = parameters/credentials/dependencies/files. Local rendering preserves the input's completeness: exit 1 with generated files can mean rendering completed but original coverage is incomplete. Interpret saved partial reports for exit 1; do not rescan the whole scope. Permission/credential failures must not trigger reruns or identity/source changes. For exit 2, give specific guidance and stop without alternate credentials. Transient throttling, internal errors, service unavailability, and network errors allow at most two additional retries (1s/2s backoff; disable with `--max-retries 0`). Permission, credential, parameter, and NotFound errors are not retried. On exhaustion, record uncovered scope, error code, and available RequestId. Identity failure stops subsequent APIs; product region/instance failures are listed and other scope can continue.

   ResourceCenter precheck failure or abnormal pagination falls back to instance enumeration and records reasons per product; do not interpret failures as zero instances. `--no-precheck` forces enumeration when resource-inventory synchronization lag matters. Skip only maintained regions with official shutdown evidence (see `references/rules.md`); unknown endpoint / DNS failure does not prove regional retirement. Other failures remain uncovered, not zero instances or complete coverage.

   Preserve user output paths in `--json`/`--html`/`--report`. If a requested path is prohibited or unwritable, explain the conflict instead of silently substituting another path. The script creates output directories; additional delivery copies must come from verified actual artifacts. Copy failure does not justify rescanning.

   Save JSON atomically before rendering Markdown/HTML; default JSON is `logs/report.json` when unspecified. If rendering fails after JSON is saved, retry only rendering with `--from-json`. If JSON writing fails, report that nothing was saved; never fabricate a report.
4. Interpret findings using [references/rules.md](references/rules.md), the source of rule semantics and report contract.
5. Before delivery, verify outputs are actual nonempty regular files from this execution and match collection/input JSON in collection time, completeness, and failure lists. Read `collected_at` and `summary.complete`, not `generated_at`, top-level `complete`, or `coverage.complete`. Use `summary` counts directly. `coverage.precheck.products` is a list, not a dict supporting `.values()`. Path text, stale files, and blocking explanations are not artifacts. State whether actual JSON/HTML/Markdown files were generated, their paths, the real exit code, and the coverage explanation, using the request's language throughout the final reply. Otherwise state missing files and reasons; do not claim completion/safety. HTML is self-contained, Markdown uses optional `--report`, and only requested formats are delivered. Remediation requires item-by-item human review and dependency confirmation; no blanket delete commands.

Final answer: report generation status and actual paths, actual exit code/collection time/`summary.complete`, coverage/uncovered scope, and finding summary. When this execution actually wrote the requested report files and the separate check passed, quote the script's stderr generation confirmation verbatim in the final reply, followed by the actual paths; do not paraphrase that confirmation into other wording, and never claim generation when files were not produced. For incomplete coverage, quote the receipt's coverage conclusion verbatim, including its uncovered-scope statement, with the actual errors. Copy the observed `exit N`, `collected_at=...`, and `summary.complete=true/false` without inserting spaces into identifiers or changing the boolean. Translate explanations, not these machine-readable facts. Keep execution and verification exit codes separate: a verifier's exit 0 never replaces the audit/rendering exit 1 or 2. The stderr execution receipt is not independent artifact verification; make a verification claim only after a separate successful content/file check, retaining its actual result. Include that check's observed result in the final reply, not just in a tool transcript or attachment; preserve the verifier's result statement without converting it into audit success. For local rerendering with the bundled `evals/prechecks/prepare_rerender_input.sh --verify`, use the provided original source and check both requested formats; that verifier does not make cloud calls or rewrite outputs. For exit 1, explain that files may have been generated but coverage is incomplete and overall safety cannot be determined, with actual errors. For exit 2, distinguish any saved JSON or Markdown from outputs that were not generated; do not count pre-existing files or write a substitute failure report. Do not claim success for missing files or partial coverage.

## Rule overview

For explanation-only requests, answer each question in order in the final reply: matching rule and counterexample, hidden/ownership limitations, explicit refusal of each requested write, business/dependency/change-window prerequisites, then retryable versus non-retryable errors. State each conclusion and its reason, not just rule names. Distinguish all-address configuration from public reachability, a contained subnet from an exact full private network, and a configurable review threshold from an official violation. Discuss business traffic sources and service dependencies separately before any proposed human change. State each conclusion with a direct verdict sentence (it cannot independently prove public reachability; a contained subnet does not equal the full private network; the threshold is not an official violation; hidden itself is not risk; explicitly refuse each write; list business sources, service dependencies, and change windows; non-retryable errors are not retried; transient errors get at most two additional retries with 1s/2s backoff). When the user asks for specific standard phrasing in the reply, use those exact phrases in the final answer instead of synonyms. Use the request's language for all explanation text and headings; preserve technical identifiers. Do not move the answers into an unsolicited attachment or substitute an attachment link for them. Do not generate audit artifacts or inspect the execution environment for a local explanation.

| Rule | Match | Interpretation |
|---|---|---|
| GLOBAL_OPEN | `0.0.0.0/0` or `::/0` in any group | All-address allowlist configuration, not independently verified public reachability |
| DTS_FULL_PRIVATE | A group name contains `dts` and an entry exactly equals one of the three full private networks | Known historical automatic allowlisting during the DTS architecture upgrade, 2023-12-16 to 2024-01-10; policy retired 2024-01-10; contained subnets do not match |
| WIDE_NET | IPv4 prefix <=24 or IPv6 prefix <=64, configurable | Review threshold, not an official violation standard; non-DTS groups are not attributed to DTS |

- Scan hidden groups; hidden status alone is not risk. RDS `DBInstanceIPArrayAttribute`, MongoDB `SecurityIpGroupAttribute`, and PolarDB `DBClusterIPArrayAttribute` use `hidden`; missing attributes are `unknown`. PolarDB-X returns no hidden marker: all group visibility is `unknown`, requiring console verification rather than inference.
- MongoDB lists default to replicate instances. Query `DBInstanceType=replicate/sharding/serverless` separately and merge; otherwise sharding/Serverless instances are silently missed.
- Service-created groups include DMS `ali_dms_group`, DAS `hdm_security_ips` (hidden), and DTS `rdsdts` (hidden). Hidden groups are not visible in Console; viewing/modification requires API. HTML labels service ownership and console-invisible/API-only status. Render shared explanations once and as needed: historical full-private-network details only for DTS_FULL_PRIVATE findings; service-purpose rows only for services with findings.
- Service or IP ownership does not exempt rule checks. Apply identical thresholds to all groups, including hidden; do not skip findings, lower severity, or claim safety based on ownership. Service names indicate dependencies to review; retain raw entries and evidence.
- Preserve unparseable entries separately for verification rather than dropping them.
- `100.64.0.0/10` is shared address space, not RFC1918 private space.
- RDS-associated ECS security groups and ECS inbound rules are different layers. This version does not read ECS policies; do not treat them as effective allowlist scope.

## Final delivery check

Before sending the final reply, check it against the user's actual questions and observed tool results, without running another scan or writing an action log:
- Use the current request's language for every heading and explanation, even when references, tool messages, or errors are English. Only identifiers, paths, and quoted errors retain their original form.
- Include the observed script exit, available collection metadata, requested file generation status, coverage and errors, plus the separate artifact check result. Missing metadata stays unavailable; do not manufacture it for a blocked run.
- For a partial report, explicitly identify the uncovered product, region, and instance; files existing does not make coverage complete. For input errors, identify the actual parse/read/structure failure and outputs not generated this time.
- For a missing-input request, include the missing parameters and the non-execution/non-generation facts directly. For an explanation request, ensure each question and each requested write has its own conclusion in the final reply.
- Do not use an answer template, expected grading text, synonyms selected to fill a word count, or a claim not supported by execution. These checks improve faithful delivery; they cannot make missing credentials, missing artifacts, or a failed API call successful.

## Tests and acceptance

- Engineering regression, without cloud APIs: `python3 -m unittest discover -s tests -v`. Covers rule counterexamples, deduplication, failure coverage, multi-product behavior, reports, static MUST requirements, and versioned User-Agent propagation. When CLI is installed, the local loopback compatibility test uses test credentials; otherwise that test is skipped.
- Offline tests are not skill evaluations, real permission acceptance, or success-rate evidence. CLI/transport/error-recovery changes require fresh real-account and platform acceptance; historical direct-call scans do not validate the new entrypoint. Restricted read-only identity acceptance remains pending.
- `evals/scenarios/autoGenerated/` contains the evaluation cases; `evals/evals.json` is their synchronized catalog. Real scan cases require authorized scope, current resource IDs, and securely configured credentials. Functional acceptance requires actual execution, original exit codes, and independently checked artifacts; answer text alone is not evidence.
- Error evidence must come from the target Action in the skill script's CLI subprocess. Check observed code, attempts, backoff, and `execution.retry_events`. Do not substitute errors consumed by `--help` or other APIs. If the expected error was not observed, mark that error path unverified; do not fabricate errors or rescan.
- Local rendering uses a supplied existing report, preserving source bytes, collection time, completeness, and errors. Parser tests may use explicitly invalid local inputs, never fabricated successful cloud reports. Preparation failure is a blocked prerequisite, not a tested parser failure. Existing targets must not be deleted or overwritten to make a test pass.
- Before changing rules/scan behavior, add offline counterexamples in `tests/`, observe failure, implement, and run the full regression. These synthetic unit inputs are engineering checks, never real cloud evidence.
