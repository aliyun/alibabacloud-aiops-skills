# Operational Scenarios and A2A Output Schemas

## 1. Environment Precheck and Readiness Gate

Run precheck before demonstrations, CI integration, or first-time onboarding:

```bash
python3 scripts/ack_agent.py precheck \
  --profile <profile> \
  --region <region> \
  --with-smoke \
  --out precheck-report.md
```

Checks performed:
- `aliyun` CLI availability and version (`>= 3.3.3`, recommended `3.5.4+`)
- `aliyun-cli-cs` plugin and `aliyun cs invoke-agent --help` availability
- Profile validity status via `aliyun configure list` (without exposing credential values)
- Endpoint HTTPS reachability with bounded timeout
- Optional `kubectl` client and cluster `/readyz` probe (`--check-kubectl`)
- Optional live read-only smoke run (`--with-smoke`) verified strictly via `RUN_FINISHED.outcome.type == "success"`

## 2. A2A Cross-Layer Diagnosis (Markdown + Structured JSON)

Produce both a human-readable analysis report and a deterministic machine-readable JSON artifact for upstream Agent-to-Agent (A2A) pipelines:

```bash
python3 scripts/ack_agent.py diagnose \
  --profile <profile> \
  --region <region> \
  --cluster-id <cluster-id> \
  --namespace <namespace> \
  --kind Pod \
  --name <resource-name> \
  --symptom "Pod stuck in ImagePullBackOff" \
  --evidence-file pod-describe.txt \
  --md-out diagnosis.md \
  --json-out diagnosis.a2a.json
```

Design guarantees:
- **Explicit data provenance**: Any local evidence passed via `--evidence-file` is labeled as client-collected so the server never misrepresents local snippets as live cluster reads.
- **Deterministic envelope completion**: Because the server may redact resource IDs in text replies, `scripts/ack_agent.py` writes verified `cluster_id`, `region`, `namespace`, and `resource` fields directly into the `.a2a.json` output.
- **Multi-turn convergence**: Reuse the returned `threadId` with `ask --thread-id <id>` to refine hypotheses using live server-side tools (cloud OpenAPI, control-plane logs, node diagnostics).
- **Dual-cluster drift comparison**: Supply both cluster IDs and the comparative symptom in `ask` (or attach diff evidence via `--evidence-file`) to isolate configuration, network, or addon drift between a working cluster and a failing cluster.

### A2A Diagnosis Schema (`ack-agent.diagnosis/v1`)

```json
{
  "schema": "ack-agent.diagnosis/v1",
  "region": "cn-hangzhou",
  "cluster_id": "<cluster-id>",
  "namespace": "default",
  "resource": {
    "kind": "Pod",
    "name": "<pod-name>"
  },
  "symptom": "...",
  "root_cause": "...",
  "confidence": 0.95,
  "severity": "medium",
  "evidence": [
    {
      "source": "server_tool|local_evidence",
      "fact": "..."
    }
  ],
  "recommended_actions": [
    {
      "action": "...",
      "command": "...",
      "risk": "..."
    }
  ],
  "verification": ["..."],
  "data_origin": "local_evidence+agent_analysis",
  "realtime_cluster_access": true,
  "tool_calls": ["describe_cluster", "exec_command"]
}
```

## 3. Continuous Issue Tracking (`guard` + `crontab`)

Control token and API cost by invoking ACK Agent only when the cluster anomaly fingerprint changes (new issue, worsening issue, or recovery):

```bash
python3 scripts/ack_agent.py guard \
  --profile <profile> \
  --region <region> \
  --cluster-id <cluster-id> --kubeconfig /path/to/target-kubeconfig \
  --state-dir .ack-agent-guard \
  --tracking-file tracking.jsonl
```

Execution flow:
1. Checks the selected local kubeconfig context against the requested ACK cluster using one read-only `DescribeClusterDetail` call per poll. After verification, runs `kubectl get pods -A --no-headers` across all namespaces and summarizes rows outside `Running`, `Completed`, and `Succeeded` as namespace/name, status, restarts, and age. If the endpoint cannot be verified (for example, an IP-only endpoint or custom alias with no matching ACK hostname), Guard stops before listing Pods. Confirm the target and use a trusted kubeconfig for its verified HTTPS endpoint; do not bypass TLS or enable public access for Guard. Alternatively, `--anomalies-file` skips local collection and cluster verification. Confirm the list belongs to the target and may be sent to ACK Agent; it is labeled as user-supplied evidence.
2. Computes a sorted SHA-256 fingerprint and compares it against `<state-dir>/fingerprint`. Use a separate state directory per profile, region, cluster, and source (live vs. supplied file). After upgrading, start with a new directory if the previous state predates target binding; retain old logs separately.
3. Invokes `aliyun cs invoke-agent` **only when the fingerprint changes or `--force` is passed**, reusing `<state-dir>/thread_id` so the Agent keeps full historical context.
4. Appends one structured record to `tracking.jsonl` (ready for SLS, alerting webhooks, or dashboards).
5. Exit codes for scheduler and alerting integration:
   - `0`: No anomalies observed or supplied (a supplied empty list does not establish cluster health)
   - `1`: Anomalies detected
   - `2`: Guard check or CLI invocation failed
   - `3`: Server paused on `interrupt` awaiting human review

### Crontab Scheduling Note

A cron job runs unattended using the specified CLI profile and kubeconfig. Before installing, changing, disabling, or removing a job, show the target user and each exact crontab line to add, replace, or remove. Include the schedule, explicit `PATH`, target profile/region/cluster, dedicated kubeconfig, and absolute paths for the script, state, and logs. Wait for explicit confirmation before editing. Re-preview and ask again if the crontab changed since approval. Do not put credentials in the entry.

Example for review only (substitute actual values and quote them for cron and the shell):

```cron
# ACK Guard: <unique-job-id>
*/30 * * * * PATH=/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin python3 /path/to/scripts/ack_agent.py guard --profile <profile> --region <region> --cluster-id <cluster-id> --kubeconfig /path/to/target-kubeconfig --state-dir /path/to/state --tracking-file /path/to/tracking.jsonl >> /path/to/cron.log 2>&1
```

To stop future runs, preview removal of the job line and its unique marker, then obtain confirmation. Use `crontab -e` as the job owner to remove only those two lines. Verify with `crontab -l` that the job is gone and unrelated entries are unchanged. An already-running check is not stopped by removing the schedule. Leave the state and logs in place unless the user separately asks to remove them.

## 4. Cluster Health Report and Pre-Change Risk Check

Generate a graded read-only cluster health report:

```bash
python3 scripts/ack_agent.py report \
  --profile <profile> \
  --region <region> \
  --cluster-id <cluster-id> \
  --md-out cluster-report.md \
  --json-out cluster-report.json
```

For pre-change or pre-upgrade validation, attach the candidate manifest or change plan with `ask --message-file <plan.md>` (or `diagnose --evidence-file <manifest.yaml>`) and instruct read-only risk assessment before applying changes in CI/CD.

### Cluster Health Report Schema (`ack-agent.cluster-report/v1`)

```json
{
  "schema": "ack-agent.cluster-report/v1",
  "region": "cn-hangzhou",
  "cluster_id": "<cluster-id>",
  "score": 82,
  "summary": "...",
  "risks": [
    {
      "level": "high|medium|low",
      "item": "...",
      "evidence": "..."
    }
  ],
  "abnormal_pods": [
    {
      "namespace": "default",
      "name": "<pod-name>",
      "status": "ImagePullBackOff"
    }
  ],
  "tool_calls": ["describe_cluster", "list_cluster_nodes"]
}
```
