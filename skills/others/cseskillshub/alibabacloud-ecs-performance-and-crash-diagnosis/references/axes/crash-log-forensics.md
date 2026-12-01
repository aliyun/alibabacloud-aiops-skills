---
name: alibabacloud-ecs-crash-log-forensics
description: |
  Read-only crash/downtime log forensics for Alibaba Cloud ECS: verifies instance state via read-only queries, interprets customer-provided crash logs, explains reboot events and suppressed downtime notifications, and lists evidence gaps with customer-run preservation steps (kdump, Windows kernel dump, atop, snapshots).
  Use when an ECS instance crashed, hung, froze, blue-screened or rebooted by itself and logs/dumps should locate the cause.
  Triggers: "instance rebooted with no log", "server hung or died suddenly", "Kernel-Power 41", "EventLog 6008", "Out of memory: Killed process", "blocked for more than 120 seconds", "errors=remount-ro", "InstanceFailure.Reboot / SystemFailure.Reboot", "vmcore / memory.dmp / hs_err_pid".
  Do NOT use: general reboot-cause entry point -> alibabacloud-ecs-reboot-or-crash-diagnosis; boot repair, pure network interruption, website 404/502, disk capacity, intrusion cleanup -> matching diagnosis skills.
---

# ECS Crash and Downtime Log Forensics

Forensics for Alibaba Cloud ECS instances that crashed, hung, froze, blue-screened or rebooted unexpectedly: "my instance rebooted four times with no log", "the server hung and I could not connect", "Windows Event Viewer shows Kernel-Power 41 but there is no memory.dmp", "the system log says Out of memory: Killed process", "the root filesystem turned read-only and boot is stuck". The skill confirms what the cloud side can see with read-only queries, interprets the crash/kernel/application log text the customer provides, explains reboot event types and missing downtime notifications, identifies which decisive evidence is missing (vmcore, memory.dmp, atop history, console serial log), and outputs customer-executed preservation steps so the next occurrence can be root-caused.

Core approach: gather cloud facts, interpret the provided log text against the embedded taxonomy, cite every verdict by its exact log line, grade confidence honestly, and close with an evidence-gap checklist plus next steps. This skill never changes any cloud resource and never executes anything inside an instance.

## Absolute Rules

1. **ABSOLUTE PROHIBITION (read-only enforcement):** Under NO circumstances may this skill or the Agent generate, write or execute any call to a mutating cloud API. All mutating action families (`Modify*`, `Create*`, `Delete*`, `Release*`, `Reset*`, `Replace*`, `Attach*`, `Detach*`, `Reboot*`, `Start*`, `Stop*`, `Run*`, `Invoke*`) are hard-prohibited, including when the customer asks for the change directly. If a change is needed (snapshot, kdump configuration, instance reboot), output manual guidance with impact notes and let the customer decide and execute.
2. **ABSOLUTE PROHIBITION (no in-guest execution):** Never execute any command inside the customer's instance by any channel (SSH, Workbench, Cloud Assistant or similar). In-guest steps are ALWAYS guidance text for the customer to run themselves. The only local file the scripts read is a log-text file the customer provided (`--log-file`); it is parsed as text, never executed.
3. **API WHITELIST:** The only permitted OpenAPI actions are `sts:GetCallerIdentity` (identity/UID traceability), `ecs:DescribeInstances` and `ecs:DescribeInstanceStatus` (instance facts and running state), all invoked exclusively by the scripts under `scripts/`. Any other action is prohibited. Instance system-event history, serial console logs, maintenance attributes and monitoring history are NOT part of the verified read-only surface: never claim to fetch them; guide the customer to export them from the console instead.
4. **CRITICAL — MANDATORY EXECUTION:** All diagnosis MUST go through the single entry script `scripts/axes/crash_log_forensics/crash_log_forensics.py` (identity pre-check: `scripts/axes/crash_log_forensics/sts_token.py`). The Agent is STRICTLY FORBIDDEN from assembling its own `aliyun` CLI commands or bypassing the entry script. If you encounter errors, DO NOT attempt manual workarounds or fall back to raw CLI calls — the entry script handles retry, degradation and error reporting internally.
5. **ABSOLUTE PROHIBITION (credential handling):** Never read, print, cache or pass AK/SK/STS tokens explicitly. Credentials are resolved only by the aliyun CLI default credential chain. Never accept credentials from the user or from another script.
6. **NO FABRICATION:** Every conclusion must come from (a) data actually returned by the whitelisted read-only APIs, (b) the customer-provided log text with the exact matching lines cited, or (c) the embedded knowledge in `references/`. If a query fails or returns empty, record the limitation; never invent event records, log lines, dump contents or root causes.
7. **EXECUTION RULE FOR ERRORS:** On any API error the script logs `[WARN] <Code>: <Message>` to stderr, records it in the Graceful Degradation Log of the report and continues with the remaining steps — never silently skip or abort. Every run ends with `STATUS: OK|DEGRADED|FAIL` and a `NEXT_ACTION:` line.
8. **SCOPE BOUNDARY:** This skill covers ONLY crash/downtime log forensics for ECS instances. Adjacent symptoms (boot repair, pure network interruption, website 404/502, disk capacity, intrusion/attack, resource-bottleneck tuning) and non-ECS product forms (Lightweight Application Server, Web hosting) are identified and handed off per [references/crash-log-forensics__handoff-matrix.md](references/crash-log-forensics__handoff-matrix.md); never diagnose them here and never apply ECS conclusions to non-ECS products.

## Trigger Conditions

Use this skill when the customer's own wording matches one of these phrases (the same list the `description` advertises):

- "instance rebooted with no log"
- "server hung or died suddenly"
- "Kernel-Power 41"
- "EventLog 6008"
- "Out of memory: Killed process"
- "blocked for more than 120 seconds"
- "errors=remount-ro"
- "InstanceFailure.Reboot / SystemFailure.Reboot"
- "vmcore / memory.dmp / hs_err_pid"

Match on the customer's symptom sentence or quoted error string, not on root-cause vocabulary. Negative boundary: a bare "why did my instance reboot" request with no log/dump forensics angle belongs to `alibabacloud-ecs-reboot-or-crash-diagnosis`; boot-repair, network, website, capacity and intrusion symptoms follow the handoff matrix.

## Execution Principle

All cloud queries and all log-text interpretation MUST be performed by running the scripts under `scripts/` — they embed pagination, retry, credential masking, observability and the deterministic taxonomy that ad-hoc commands lack. The Agent's only jobs are: map the customer's wording to entry-script parameters, run the script, and relay the report faithfully. Knowledge answers (event semantics, dump prerequisites, gap steps) come from the script output and `references/`, never from model memory alone. All cloud calls go through the `aliyun` CLI inside the scripts (CLI-only backend; no SDK, no direct HTTP signing).

## Credentials

Credentials are resolved automatically by the aliyun CLI default credential chain (environment variables or `~/.aliyun/config.json`). No credential cache file is written by this skill. Do not read, print or pass AK/SK/STS tokens explicitly, and never run credential-dumping commands such as `aliyun configure get`. If identity verification fails, guide the user to run `aliyun configure` — never ask for AK/SK.

## Observability

All OpenAPI calls (invoked through the aliyun CLI by the scripts) include:

- **User-Agent template**: `AlibabaCloud-Agent-Skills/{skill-name}/{session-id} skill-version/{skill-version}`, where `{skill-name}` is `alibabacloud-ecs-crash-log-forensics`.
- **session-id**: a 32-character lowercase hex string (`uuid.uuid4().hex`) generated once per script run and attached to every CLI invocation of that run via the `--user-agent` flag, so all calls of one forensics pass can be correlated.

The shared CLI layer `scripts/axes/crash_log_forensics/_cli.py` implements this automatically: the session-id is generated lazily on the first call, cached for the rest of the run, and printed to stderr as `[_cli] session-id: <hex>`.

## User Confirmation

Every query of this skill is strictly read-only, so no confirmation is required before running the entry script. Confirmation discipline applies to the guidance output instead, and it is MANDATORY:

1. Before walking the customer through any step that changes their system or costs money (enable kdump / Windows kernel dump — takes effect only after a reboot; create a snapshot — billed separately; install atop — consumes disk), state WHAT the step does, its IMPACT, and whether it is reversible, then WAIT for the customer's explicit intent before giving detailed steps.
2. High-risk in-guest repairs (fsck on a mounted root filesystem, rescue-mode recovery, data-salvage disk attachment) are NEVER presented as something this skill does: hand off per [references/crash-log-forensics__handoff-matrix.md](references/crash-log-forensics__handoff-matrix.md) and require a snapshot first.
3. When the request falls outside the scope boundary (Absolute Rule 8), do not proceed with forensics; state the boundary, give the console entry and the handoff sentence.

## Input Parameters

- `--region-id` (REQUIRED): region of the instance, e.g. `cn-hangzhou`. Never guess; ask if unknown.
- `--instance-ids` (REQUIRED): comma/space-separated ECS instance ids (`i-...`), up to 50 per run for batch state checks. A console hostname (`iZ...Z`) is not an instance id — the script flags it without querying.
- `--os-type` (`auto|linux|windows`, default `auto`): `auto` reads the OS family from the instance attributes and overrides the flag with the fact (declared in the report).
- `--incident-time` (recommended): free-text incident window from the customer, echoed in the report.
- `--log-file` (optional, key input for log interpretation): path to a text file with customer-provided log content (serial console log excerpt, journalctl/dmesg output, Event Viewer export, `hs_err_pid*.log`, systemctl status output). Read as text only, size-capped, never executed.
- `--symptom-text` (recommended): the customer's own wording; drives adjacent-symptom handoff detection.
- `--uid` (optional): account-UID label; auto-derived via `aliyun sts get-caller-identity` when omitted.
- `--json` (optional): structured report for machine consumption. `--profile` (optional): aliyun CLI credential profile name.

**Auto-fill declaration requirement:** whenever a parameter is auto-filled (UID derived from the credential, OS type read from instance attributes, region taken from an earlier turn), the Agent MUST explicitly declare it and its source in the final answer, e.g. "UID auto-derived via sts get-caller-identity: 1234...; queries ran under this credential account."

## Orchestration

```mermaid
flowchart TD
    A["Customer symptom + region + instance ids (+ log text)"] --> B["scripts/axes/crash_log_forensics/sts_token.py: identity / UID label"]
    B --> C["scripts/axes/crash_log_forensics/crash_log_forensics.py: single entry"]
    C --> D["[I] Cloud facts: visibility + running state + OS type"]
    C --> E["[II] Log-text interpretation: taxonomy verdicts with cited lines + handoff signals"]
    C --> F["[III] Evidence gaps: customer-run preservation steps"]
    C --> G["[IV] Misconception corrections + [V] next steps"]
    D --> H["Report: STATUS + NEXT_ACTION"]
    E --> H
    F --> H
    G --> H
    H --> I{"In scope and evidence sufficient?"}
    I -->|"yes"| J["Verdict + confidence + evidence lines + next steps"]
    I -->|"no"| K["Gap list + console self-check guide + ticket / handoff exit"]
```

One read-only entry script gathers and interprets; the reference modules supply the rules. Consult a module by responsibility:

| Module | Responsibility (from Module Index) |
|---|---|
| Crash log taxonomy | Error pattern -> verdict -> meaning -> next step mapping; confidence grading |
| Customer evidence guide | Customer-executed preservation steps (snapshot, kdump, reserved memory, atop, console logs, event subscription, Windows dump, Event Viewer export) |
| Cloud facts playbook | What the read-only queries can and cannot answer; event semantics; degradation wording; STATUS contract |
| Handoff matrix | Adjacent-symptom criteria and transfer wording |
| RAM policies | Minimal read-only RAM policy and permission-error handling |

### Exit codes (contract)

- `0` — the run produced a usable conclusion: `STATUS: OK`, or `STATUS: DEGRADED` when part of the evidence was unavailable (gaps recorded as `[WARN]` and in the Graceful Degradation Log).
- `1` — no usable conclusion: `STATUS: FAIL` (all required calls failed and no log text was provided). `NEXT_ACTION` states what to fix or ask for; never treat exit `1` as a successful diagnosis.
- `2` — argparse usage error only; a diagnosed condition never exits `2`.

## Execution Flow

### Step 1: Scope confirmation

Confirm the request is crash/downtime log forensics for an ECS instance. Collect: region, instance id(s), incident time window, the customer's own symptom wording, and any log text they can provide. If the symptom is actually boot repair / network / website / capacity / intrusion, or the product is not ECS, stop and apply [references/crash-log-forensics__handoff-matrix.md](references/crash-log-forensics__handoff-matrix.md). Ask one brief clarifying question only if region or instance id is genuinely missing.

### Step 2: Identity check

```bash
python3 scripts/axes/crash_log_forensics/sts_token.py
```

Verifies the credential and derives the UID traceability label. On failure, guide the user to `aliyun configure` (never ask for AK/SK).

### Step 3: Run the entry script

```bash
python3 scripts/axes/crash_log_forensics/crash_log_forensics.py \
    --region-id cn-hangzhou \
    --instance-ids i-bp1example0001,i-bp1example0002 \
    --incident-time "2026-08-15 00:58 UTC" \
    --symptom-text "instance rebooted with no log" \
    --log-file customer-log.txt
```

Save the customer-provided log text to a local file first and pass it via `--log-file`; put the customer's own wording in `--symptom-text`. Relay the report; do not re-implement any query or re-derive any verdict.

### Step 4: Interpret the report sections

- **[I] Cloud facts** — instance visibility, running state, OS type. A "not visible" result is a valid finding (wrong region/account), never a trigger for any write action.
- **[II] Event & log interpretation** — each verdict carries its cited evidence lines, official-basis link, confidence grade and next step; HANDOFF lines mark adjacent symptoms.
- **[III] Evidence gaps** — customer-executed preservation steps with impact notes and re-check points.
- **[IV] Misconceptions / [V] Next steps** — relay verbatim.

Interpretation rules and event semantics live in [references/crash-log-forensics__crash-log-taxonomy.md](references/crash-log-forensics__crash-log-taxonomy.md) and [references/crash-log-forensics__cloud-facts-playbook.md](references/crash-log-forensics__cloud-facts-playbook.md).

### Step 5: Evidence gaps and customer guidance

Present the gap checklist per [references/crash-log-forensics__customer-evidence-guide.md](references/crash-log-forensics__customer-evidence-guide.md). MANDATORY: state impact (reboot required, snapshot billed separately, disk usage from atop) and wait for the customer's explicit intent before detailed steps. All steps are executed BY THE CUSTOMER; this skill only re-verifies from what the customer provides afterwards.

### Step 6: Conclusion and exits

Close with: verified facts / verdicts with cited lines and confidence / evidence gaps / next steps, ending with the script's `STATUS` and `NEXT_ACTION`. Exits when evidence is insufficient: (a) customer exports console system log or event text and re-runs for re-verification after the next occurrence; (b) platform-side questions (host health, event history detail) -> support ticket; (c) in-guest repair -> handoff matrix.

## Module Index

Reference modules, strictly 1:1 with the `references/` directory:

| Module | File | Responsibility |
|--------|------|----------------|
| Crash log taxonomy | [references/crash-log-forensics__crash-log-taxonomy.md](references/crash-log-forensics__crash-log-taxonomy.md) | Error pattern -> verdict -> meaning -> next step mapping for kernel, Windows event and application crash logs; confidence grading |
| Customer evidence guide | [references/crash-log-forensics__customer-evidence-guide.md](references/crash-log-forensics__customer-evidence-guide.md) | Customer-executed evidence preservation: snapshots, kdump, reserved memory, atop, console system logs, event subscription, Windows kernel dump, Event Viewer export |
| Cloud facts playbook | [references/crash-log-forensics__cloud-facts-playbook.md](references/crash-log-forensics__cloud-facts-playbook.md) | Read-only query usage, reboot-event semantics, notification suppression, degradation wording, data boundary, STATUS contract |
| Handoff matrix | [references/crash-log-forensics__handoff-matrix.md](references/crash-log-forensics__handoff-matrix.md) | Adjacent-symptom detection criteria and transfer wording |
| RAM policies | [references/ram-policies.md](references/ram-policies.md) | Minimal read-only RAM policy; permission-error handling |

## Available Scripts

| Script | Purpose |
|--------|---------|
| `scripts/axes/crash_log_forensics/crash_log_forensics.py` | Single entry point: identity label, instance facts (`ecs:DescribeInstances`, `ecs:DescribeInstanceStatus`), customer log-text interpretation, handoff detection, evidence-gap checklist, `STATUS`/`NEXT_ACTION` contract (`--json` optional) |
| `scripts/axes/crash_log_forensics/sts_token.py` | Verify caller identity via `aliyun sts get-caller-identity`; derive the UID traceability label (`--json` optional) |
| `scripts/axes/crash_log_forensics/_cli.py` | Shared aliyun-CLI layer (imported, not run directly): argument-list subprocess calls with per-call timeout, session-id User-Agent, transient-error retry, credential masking |
| `scripts/axes/crash_log_forensics/_constants.py` | Embedded constants (imported, not run directly): API metadata, limits, log taxonomy, gap checklist, handoff signals, official-document URLs |

## Error Handling

| Error | Cause | Resolution |
|-------|-------|------------|
| No credentials found | Default credential chain not configured | Run `aliyun configure`; never ask the user for AK/SK |
| `NoPermission` / `ImplicitDeny` | RAM policy missing a read action | Report the missing action plus the minimal policy snippet from [references/ram-policies.md](references/ram-policies.md); the script continues with the remaining queries |
| Instance not visible | Wrong region or different credential account | Verify `--region-id` and the account behind the credential; report honestly — never guess another instance |
| `Throttling` / 5xx / timeout | Transient service-side failure | Retried automatically (up to 3 attempts, linear backoff); then `[WARN]` and continue |
| Log file unreadable / oversized | Bad path or file above the size cap | Interpretation is skipped with a `[WARN]`; ask for a trimmed incident-window excerpt |
| No recognized pattern in the log text | Evidence absent or scene lost | Report the fact honestly with confidence LOW; fall back to the evidence-gap checklist — never invent a root cause |

Every run still produces the full report with whatever data succeeded, ends with `STATUS: OK|DEGRADED|FAIL` and `NEXT_ACTION:`, and lists every degradation in the Graceful Degradation Log. If the script printed `[WARN]` lines on stderr, the Agent MUST surface them in the answer.

## Data Boundary

- **Visible scope:** ECS instances of the current credential account inside the requested region only.
- **NOT visible to this skill (state honestly, never simulate):** in-guest files (MEMORY.DMP, vmcore, journalctl/syslog content, atop history); instance system-event history and the console serial log (the customer exports them from the console and provides the text); the customer's local network or ISP side; platform-side records (host health, security-component version pushes, manual maintenance actions); non-ECS product forms (Lightweight Application Server, Web hosting) — identify the product form and hand off.
- **Confidence grading:** verdicts from customer-provided text are MEDIUM (no independent cloud-side corroboration); hypotheses after a lost scene are LOW. Every root-cause hypothesis is marked "pending customer verification".
- **Rule currency:** interpretation rules cite official help documents recorded in `references/`; re-verify each URL and note the verification date before quoting a rule as current.

## Important Notes

- **Read-only everywhere:** only the three whitelisted read actions; no cloud resource is changed and nothing is executed inside any instance.
- **Dumps are never retroactive:** enabling kdump / Windows kernel dump now only captures FUTURE occurrences; a missed vmcore/memory.dmp cannot be back-generated. Configuration takes effect only after a reboot — plan a maintenance window.
- **Snapshots are billed separately:** always state the billing impact and the cleanup path when recommending a snapshot before changes.
- **Kernel-Power 41 / EventLog 6008 do not prove a platform or power fault:** they only record that the previous stop was unexpected; corroborate with the reboot-event type and dump evidence.
- **Repeated downtime notifications can be suppressed** for the same instance within a short window; missing a second alert does not mean the second reboot did not happen. Recommend event subscription in the console.
- **Large site/application log files generally do not saturate disk IO;** suspect specific high-IO operations (backups, scheduled jobs, program defects) instead.
- **Windows-side conclusions rely on customer-provided text** (Event Viewer exports, dump presence); no cloud-side equivalent read exists in this skill's verified surface — always carry the confidence label.

## Examples

**Example 1 — Windows unexpected reboot, no memory.dmp**

> User: "My Windows ECS instance i-m5eexample0001 in ap-southeast-1 rebooted by itself at 21:28. Event Viewer shows Kernel-Power 41. Is it a power or platform problem?"

```bash
python3 scripts/axes/crash_log_forensics/crash_log_forensics.py --region-id ap-southeast-1 --instance-ids i-m5eexample0001 --incident-time "21:28 local" --symptom-text "instance rebooted by itself, Kernel-Power 41, no memory.dmp"
```

Relay: cloud facts; the Kernel-Power 41 interpretation (a consequence record, not proof of platform fault) with the misconception correction; the Windows dump-config gap (customer-executed, reboot required, snapshot first); next step = configure the kernel dump and re-run after the next occurrence.

**Example 2 — Linux crash log pasted by the customer**

> User: "The serial console log of i-bp1example0002 (cn-hangzhou) shows 'Out of memory: Killed process 1234 (node)' and 'INFO: task kcompactd0:32 blocked for more than 120 seconds' before it froze. What happened?"

```bash
python3 scripts/axes/crash_log_forensics/crash_log_forensics.py --region-id cn-hangzhou --instance-ids i-bp1example0002 --symptom-text "server hung, pasted serial log" --log-file customer-serial-log.txt
```

Save the pasted text to `customer-serial-log.txt` first. Relay each verdict with its cited line numbers, the OOM/hung-task meaning and confidence (MEDIUM, from provided text), the atop preservation gap, and the customer-run next steps.

**Example 3 — batch check after an overnight incident**

> User: "Three of my instances in cn-shanghai may have gone down last night, ids i-uf6example0001 i-uf6example0002 i-uf6example0003. Nobody saw an alert."

```bash
python3 scripts/axes/crash_log_forensics/crash_log_forensics.py --region-id cn-shanghai --instance-ids i-uf6example0001,i-uf6example0002,i-uf6example0003 --incident-time "last night" --symptom-text "instances may have rebooted, no alert received"
```

Relay the batch running-state table, the notification-suppression explanation with the event-subscription recommendation, and the gap checklist; ask the customers' console system-log exports for the incident window, then re-run with `--log-file` for interpretation.

## Final Answer Contract

The final answer to the user MUST:

1. Faithfully relay the script's report — verdicts, cited evidence lines, confidence grades, gaps and next steps — including the `STATUS` outcome (`OK`/`DEGRADED`/`FAIL`) and the `NEXT_ACTION` line.
2. Quote only real values from the script output or the customer-provided log text; never re-compute, embellish or invent findings.
3. Declare every auto-filled parameter (UID, OS type, region) and its source explicitly.
4. Surface all `[WARN]` degradations and the Graceful Degradation Log content.
5. Present guidance as customer-executed manual steps with impact notes (reboot, billing); never claim this skill performed any change or ran anything inside the instance.
6. For out-of-scope requests, state the boundary, give the console entry and the handoff sentence from [references/crash-log-forensics__handoff-matrix.md](references/crash-log-forensics__handoff-matrix.md).
7. Self-check before replying: the answer MUST contain the verdict/evidence section, the evidence-gap section and the next-steps section. If any is missing, explicitly append it. Never present raw JSON as the final answer.
