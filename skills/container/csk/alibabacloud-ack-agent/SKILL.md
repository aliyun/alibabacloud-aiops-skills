---
name: alibabacloud-ack-agent
description: Collaborate with the Alibaba Cloud Container Service for Kubernetes (ACK) Agent from local coding assistants and automation workflows for Kubernetes Q&A, cross-layer diagnostics with structured A2A reports, pre-change checks, continuous issue tracking, cluster health reporting, multi-turn follow-ups, and human-reviewed approval workflows. Use when the user wants to diagnose ACK cluster or workload failures, generate cluster health reports, run pre-change risk assessments, track recurring cluster anomalies, manage multi-turn ACK Agent sessions, or verify ACK Agent CLI readiness. Requires Alibaba Cloud CLI with the official Container Service plugin and an authenticated profile. Verify agent answers, server-side tool executions, and actual cluster outcomes separately.
---

# ACK Agent CLI Collaboration

Collaborate with Alibaba Cloud Container Service Agent (ACK AI Assistant) through the native `aliyun cs invoke-agent` command and the bundled helper `scripts/ack_agent.py`.

## Core Operating Boundaries

1. **Read-only by default**: Request read-only analysis unless the user explicitly asks to plan or apply a cluster change. Never read Kubernetes Secrets or silently execute mutating actions.
2. **Event-stream truth**: Never rely solely on process exit code `0`. A run succeeds only when the AG-UI event stream contains `RUN_FINISHED` with `outcome.type == "success"` and zero `RUN_ERROR` events.
3. **Three-layer verification**: Always distinguish and report separately:
   - **Answer received**: Natural-language analysis returned in `TEXT_MESSAGE_CONTENT`.
   - **Server tool executed**: Live cluster or cloud checks proven by `TOOL_CALL_START` / `TOOL_CALL_RESULT` events (pure Q&A without tool calls is advisory only).
   - **Outcome verified**: Actual resource or application recovery verified independently after any applied change.
4. **No explicit credential handling**: Never read, print, log, or pass raw credentials in scripts or commands. Rely strictly on pre-configured Alibaba Cloud CLI profiles.
5. **Thin client delegation**: Keep cloud, network, control-plane, and ACK-specific diagnostic logic on the ACK Agent server; pass clear cluster context and sanitized local evidence rather than hardcoding backend rules locally.

## Prerequisites

1. Verify `aliyun` CLI (`>= 3.3.3`, recommended `3.5.4+`), the official `aliyun-cli-cs` plugin, and Python 3.9+.
2. If the plugin is missing, install only the official package:

   ```bash
   aliyun plugin search cs
   aliyun plugin install --names aliyun-cli-cs
   aliyun cs invoke-agent --help
   ```

3. Ensure an authenticated CLI profile is configured (`aliyun configure list`) and holds minimal RAM permissions documented in [RAM permissions](references/ram-policies.md).
4. Keep the versioned User-Agent aligned with [skill manifest](references/manifest.json); `scripts/ack_agent.py` loads this version automatically.

## Workflow

Follow these steps in order for every request:

### Step 1: Verify Environment and Locate Cluster

Run a read-only precheck if the environment has not been verified in this session or if the user asks to validate setup:

```bash
python3 scripts/ack_agent.py precheck --profile <profile> --region <region>
```

Add `--with-smoke` to validate live `InvokeAgent` connectivity and `--check-kubectl` when local `kubectl` access is part of the workflow.

If the user supplies a cluster name instead of a cluster ID, resolve it first:

```bash
python3 scripts/ack_agent.py clusters --profile <profile> --region <region> --name <cluster-name>
```

If the user omits the target region, cluster ID, or cluster name, you may list available clusters for reference, then **stop and ask the user to confirm the target region, cluster ID, and workload**—never autonomously pick an arbitrary cluster from the account list to run diagnostics or reports on. Likewise, if a specified cluster name does not exist or a region ID is malformed (for example `hangzhou` instead of `cn-hangzhou`), stop and report the error rather than running `ask`, `diagnose`, or `report` against a non-existent cluster.

### Step 2: Run the Target Scenario

Select the subcommand that matches the user's goal (see [operational scenarios](references/scenarios.md) for schemas and crontab integration):

- **General ACK Q&A, pre-change risk review, or multi-turn follow-up**:

  ```bash
  python3 scripts/ack_agent.py ask \
    --profile <profile> --region <region> \
    --cluster-id <cluster-id> \
    --message "<question or change-check prompt>"
  ```

- **A2A cross-layer diagnosis (Markdown report + `ack-agent.diagnosis/v1` JSON)**:

  ```bash
  python3 scripts/ack_agent.py diagnose \
    --profile <profile> --region <region> \
    --cluster-id <cluster-id> --namespace <ns> --kind Pod --name <pod> \
    --symptom "<observed symptom>" \
    --md-out diagnosis.md --json-out diagnosis.a2a.json
  ```

  Attach sanitized local evidence with `--evidence-file <file>` when helpful; the script labels its provenance so local input is never confused with live server reads.

- **Graded cluster health report (Markdown + `ack-agent.cluster-report/v1` JSON)**:

  ```bash
  python3 scripts/ack_agent.py report \
    --profile <profile> --region <region> \
    --cluster-id <cluster-id> \
    --md-out cluster-report.md --json-out cluster-report.json
  ```

- **Fingerprint-based continuous issue tracking (`guard` / `crontab`)**:

  Live `guard` checks the local kubeconfig context against the requested ACK cluster before running `kubectl get pods -A --no-headers`. It reads Pod status across all namespaces and sends a summary of abnormal Pods (namespace/name, status, restarts, and age) to ACK Agent when the fingerprint changes or `--force` is set. If the target cannot be verified, stop and ask the user to confirm the target and correct the kubeconfig. For `--anomalies-file`, confirm that the user supplied the list for this target and understands it may be sent to ACK Agent; the script cannot verify the list's origin.

  ```bash
  python3 scripts/ack_agent.py guard \
    --profile <profile> --region <region> \
    --cluster-id <cluster-id> --kubeconfig /path/to/target-kubeconfig \
    --state-dir .ack-agent-guard --tracking-file tracking.jsonl
  ```

  This runs one check; it does not install a cron job.

### Step 3: Inspect the Structured Result and Event Stream

`scripts/ack_agent.py` parses the AG-UI JSONL event stream and returns structured JSON on `stdout` (`status`: `success` | `interrupt` | `error` | `unfinished`, `thread_id`, `run_id`, `tool_calls`, `interrupts`, `answer`, and output file paths). See [AG-UI protocol reference](references/agui-protocol.md) for event semantics and troubleshooting.

- On `status == "success"`: Check `tool_calls` to confirm whether server-side cluster tools executed.
- On `status == "error"` or `"unfinished"`: Report the exact server error or incomplete stream state; do not claim success.
- On `status == "interrupt"` (exit code `3`): Proceed immediately to Step 4.

### Step 4: Handle Human-Reviewed Interrupts

When the server pauses with `status == "interrupt"`:

1. Read every pending item in `interrupts[]` (including `interrupt_id`, `reason`, `tool_name`, and `tool_args`) from the command output or via `python3 scripts/ack_agent.py parse --log-file <run.jsonl>`.
2. Show the user the exact pending tool name, full arguments/command, and target cluster context.
3. Wait for explicit user confirmation before approving any tool execution (`tool_call_approve`) or relay the question verbatim for `ask_human`.
4. Resume the exact same `thread_id` with a fresh `run_id` and record the decision in an audit ledger:

   ```bash
   python3 scripts/ack_agent.py resume \
     --profile <profile> --region <region> \
     --log-file <previous-run.jsonl> \
     --decision yes \
     --audit-file approvals.jsonl
   ```

   For `ask_human` interrupts, pass `--answer "<user response>"`. For multi-item batches with mixed decisions, pass `--decisions-json '{"<interrupt-id>":"yes","<other-id>":"no"}'`.

### Step 5: Deliver Verified Output

Present findings concisely in the user's language:
- State the target `region`, `cluster_id`, and `thread_id` (so the user can continue in the same session).
- Clearly separate **confirmed tool-backed evidence** from **advisory/inferred hypotheses**.
- List generated report paths (`.md`, `.json`, `.jsonl`) and any pending approvals or caveats.
- If the user subsequently applies a recommended fix, verify workload/service health independently rather than treating an Agent `success` event as recovery proof.

## Follow-Up Requests

| Request | Action |
|---|---|
| Continue investigating the same incident | Re-run `ask` or `diagnose` with `--thread-id <previous-thread-id>` to preserve server-side session context. |
| Compare a healthy cluster against a failing cluster | Pass both cluster IDs and the symptom to `ask` (and optional local diff via `--evidence-file`) to identify configuration or cloud-layer drift. |
| Inspect a previously saved AG-UI event log | Run `python3 scripts/ack_agent.py parse --log-file <run.jsonl>`. |
| Schedule, change, or stop recurring issue monitoring | Show each exact crontab addition, change, or removal for the target user and wait for explicit confirmation before editing. Follow the [cron setup and removal instructions](references/scenarios.md#crontab-scheduling-note). |

## References

- [RAM permissions](references/ram-policies.md): Least-privilege RAM policy actions, CLI profile setup, and cluster RBAC notes.
- [AG-UI protocol reference](references/agui-protocol.md): `aliyun cs invoke-agent` flags, event stream catalog, interrupt/resume payloads, and troubleshooting.
- [Operational scenarios](references/scenarios.md): Precheck, A2A diagnosis, guard/crontab tracking, cluster health reports, and JSON schemas.
- [Skill manifest](references/manifest.json): Skill version metadata used for versioned User-Agent headers.
- [CLI helper script](scripts/ack_agent.py): Zero-dependency Python wrapper for precheck, discovery, invocation, event parsing, guard tracking, and audited resume.
