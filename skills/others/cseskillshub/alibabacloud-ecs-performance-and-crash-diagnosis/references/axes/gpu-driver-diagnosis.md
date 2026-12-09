---
name: alibabacloud-ecs-gpu-driver-diagnosis
description: |
  Read-only diagnosis and guidance for Alibaba Cloud ECS GPU instances: NVIDIA driver missing or nvidia-smi errors, CPU-to-GPU change support, GPU types out of stock or invisible in console, GPU spec lookup (model, memory, NVLink/PCIe bandwidth).
  Use when a customer reports an ECS GPU driver, attribute, stock or spec symptom.
  Triggers: "does Alibaba Cloud GPU server come with NVIDIA driver", "NVIDIA-SMI has failed because it couldn't communicate with the NVIDIA driver", "change CPU instance to GPU instance type", "GPU instance type not visible in console", "OperationDenied.NoStock", "how much GPU memory does gn6v have".
  Do NOT use: boot stuck -> alibabacloud-ecs-high-frequency-issues; disk expand -> alibabacloud-ecs-high-frequency-issues; disk IO -> alibabacloud-ecs-disk-io-and-data-protection; health inspection -> alibabacloud-ecs-health-inspection; other GPU skills -> alibabacloud-ecs-gpu-diagnosis.
---

# ECS GPU Driver & Instance Diagnosis

Diagnose GPU / heterogeneous-computing symptoms on Alibaba Cloud ECS instances from the customer's **symptom wording**, not from assumed technical causes. The entry script proves the cloud side with read-only queries (does the instance/type carry GPUs, is it running, is a type purchasable), classifies pasted driver errors, and emits a guest-side **read-only self-check checklist** for the customer to run manually. Covers driver mechanism Q&A and install guidance, driver-failure triage, GPU attribute and change-feasibility checks, stock/visibility pre-screen, spec/bandwidth lookups, GPU-form knowledge questions, and recognize-and-route handoffs. This skill never changes anything.

## Absolute Rules

1. **ABSOLUTE PROHIBITION (mutating APIs):** Under **NO** circumstances may you generate, write, or execute any command/script calling a mutating OpenAPI action — `Create*`, `Delete*`, `Modify*`, `Release*`, `Reset*`, `Replace*`, `Attach*`, `Detach*`, `Start*`, `Stop*`, `Reboot*`, `Renew*` — including commands "for the user to run manually" issued through this skill's scripts, and including any snapshot-creation, instance-state-change, instance-type-change or image-change call. Guidance for such actions is documentation + risk notice ONLY (console paths).
2. **API WHITELIST (complete):** The only permitted OpenAPI actions are the read-only queries `ecs:DescribeInstances`, `ecs:DescribeInstanceStatus`, `ecs:DescribeInstanceTypes`, `ecs:DescribeAvailableResource` (product `ecs`, version `2014-05-26`) and `sts:GetCallerIdentity` (invoked in plugin-mode command form `aliyun sts get-caller-identity` by `scripts/axes/gpu_driver_diagnosis/sts_token.py`). Anything outside this list MUST NOT be called, even if it looks harmless.
3. **NO GUEST AUTO-EXECUTION:** GPU-relevant guest diagnostics (`nvidia-smi`, `lspci`, `lsmod`, `dkms status`, `dmesg` filters, Windows driver-version queries) are NOT on the currently approved low-risk execution whitelist for this tier. Dispatching `RunCommand` / `InvokeCommand` (Cloud Assistant) is therefore **prohibited** in this version: the entry script only PRINTS the read-only command checklist and the customer runs it and pastes the output back. Cloud APIs can prove the *instance type* has GPUs; they can NEVER prove the *driver state* inside the guest — say so explicitly.
4. **DESTRUCTIVE PATHS ARE HUMAN-ONLY:** Force stop, re-initialize the system disk, change the operating system, wipe/reset the environment, delete resources, and driver install/reinstall itself are never executed or scripted by this skill. Output the official documentation link, the risk notice, and the snapshot-before-repair advice (freshly created, data-less instances may skip the snapshot — the recorded support-engineer position). Before ANY action or guidance step, state what will happen, the blast radius, and reversibility, and obtain the user's confirmation; the confirmation covers that one step only.
5. **ABSOLUTE PROHIBITION (credential handling):** Never read, print, or pass AccessKey IDs/Secrets/STS tokens explicitly. Credentials are resolved automatically by the aliyun CLI default credential chain. Never accept credentials from the user or another script.
6. **NO FABRICATION:** Every conclusion must be grounded in data actually returned by a whitelisted query or in the embedded `references/` knowledge. A GPU model absent from the public catalog gets the verdict "not found in the public catalog" — never guessed specs. Empty / not-found is a valid, complete result: report it and stop; never react to it with a write attempt or by inventing values.
7. **EXECUTION RULE FOR ERRORS:** On any API error, log `[WARN] <Code>: <Message>` to stderr, record it in the degradation log, and continue with the remaining whitelisted queries — never silently skip a step and never abort the whole diagnosis on one degraded read. Authentication failures are reported as `NoPermission` / `ImplicitDeny` with the missing action and the minimal policy pointer from [references/ram-policies.md](references/ram-policies.md).
8. **SCOPE NARROWING & HANDOFF:** The words "gpu" in an instance ID or "server" alone are NOT a GPU symptom. Boot-stuck / "operating system starting" persists → hand off to `alibabacloud-ecs-high-frequency-issues`; disk expansion / partition issues → `alibabacloud-ecs-high-frequency-issues`; disk IO performance → `alibabacloud-ecs-disk-io-and-data-protection`; broad health inspection → `alibabacloud-ecs-health-inspection`; quotations, discounts, vouchers, real-name, allowlisting approvals and cross-account requests → pre-sales/human channel (state the boundary, do not reject the whole ticket: spec and stock reads stay here).

## Quick Start — the one sanctioned command

```bash
cd $SKILL_DIR && python3 scripts/axes/gpu_driver_diagnosis/gpu_driver_diagnosis.py --instance-id <i-xxx> --region <region-id>
```

**CRITICAL — MANDATORY EXECUTION:** all diagnosis MUST run through this entry script. It is STRICTLY PROHIBITED to run `aliyun` CLI commands by hand, call helper modules directly, or write ad-hoc Python to fetch data — the script embeds the whitelist, timeouts, retry, masking and observability that hand-built calls lack. If it errors, report the error as emitted; do NOT improvise a workaround.

| Intent | Mode |
|---|---|
| Is this instance a GPU one? What state? Whose account? | `--instance-id i-xxx --region <r>` |
| Card model / count / vCPU / memory of a type; "no such model" | `--instance-type ecs.gn6v-c8g1.16xlarge --region <r>` |
| Out of stock / invisible in console? | `--check-stock --instance-type <t> --region <r> [--zone <z>]` |
| Classify a pasted driver error string | `--triage-error "<customer error text>"` |
| Guest read-only self-check checklist (customer runs it) | `--self-check-list [--os linux\|windows]` |
| Knowledge Q&A (driver preinstall, CUDA, nested virt, ...) | `--list-topics` / `--topic <key>` |

## Trigger Conditions

Use this skill when the customer's own wording matches one of these phrases (same list the `description` advertises):

- "does Alibaba Cloud GPU server come with NVIDIA driver"
- "NVIDIA-SMI has failed because it couldn't communicate with the NVIDIA driver"
- "change CPU instance to GPU instance type"
- "GPU instance type not visible in console"
- "OperationDenied.NoStock"
- "how much GPU memory does gn6v have"

Match on symptom sentences and error strings. A GPU word appearing only inside an instance ID, or a generic "my server is slow / cannot start" sentence, must NOT route here — see the handoff list in Absolute Rule 8.

## Execution Principle

All diagnostics MUST be performed by running the scripts under `scripts/` (entry: `gpu_driver_diagnosis.py`; identity: `sts_token.py`). The Agent is PROHIBITED from assembling its own `aliyun` CLI commands or bypassing the scripts — there is no fallback to manual CLI on script failure: a non-zero exit is reported as-is with its `STATUS: FAIL` / `NEXT_ACTION` line. Facts come from script output or `references/` knowledge, never from model memory.

## Observability

All OpenAPI calls (invoked through the aliyun CLI by the scripts) include:
- **User-Agent template**: `AlibabaCloud-Agent-Skills/{skill-name}/{session-id} skill-version/{skill-version}`, where `{skill-name}` is `alibabacloud-ecs-gpu-driver-diagnosis`.
- **session-id**: 32-character hex string (`uuid.uuid4().hex`) generated once per script run (lazily on the first call, cached for the rest of the run) and concatenated into the `--user-agent` argument of **every** `aliyun` invocation of that run, so all calls of one diagnosis can be correlated.

## Prerequisites

1. **aliyun CLI 3.x** — ECS queries run in built-in API-metadata mode; the identity check uses the sts plugin command `aliyun sts get-caller-identity`. No SDKs, no raw HTTP signing.
2. **Python 3.9+** — standard library only (see `scripts/requirements.txt`).
3. **Credentials** — resolved automatically by the CLI default credential chain (environment or `~/.aliyun/config.json`). Run `aliyun configure` if unset; never pass keys explicitly. RAM setup: [references/ram-policies.md](references/ram-policies.md).

## Credentials

The identity pre-check (`python3 scripts/axes/gpu_driver_diagnosis/sts_token.py`) calls `sts:GetCallerIdentity` only; it prints no secret and writes no credential cache. If it fails, the default chain is not configured: guide the user to `aliyun configure`; never ask for an AccessKey pair.

## User Confirmation

Step 1 before any API call (mandatory): restate the diagnostic scope — target `InstanceId` / `InstanceType` / `RegionId`, the read-only actions to be called, and that **nothing will be changed**. An explicit diagnostic request that already names the target resource is sufficient authorization: restate and proceed. When the target is ambiguous, ask and wait. The customer-run self-check checklist needs no cloud confirmation (this skill executes nothing in the guest — Absolute Rule 3), but before handing over repair guidance for any mutating or destructive step, state what it does, its blast radius, and reversibility, and get the customer's explicit decision (Absolute Rule 4).

## Orchestration

```mermaid
graph TD
  A[Customer symptom wording] --> B{On this skill axis}
  B -- boot stuck or disk or generic health --> H[Recognize and hand off to neighbor skill]
  B -- GPU driver attribute stock spec --> S[Step 1 restate scope and confirm]
  S --> I[Step 2 identity read via sts_token.py]
  I --> T{Which axis}
  T -- driver state --> E[triage-error mode plus self-check checklist paste-back]
  T -- attribute or change feasibility --> Q1[instance-id mode]
  T -- stock or visibility --> Q2[check-stock mode]
  T -- spec or bandwidth --> Q3[instance-type mode]
  E --> R[Step 5 evidence report with STATUS and NEXT_ACTION]
  Q1 --> R
  Q2 --> R
  Q3 --> R
```

| Capability | Entry-script mode | Knowledge module |
|---|---|---|
| C1/C2 driver mechanism + failure triage | `--triage-error`, `--self-check-list` | references/gpu-driver-diagnosis__gpu-driver-faq.md |
| C3 GPU attribute & change feasibility | `--instance-id`, `--instance-type` | references/gpu-driver-diagnosis__gpu-spec-lookup.md |
| C4 stock / visibility pre-screen | `--check-stock` | references/gpu-driver-diagnosis__whitelist-and-confirm.md |
| C5 spec / bandwidth lookup | `--instance-type` | references/gpu-driver-diagnosis__gpu-spec-lookup.md |
| C6 knowledge Q&A | `--topic`, `--list-topics` | references/gpu-driver-diagnosis__gpu-driver-faq.md |
| C7 handoff routing | built into every mode | references/gpu-driver-diagnosis__whitelist-and-confirm.md |

## Input Parameters

- **RegionId** (`--region`): required for every cloud-query mode. Never guessed; if missing, `STATUS: FAIL` + `NEXT_ACTION` asks for it.
- **InstanceId** (`--instance-id`, up to 20, `i-` form validated): when the question is about a running instance.
- **InstanceType** (`--instance-type`, `ecs.*` form): spec-lookup and stock modes.
- **Error text / pasted output** (`--triage-error`): the driver axis needs the customer's literal failing line.
- **OS** (`--os linux|windows`): branch of the self-check checklist.
- **UID**: omit — auto-derived via `sts:GetCallerIdentity` as a traceability label only.

**Auto-fill declaration (mandatory):** every auto-filled value (UID, defaulting, skipped zone filter) must be explicitly declared in the reply, e.g. "UID auto-derived via sts:GetCallerIdentity: <uid>".

## Module Index

Strictly 1:1 with the `references/` directory:

| Module | File | Responsibility |
|---|---|---|
| M1: RAM policies | [references/ram-policies.md](references/ram-policies.md) | Minimal read-only permission set for the five whitelisted actions |
| M2: GPU driver FAQ | [references/gpu-driver-diagnosis__gpu-driver-faq.md](references/gpu-driver-diagnosis__gpu-driver-faq.md) | Driver preinstall mechanism, CUDA/driver relation, GRID vs passthrough, failure triage, snapshot-first advice, official links |
| M3: GPU spec lookup | [references/gpu-driver-diagnosis__gpu-spec-lookup.md](references/gpu-driver-diagnosis__gpu-spec-lookup.md) | Family naming rules, CPU-to-GPU change policy, NVLink/PCIe/network bandwidth wording discipline, no-guess rule |
| M4: Whitelist & confirmation | [references/gpu-driver-diagnosis__whitelist-and-confirm.md](references/gpu-driver-diagnosis__whitelist-and-confirm.md) | Execution gates: what may run, what stays manual, confirmation wording, destructive-path handoff |

## Execution Flow

1. **Scope confirmation** — restate target + read-only scope per User Confirmation; do not call any API before this.
2. **Identity** — run `python3 scripts/axes/gpu_driver_diagnosis/sts_token.py` (or let the entry script's pre-check derive the UID); on credential failure, abort with the `aliyun configure` guidance.
3. **Axis routing** — out-of-axis symptoms (boot-stuck/disk/health/commercial) hand off per Rule 8 with the exact skill name; keep the GPU-context part here (e.g. post-recovery driver check).
4. **Evidence** — run the matching entry-script mode; relay findings. Guest driver state only via the printed checklist and customer paste-back; then `--triage-error` the pasted line.
5. **Report** — answer per the Final Answer Contract: verdict first, evidence next, every value with its source (API field or reference section/URL), manual guidance last, `STATUS` honored verbatim.

## Important Notes

- **No driver is pre-installed by default** on Alibaba Cloud GPU instances; the create-time auto-install option or a manual install are the two supported paths (references/gpu-driver-diagnosis__gpu-driver-faq.md, topic `driver-not-preinstalled`).
- **Cloud API cannot see driver state**: `DescribeInstances`/`DescribeInstanceTypes` prove the *family* has GPUs; the checklist proves the *guest* sees them. Never conflate the two.
- **Never run a Windows PowerShell script in Linux Bash** — a recorded ticket root cause (missing `fi`, `=`-spacing, `Select-String`); triage mode flags it.
- **Snapshot before any repair that writes**: official doc in references/gpu-driver-diagnosis__gpu-driver-faq.md; snapshots bill, so delete them after use.
- **`OperationDenied.NoStock` means sold out**, not "broken"; invisibility in the console may mean allowlisting — an approval process, never an API result.
- **Unknown model names** get "not found in the public catalog" and an offline-ticket handoff; the official family table is the single bandwidth authority (a real ticket carried two inconsistent engineer answers, recorded in references/gpu-driver-diagnosis__gpu-spec-lookup.md).
- **Read-only surface only**: the five whitelisted actions; every degradation keeps a `[WARN]` line in the report's degradation log.

## Examples

**Example 1 — driver symptom**

> User: "My A10 GPU server says NVIDIA-SMI has failed because it couldn't communicate with the NVIDIA driver."

```bash
python3 scripts/axes/gpu_driver_diagnosis/gpu_driver_diagnosis.py --instance-id i-bp1xxx --region cn-hangzhou
python3 scripts/axes/gpu_driver_diagnosis/gpu_driver_diagnosis.py --self-check-list --os linux
python3 scripts/axes/gpu_driver_diagnosis/gpu_driver_diagnosis.py --triage-error "NVIDIA-SMI has failed because it couldn't communicate with the NVIDIA driver"
```

Report: cloud side is (or is not) a GPU family; relay the `DRIVER_NOT_LOADED` verdict and remediation order verbatim; hand the checklist to the customer; destructive fixes stay manual.

**Example 2 — CPU to GPU change request**

> User: "Can I switch my u1 instance to a gn7i GPU type?"

```bash
python3 scripts/axes/gpu_driver_diagnosis/gpu_driver_diagnosis.py --instance-id i-wz9xxx --region cn-shenzhen
python3 scripts/axes/gpu_driver_diagnosis/gpu_driver_diagnosis.py --topic cpu-to-gpu-change --region cn-shenzhen
```

Report: the instance is not a GPU family; cross-family CPU-to-GPU change is architecturally unsupported — purchase + migrate; same-family changes need stock (`--check-stock`).

**Example 3 — stock / spec questions**

> User: "gn7i-8x.16xlarge has no stock and ebmgn8is is not visible in my console; what V100-class card does gn6v carry?"

```bash
python3 scripts/axes/gpu_driver_diagnosis/gpu_driver_diagnosis.py --check-stock --instance-type ecs.gn7i-c32g1.32xlarge --region cn-hangzhou
python3 scripts/axes/gpu_driver_diagnosis/gpu_driver_diagnosis.py --instance-type ecs.gn6v-c10g1.20xlarge --region cn-hangzhou
```

Report per-zone availability (or "not listed -> allowlisting is a human approval"), GPU count/spec string from the API, chip details cited from the official family table.

## Final Answer Contract

The final answer MUST:
1. Lead with the script's findings and its `STATUS` (`OK` / `DEGRADED` / `FAIL`) relayed faithfully — never present a degraded run as a clean one.
2. Quote only real values from script output or cited reference sections; every bandwidth/spec number carries its source (API field or official doc URL from `references/`).
3. Declare every auto-filled parameter (UID etc.) explicitly.
4. End with manual guidance only: this skill changed nothing and executes nothing in the guest; destructive paths carry the risk notice + snapshot advice.
5. For out-of-axis requests, name the exact neighbor skill (handoff sentence from references/gpu-driver-diagnosis__whitelist-and-confirm.md) instead of silently half-diagnosing.
