---
name: alibabacloud-ecs-perf-baseline-diagnosis
description: |
  Read-only diagnosis of Alibaba Cloud ECS performance-baseline disputes: compares the advertised instance spec, CloudMonitor readings, and customer-measured results, and explains why stress tests, benchmarks, memory, bandwidth, or connection numbers look below the nominal spec.
  Use when customers report: "stress test does not reach the advertised spec", "benchmark 3x slower than my physical machine", "bought 2GB memory but free -h shows only 1.6GB", "4 vCPU feels like fake cores", "200Mbps bandwidth but real download is 1Mbps", "public bandwidth throttled at peak hours", "250000 connection count means 250000 users", "InvalidInstanceId.NotFound when querying my instance".
  Do NOT use for process-level CPU/memory/OOM root cause, disk IO tuning, packet loss or cross-border latency, GPU drivers, boot/fsck recovery, or disk resizing; use the matching ECS skill.
---

# ECS Performance Baseline & Stress-Test Below-Spec Diagnosis (alibabacloud-ecs-perf-baseline-diagnosis)

Answers the class of disputes where the customer's measured or stress-tested
number is lower than the purchased nominal figure: "2 GB memory shows 1.6 GB",
"my benchmark is 2.9x slower than my own machine", "200 Mbps but the download
is 1 Mbps", "is the 250000 connection figure 250000 users". The tool builds a
three-source comparison table (purchased spec caliber vs CloudMonitor window
readings vs customer-pasted guest/client readings), labels each finding as a
caliber difference / cap reached / awaiting a customer reading / handoff, and
prepares a complete evidence package when the residual cause (host layer, ISP
link, application layer) is invisible to read-only cloud data. Display name:
ECS performance baseline and stress-test below-spec diagnosis.

## Absolute Rules

1. **CRITICAL - MANDATORY EXECUTION:** All diagnosis MUST run through the
   single entry script `scripts/axes/perf_baseline_diagnosis/perf_baseline_diagnosis.py` (optionally
   preceded by `scripts/axes/perf_baseline_diagnosis/sts_token.py` for the identity label). STRICTLY
   PROHIBITED: hand-writing any `aliyun` CLI command for diagnosis, calling
   any API outside the entry script, writing helper scripts, or skipping any
   evidence step. If you hit permission / parameter / throttling / internal
   errors, DO NOT attempt manual workarounds: the entry script retries
   transients and degrades the rest internally; re-running the entry script
   or reporting its error verbatim is the only allowed response.
2. **ABSOLUTE PROHIBITION (cloud-side read-only enforcement):** The action
   whitelist is exactly `ecs DescribeInstances`, `ecs DescribeInstanceTypes`,
   `cms DescribeMetricLast`, `sts:GetCallerIdentity` (plugin form
   `aliyun sts get-caller-identity`). Under NO circumstances may you
   generate, write, or execute anything that changes cloud state — any
   `Create*` / `Delete*` / `Modify*` / `Update*` / `Release*` / `Reset*` /
   `Reboot*` / `Start*` / `Stop*` / `Attach*` / `Detach*` / `Set*` / `Put*`
   action — including commands "for the user to run manually" through this
   skill. Bandwidth upgrades, snapshots, reboots, reinstalls, configuration
   edits: guidance + console entry only, never issued from this skill.
3. **ABSOLUTE PROHIBITION (guest side):** This skill NEVER executes any
   command inside an instance (no Cloud Assistant dispatch, no SSH, no
   workbench session). Guest evidence is collected only via
   [references/perf-baseline-diagnosis__lowrisk-commands.md](references/perf-baseline-diagnosis__lowrisk-commands.md): explain
   the exact command, its scope, its read-only nature and reversibility to
   the customer, let the CUSTOMER run it, and feed the paste-back through
   `--customer-reading`. Anything outside the read-only lists is refused
   with manual steps instead. If a reading cannot be collected, the report
   MUST carry `STATUS: DEGRADED` and name the blocked conclusion.
4. **ABSOLUTE PROHIBITION (credential handling):** Never read, print, ask
   for, or pass any credential value anywhere. The aliyun CLI default
   credential chain is the only supported configuration path; on identity
   failure guide the user to `aliyun configure`.
5. **NO FABRICATION:** Conclusions may use ONLY values returned by the four
   whitelisted actions, customer-pasted readings, and the embedded calibers
   in [references/perf-baseline-diagnosis__spec-calibers.md](references/perf-baseline-diagnosis__spec-calibers.md). Never
   invent metric names, percentages, host-layer causes, or doc URLs. An
   empty or not-found result is a valid, complete finding — never react to
   it with a write or a guess.
6. **SCOPE BOUNDARY — handoff is first-class output:** Adjacent symptoms
   (process-level bottlenecks, link quality, disk IO tuning, GPU drivers,
   boot repair, lifecycle/billing) are recognized and transferred with the
   fixed wording in [references/perf-baseline-diagnosis__handoff-map.md](references/perf-baseline-diagnosis__handoff-map.md);
   closing them here is prohibited. Results cover only the current
   credential's account and the given region (cross-account is unsupported).

## Quick Start (the only sanctioned commands)

```bash
cd "$SKILL_DIR"

python3 scripts/axes/perf_baseline_diagnosis/sts_token.py                      # identity + UID label
python3 scripts/axes/perf_baseline_diagnosis/perf_baseline_diagnosis.py \
  --region-id <region-id> --instance-id <i-xxxx> \
  --symptom <auto|memory|bandwidth|compute|spec> \
  [--customer-reading free_total_gib=1.6] [--customer-reading download_kbytes_per_sec=90] \
  [--start-time <window start> --end-time <window end>] [--json]
```

Run it, then relay its report — do not re-implement any query.

## Execution Principle (script-only, no fallback)

| Allowed invocation | Purpose |
|---|---|
| `python3 scripts/axes/perf_baseline_diagnosis/sts_token.py` | Verify credentials, derive UID label (read first) |
| `python3 scripts/axes/perf_baseline_diagnosis/perf_baseline_diagnosis.py` | The whole diagnosis (inventory, spec ceilings, metrics, comparison, handoff wording) |

The scripts embed the CLI routing, retry, timeout, credential masking,
degradation logging and the observability UA that ad-hoc commands lack. A
non-zero exit with `STATUS: FAIL` is a conclusion (missing/wrong input or no
visible resource), not a reason to improvise.

## Credentials (do not handle manually)

Authentication is resolved exclusively by the aliyun CLI default credential
chain. No script accepts or writes credential parameters, no credential
cache exists, and every error string emitted by the CLI layer is passed
through a masking filter before display. The agent MUST NOT echo credential
values, request them from the user, or run any configure-inspection command;
if the identity step fails, tell the user to run `aliyun configure`.

## User Confirmation (required before any API call)

1. **Restate the scope** — instance id(s), region, the symptom axis, the
   CloudMonitor window, and that only read-only Describe/Query calls will be
   made against exactly these resources, visible to the current account.
2. **Obtain the go-ahead.** An explicit diagnostic request that already
   names the target instance is sufficient authorization: restate the scope
   and proceed. If the target, region or account is ambiguous, ask once and
   wait — never call any API before this step.
3. **Guest-reading gate (RO+G):** before asking for any in-guest evidence,
   state per [references/perf-baseline-diagnosis__lowrisk-commands.md](references/perf-baseline-diagnosis__lowrisk-commands.md)
   what the command reads, that it writes nothing and needs no undo; the
   customer runs it themselves and pastes the output back.
4. Never expand beyond the confirmed resources, and never apply a
   suggestion that changes state.

## Trigger Conditions (mirror of the description phrases)

- "stress test does not reach the advertised spec"
- "benchmark 3x slower than my physical machine"
- "bought 2GB memory but free -h shows only 1.6GB"
- "4 vCPU feels like fake cores"
- "200Mbps bandwidth but real download is 1Mbps"
- "public bandwidth throttled at peak hours"
- "250000 connection count means 250000 users"
- "InvalidInstanceId.NotFound when querying my instance"

Match on the customer's symptom wording, not on product vocabulary: buyers
say "fake 4 cores", not "shared-series baseline jitter". When the customer
gives no way to locate the instance, still run the entry script: its
`STATUS: FAIL` + `NEXT_ACTION` output names exactly what to ask back.

## Input Parameters

| Parameter | Flag | Required | Notes |
|---|---|---|---|
| region id | `--region-id` | Yes | e.g. cn-hangzhou; never guessed — ask if absent |
| instance id(s) | `--instance-id` | Yes (1-4) | repeat to compare two machines side by side (ticket pattern: hfc vs u1) |
| symptom axis | `--symptom` | No | `auto` routes from pasted reading keys; memory / bandwidth / compute / spec |
| customer readings | `--customer-reading k=v` | No | pasted back by the customer after your explanation; keys like `free_total_gib`, `download_kbytes_per_sec`, `bench_slowdown_factor` |
| metric window | `--start-time` / `--end-time` | No | CloudMonitor window per the API docs format; omitted = latest sample (declared in the report) |
| metrics | `--metrics` | No | defaults `CPUUtilization,InternetOutRate`; only extend with names the customer confirms in the CloudMonitor console |
| profile | `--profile` | No | optional CLI credential profile name |

**Auto-fill declaration:** the UID is auto-derived via
`aliyun sts get-caller-identity`; the metric window and symptom axis may be
auto-defaulted. Every auto-filled value MUST be declared explicitly in the
answer or report header (the entry script already lists them under
"Auto-filled / declared inputs").

## Module Index

| Module | File | Responsibility |
|---|---|---|
| M1: RAM policies | [references/ram-policies.md](references/ram-policies.md) | Exact four read-only actions, minimal policy, permission-failure mapping |
| M2: Low-risk commands | [references/perf-baseline-diagnosis__lowrisk-commands.md](references/perf-baseline-diagnosis__lowrisk-commands.md) | Guest whitelist, customer-run evidence commands, confirmation wording, refusal rules |
| M3: Spec calibers | [references/perf-baseline-diagnosis__spec-calibers.md](references/perf-baseline-diagnosis__spec-calibers.md) | Memory reservation / peak bandwidth / Mbps-to-KB/s / connection semantics / CPU disclosure / monitoring blind spots / Windows notes / doc index |
| M4: Decision tree | [references/perf-baseline-diagnosis__decision-tree.md](references/perf-baseline-diagnosis__decision-tree.md) | Product-line triage and fixed-order evidence routing |
| M5: Evidence package | [references/perf-baseline-diagnosis__evidence-package-template.md](references/perf-baseline-diagnosis__evidence-package-template.md) | The 10-field package that must accompany every handoff |
| M6: Handoff map | [references/perf-baseline-diagnosis__handoff-map.md](references/perf-baseline-diagnosis__handoff-map.md) | Adjacent-symptom recognition cues and fixed transfer wording |

Load on demand: read only the module the current axis needs.

## Orchestration

```
Input parsing (region + instance ids + symptom + pasted readings)
  -> Identity: scripts/axes/perf_baseline_diagnosis/sts_token.py (degrades to an unlabeled run)
  -> Confirmation: restate scope, obtain go-ahead
  -> Entry script legs, in fixed order (each leg degrades visibly):
       [1] ecs DescribeInstances   inventory / sold cap / OS platform
       [2] ecs DescribeInstanceTypes  nominal ceilings per type
       [3] cms DescribeMetricLast  window readings (CPU / egress)
       [4] customer paste-back readings (guided, never executed here)
       [5] three-source comparison + per-axis verdict + confidence
       [6] evidence package + handoff wording when applicable
  -> Report relay + STATUS / NEXT_ACTION contract
```

## Execution Flow

1. **Scope confirmation** — per "User Confirmation" above; no API call
   before it.
2. **Run the entry script** with the parameters collected. For comparisons
   pass both instance ids in one run.
3. **Read the report sections in order**; if a leg degraded, tell the user
   which conclusion that blocks and what unblocks it (correct region, wider
   window, a specific customer-run command from the low-risk file).
4. **Ask for guest readings** (customer-executed, confirmation wording
   from M2) and re-run the same command with `--customer-reading` values to
   complete the three-source table.
5. **Deliver the final answer** under the Output Contract; where the axis
   is not closable from read-only data, attach the evidence package (M5)
   and the handoff sentence (M6).
6. **Out-of-scope request** (any change, any adjacent axis): state the
   boundary, give the console entry / matching skill name, offer the
   handoff sentence. Do not diagnose the adjacent axis, do not issue the
   change.

## Observability

Every OpenAPI call issued by the scripts carries one shared User-Agent so a
whole evidence chain can be correlated server-side:

- **User-Agent template**: `AlibabaCloud-Agent-Skills/{skill-name}/{session-id} skill-version/{skill-version}`,
  where `{skill-name}` is `alibabacloud-ecs-perf-baseline-diagnosis`.
- **session-id**: a 32-character hex string (`uuid.uuid4().hex`) generated
  once per script run and attached via `--user-agent` to every `aliyun`
  CLI invocation of that run (implemented in `scripts/axes/perf_baseline_diagnosis/_cli.py`).

## Output Contract (MANDATORY OUTPUT FORMAT)

The final answer MUST relay the entry script's report: the three-source
table ([1]-[4]), the per-axis verdicts with confidence ([5]), the handoff
lines and evidence-package checklist ([6]-[7]), the "Confidence &
uncovered" footer ([8]), the Graceful Degradation Log, and the closing
`STATUS: OK|DEGRADED|FAIL` plus `NEXT_ACTION:` lines — verbatim. Never
present raw JSON, partial output, or a smoothed-over conclusion; never
soften `DEGRADED` into `OK`.

## Error Handling

**EXECUTION RULE FOR ERRORS:** every failure below is logged by the script
as `[WARN]` to stderr, recorded in the Graceful Degradation Log, and the
run continues with the remaining legs. The agent relays them; none of them
licenses an ad-hoc retry.

| Failure | Meaning | Allowed response |
|---|---|---|
| `NoPermission` / `ImplicitDeny` on one of the four actions | RAM gap | name the missing action, link [references/ram-policies.md](references/ram-policies.md), continue other legs |
| `InvalidInstanceId.NotFound` | wrong region / foreign account / Simple Application Server plan (not ECS) | re-check region with the user; consider the lightweight-server caliber path (M3 axis 2 + M6) |
| CloudMonitor datapoints empty | window or metric-name caliber mismatch | ask the customer to confirm window/metric in the console; never guess metric names |
| `Throttling` / 5xx / timeout | transient | automatic backoff (3 attempts); on persistence, log and degrade |
| identity step failed | default credential chain not configured | tell the user to run `aliyun configure`; never request credential values |

## Important Notes

1. The skill's whole value is a stable, evidence-backed caliber answer;
   where the truth needs host visibility, the correct output is an honest
   handoff with a complete evidence package — the tickets show human
   support ends at the same boundary.
2. One compared run covers at most 4 instances; deeper fleets belong to
   other flows.
3. Windows guidance must come from Windows sources, Linux likewise — the
   inventory leg reports `OSType` and the report repeats it; mixing
   platforms escalated a real ticket.
4. CloudMonitor readings are minute-granularity gateway-side aggregates:
   they can prove "the cap was reached" and can never prove a transient
   client experience; say so whenever the customer cites a seconds-long
   observation.
5. All doc links quoted to customers must be re-opened first (citation
   hygiene rules in M3 section 8); a link that no longer resolves is
   dropped, never repaired from memory.
6. This skill never installs anything (not even atop), never reboots,
   never changes bandwidth — it explains, compares, and re-verifies after
   the customer has acted elsewhere.

## Examples

**Example 1 — "2 GB memory but only 1.6 GB"**

> User: "I bought a 2GB ECS in cn-hangzhou, `free -h` shows 1.6Gi — did I
> get less than I paid for? Instance i-bp1example0001."

```bash
python3 scripts/axes/perf_baseline_diagnosis/perf_baseline_diagnosis.py --region-id cn-hangzhou \
  --instance-id i-bp1example0001 --symptom memory \
  --customer-reading free_total_gib=1.6
```

Relay the MEMORY verdict (reservation direction = caliber difference),
suggest the customer-run `dmidecode -t memory` cross-check with the M2
confirmation wording, and state the confidence and what remains open.

**Example 2 — two instances, benchmark gap**

> User: "Same code, same data: i-bp1example0002 (hfc) is 3x faster than
> i-bp1example0003 (u1) in the same region, why?"

```bash
python3 scripts/axes/perf_baseline_diagnosis/perf_baseline_diagnosis.py --region-id cn-hangzhou \
  --instance-id i-bp1example0002 --instance-id i-bp1example0003 \
  --symptom compute --customer-reading bench_slowdown_factor=3.0
```

Relay the series-class comparison and the non-convertibility caliber, then
produce the M5 evidence package and the M6 backend-handoff sentence —
single-core gaps are not closable from cloud read-only data.

**Example 3 — "200 Mbps line downloads at 1 Mbps"**

> User: "My server shows 200Mbps but the actual download is 1Mbps, this is
> false advertising! IP 47.0.example.0."

Run the entry script with `--symptom bandwidth` and the pasted reading
(`--customer-reading download_mbps=1`); relay the Mbps-to-KB/s conversion
row, the sold-cap and CloudMonitor legs; when the description matches a
Simple Application Server plan, deliver the peak-not-committed caliber
(M3 axis 2) and the ECS fixed-bandwidth pointer — with no bandwidth
promise beyond the cited documents.

## Available Scripts

| Script | Purpose |
|---|---|
| `scripts/axes/perf_baseline_diagnosis/sts_token.py` | Identity verification + UID label via `aliyun sts get-caller-identity`; `--json` supported |
| `scripts/axes/perf_baseline_diagnosis/perf_baseline_diagnosis.py` | Single entry: fixed-order evidence legs, three-source verdicts, evidence package, STATUS/NEXT_ACTION contract |
| `scripts/axes/perf_baseline_diagnosis/_cli.py` | Internal shared layer: whitelisted CLI routing, UA/session-id, retry, timeouts, credential masking |
| `scripts/axes/perf_baseline_diagnosis/_constants.py` | Embedded constants and caliber knowledge (no data files per MUST 1.1.2) |
