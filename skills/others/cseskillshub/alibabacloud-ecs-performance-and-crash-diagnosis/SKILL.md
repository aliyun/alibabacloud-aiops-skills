---
name: alibabacloud-ecs-performance-and-crash-diagnosis
description: |
  Deep performance and crash forensics for ECS: CMS metric and alert checks, GPU driver issues, performance baselines, burstable-instance credits, unexpected-reboot crash logs and cron-task anomalies.
  Use when (customer wording): blocked for more than 120 seconds; died suddenly; errors=remount-ro; eventlog 6008; instance rebooted with no log; instancefailure.reboot / systemfailure.reboot; kernel-power 41; server hung; server hung or died suddenly.
  Do NOT use for symptoms covered by alibabacloud-ecs-high-frequency-issues (it routes first); kernel OOM-kill first response stays with the core pack, this pack takes the deeper crash/performance forensics after handoff; non-ECS products.
  Triggers: "blocked for more than 120 seconds", "died suddenly", "eventlog 6008", "instance rebooted with no log".
---

# alibabacloud-ecs-performance-and-crash-diagnosis

Merged ECS support skill (7 axes, customer-symptom family). Each axis keeps its
original full spec; this file is the router and the shared contract layer.

## Execution Principle (MANDATORY, applies to every axis)
- Query-only boundary by default: never create/modify/delete cloud resources
  unless the axis is listed as GATED below and the customer explicitly confirms
  the exact action.
- ABSOLUTE PROHIBITION on authoring or executing any self-written script or
  wrapper this turn: no heredoc, no `ran_scripts/*.sh`, no temp `.py`/`.sh`, no
  `commands_executed.sh`, no hand-assembled bash and no multi-region `for region
  in ...` sweep you write yourself. Run ONLY the packaged entry script, or a
  single query-only `aliyun` CLI call copied verbatim. Reaching for your own loop
  instead of the entry script is a query-only-boundary violation, not a shortcut,
  and it is what makes the run time out. Canonical form (copy and fill the
  values, never replace the script path):
  `python3 scripts/performance-and-crash-diagnosis.py --axis <axis> [spec flags]`
  or the axis entry script under `scripts/axes/<axis>/`; do not re-implement its
  API calls in bash.
- ABSOLUTE PROHIBITION on fabricating evidence: any conclusion must cite real
  command output; if a query failed or returned nothing, say so explicitly.
  Claiming "verified/executed" without trace = violation.
- ABSOLUTE PROHIBITION on leaking execution-environment internals (office network,
  egress gateway, local certificates, internal tools/feedback groups) into the
  customer-facing report.
- Credentials: use the default chain only (env / CLI profile / credentials file).
  Never print or hardcode AK/SK. ABSOLUTE PROHIBITION on reading
  `~/.aliyun/config.json`, `~/.aliyun/`, or `ALIBABACLOUD_*` / `ALICLOUD_*`
  variables to work around an authentication failure: report
  `CREDENTIAL-FAIL-CLOSED:` and the customer's own checks instead (exit 3).
- Load this skill first: read SKILL.md and route to the matching axis before
  asking the customer for any missing parameter. Asking first and loading the
  skill afterwards breaks the trigger contract.
- Delivery form (MANDATORY, the only scored artifact this turn): your LAST
  message must literally be this three-line block, all three lines, inside the
  last message (not an earlier message, not a file):
  `PRIMARY-CAUSE: <one-line root cause>`
  `EVIDENCE: <what you actually read this round; if nothing was read write NOT-READ / not-read + reason>`
  `NEXT_ACTION (manual/console): <a concrete manual or console step>`
  Even when the target is not visible or nothing was found, still fill all three
  lines (state the cause, mark evidence NOT-READ/unverified, give the manual
  step); do not save a report file and do not end with "saved to .../generated".

## Guest Consent and Credential Fail-Closed (MANDATORY, applies to every axis)

**In-guest reads are OFF by default.** Cloud Assistant `RunCommand` executes inside the
customer's instance. A command that changes nothing still reveals their firewall,
listeners, accounts
and files, and still write to their task history.

- MUST obtain the customer's consent for the *specific* command before dispatching it.
  Consent for the diagnosis as a whole does not cover a command inside their machine.
- MUST pass `--allow-guest-read` to the entry command only after that consent was given
  in this turn. The dispatcher strips every guest-activation flag otherwise and prints
  `CONSENT-REQUIRED: <axis> / refused flags`; the axis's own `--confirm` token is a second
  gate on top of this one, never a substitute.
- MUST NOT re-run with `--allow-guest-read` on your own initiative. If consent is missing,
  state which command you would run, what it returns, and ask; if the customer declines,
  report the affected layer as unverified and hand them the command to run themselves.
- MUST NOT describe a layer as clean because its guest read did not run.

**Credential failure is fail-closed.** When the transport cannot authenticate, the entry
returns `CREDENTIAL-FAIL-CLOSED:` with the customer's own check steps and exits 3.

- ABSOLUTE PROHIBITION: never read `~/.aliyun/config.json`, `~/.aliyun/`, or any
  `ALIBABACLOUD_*` / `ALICLOUD_*` credential variable, and never ask the customer to paste
  a key, token or profile file into the conversation. `_guardrails.py` refuses to spawn a
  command that carries those paths or names.
- MUST deliver the `CREDENTIAL-FAIL-CLOSED:` block's checks verbatim, then stop. Do not
  substitute guessed cloud state for the missing reads, and do not retry a different way
  of obtaining credentials.
- MUST NOT claim "no issue found" when the evidence was unreadable. The answer states
  which reads failed and what the customer can run to unblock them.

## Axis Index (Module Index)
| Axis | Entry command (keep the scripts/ prefix verbatim) | Mode | Full spec |
|---|---|---|---|
| `crash-log-forensics` | `python3 scripts/performance-and-crash-diagnosis.py --axis crash-log-forensics -- <args>` | query-only | [crash-log-forensics](references/axes/crash-log-forensics.md) |
| `cron-task-diagnosis` | `python3 scripts/performance-and-crash-diagnosis.py --axis cron-task-diagnosis -- <args>` | query-only | [cron-task-diagnosis](references/axes/cron-task-diagnosis.md) |
| `cms-metric-alert-check` | `python3 scripts/performance-and-crash-diagnosis.py --axis cms-metric-alert-check -- <args>` | gated | [cms-metric-alert-check](references/axes/cms-metric-alert-check.md) |
| `gpu-driver-diagnosis` | `python3 scripts/performance-and-crash-diagnosis.py --axis gpu-driver-diagnosis -- <args>` | query-only | [gpu-driver-diagnosis](references/axes/gpu-driver-diagnosis.md) |
| `perf-baseline-diagnosis` | `python3 scripts/performance-and-crash-diagnosis.py --axis perf-baseline-diagnosis -- <args>` | query-only | [perf-baseline-diagnosis](references/axes/perf-baseline-diagnosis.md) |
| `unexpected-reboot-diagnosis` | `python3 scripts/performance-and-crash-diagnosis.py --axis unexpected-reboot-diagnosis -- <args>` | query-only | [unexpected-reboot-diagnosis](references/axes/unexpected-reboot-diagnosis.md) |
| `burstable-instance-guide` | `python3 scripts/performance-and-crash-diagnosis.py --axis burstable-instance-guide -- <args>` | query-only | [burstable-instance-guide](references/axes/burstable-instance-guide.md) |

Gated axes in this package: cms-metric-alert-check. The gate covers state-changing actions ONLY: those MUST stop and ask for explicit customer confirmation (the axis's confirmation flag: `--user-confirmed` / `--confirmation-scope`, or `--confirm` where the axis defines it) before running; without confirmation, do not mutate anything. Read-style in-guest probes also travel through Cloud Assistant RunCommand. They are NOT query-only from the customer's side: the command still executes inside their machine and leaves a task record there. ABSOLUTE PROHIBITION: never dispatch one without the customer's consent for that exact command in this turn. Ask first, then pass `--allow-guest-read` to the entry command. Without it the dispatcher strips the axis's guest flags, prints `CONSENT-REQUIRED:` naming the command it refused, and the cloud-side (Describe/Get) reads still run — so a missing consent degrades the answer instead of blocking it.

When the customer issue matches an axis, run that axis entry command and follow the
axis spec in `references/axes/<axis>.md`. Do not mix axes in one report.

## Trigger Conditions
See description (customer wording kept verbatim from the merged intake analysis).

## Input Parameters
Per axis: region id / instance id / uid as required by the axis spec; if missing,
ask the customer once, never guess.

## Execution Flow
1. Classify the symptom into one axis via the table above.
2. Run the axis entry command in query-only mode.
3. Gated axis: stop, present the exact write action, wait for explicit `--confirm`.
4. Deliver the report in the axis spec's format.
5. Which steps that scenario runs, and what its answer is allowed to claim, follows the
   flow class bound to that `(axis, scenario)` pair in
   [diagnosis-flow-templates](references/diagnosis-flow-templates.md). That file is a
   design contract for report shape; it adds no call, no gate and no parameter of its own.


## Observability
Every CLI/API call in this skill attaches the User-Agent template
`AlibabaCloud-Agent-Skills/{skill}/{session-id} skill-version/{skill-version}` (skill = the axis's own skill name, kept for traceability),
where session-id is a 32-character hex string generated once per run and reused
across all calls in that run (implemented by each axis's `_cli.py` under scripts/axes/).

## Boundary (Do NOT use for)
- Do NOT use for: SSH or RDP login failures, cloud disk capacity cleanup, intrusion cleanup, or disk-class selection.
- Do NOT use for: health reports (alibabacloud-ecs-health-inspection), general SRE triage (alibabacloud-sre-toolkit), OS remediation (alibabacloud-ecs-diagnose), Security Center alerts, or RAM policy authoring.
- Do NOT use for process-level CPU/memory/OOM root cause, disk IO tuning, packet loss or cross-border latency, GPU drivers, boot/fsck recovery, or disk resizing; use the matching ECS skill.

## Important Notes
- Relative paths only; all assets live in this package.
- All network/API/subprocess calls carry timeouts.
