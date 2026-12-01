# M4: Execution Gates — Whitelist Status & User Confirmation

This module defines what may run, what stays manual, and the exact confirmation/handoff wording. It is the operational reading of the Absolute Rules in `SKILL.md`.

## 1. Operation classes (this skill's permission model)

| Class | Definition | Status in this skill |
|---|---|---|
| A — read-only cloud queries | whitelisted read actions listed in [ram-policies.md](ram-policies.md) | **Allowed, auto-executed** through the entry script after Step-1 scope confirmation (no per-call gate needed: nothing can change) |
| B — guest-internal diagnostics | read-only commands INSIDE the instance (`nvidia-smi`, `lspci`, `lsmod`, `dkms status`, `dmesg` filters, Windows driver-version queries) | **Whitelist gap: NOT auto-executed.** None of the GPU-relevant guest commands is on the currently approved low-risk execution whitelist for this tier, and the Cloud Assistant dispatch actions (`RunCommand` / `InvokeCommand`) are write-class API actions outside this skill's cloud whitelist. Behavior: the entry script PRINTS the checklist (`--self-check-list`) and the customer runs it manually and pastes the output back. When the whitelist is later extended and approved, this becomes an auto channel — until then auto-dispatch is prohibited, no exceptions |
| C — low-risk reversible writes | snapshot before repair, cleanup candidates written to /tmp | **Not executed by this skill at all.** Advice only: "snapshot first, delete it after the incident"; official links live in [gpu-driver-faq.md](gpu-driver-faq.md). The disk-cleanup axis does not exist in this tier, so the /tmp candidate-list pattern is intentionally unimplemented |
| D — destructive | force stop, re-initialize system disk, change OS, environment reset, delete | **Human-only.** Output the official doc + risk notice + snapshot advice; never a runnable command through this skill |

## 2. Confirmation protocol (class B/C/D touchpoints, and Step 1 for everything)

Before any query run: restate scope — resource id, region, "read-only actions A1..A5, nothing changes" — and proceed if the customer's request already named the target. Before handing over any mutating guidance: state **(1) what the step does, (2) blast radius, (3) reversibility** (and "create a snapshot first" where applicable), then let the customer decide. One confirmation covers one step; it never carries over to the next.

Standard wording:

> "Next I will only run read-only queries (Describe... / GetCallerIdentity) against <resource> in <region>; nothing is changed and no in-instance command is executed by me. Confirm?"

For checklist hand-off:

> "These commands only READ driver/device state; I print them, you (or your instance operator) run them, and paste the full output back for interpretation. I will not execute anything inside your instance."

## 3. Degrade contract

When a whitelisted query fails, the entry script logs `[WARN] <Code>: <Message>` (permission errors additionally name the missing RAM action and point at [ram-policies.md](ram-policies.md)), records the step in the **Graceful Degradation Log**, and still emits a conclusion with `STATUS: DEGRADED` — never silently dropping a step, never claiming a clean result. If the guest channel is unavailable (SSH/RDP not working) or the whitelist gap blocks automation, that is exactly the designed path: checklist + paste-back, `STATUS: DEGRADED` when it costs evidence.

## 4. Recognize-and-route handoff sentences (verbatim templates)

| Detected axis | Sentence |
|---|---|
| Boot stuck ("Operating system starting", cannot enter OS) | "Your main symptom is the instance being stuck during OS startup — that is the instance-lifecycle axis; please use alibabacloud-ecs-high-frequency-issues: instance-state-diagnosis. Once the system is back, I can continue checking GPU driver state here. Note: while the OS has not booted, no driver verification is possible." |
| Disk expansion / partition not effective | "Your issue is the cloud-disk expansion/partition axis — please use alibabacloud-ecs-high-frequency-issues: disk-expand-diagnosis." (An instance id merely CONTAINING the letters g-p-u is not a GPU symptom.) |
| Disk IO performance | "Disk IO performance is a different axis — please use alibabacloud-ecs-disk-io-and-data-protection: disk-io-diagnosis." |
| Broad instance health check | "For an overall health inspection please use alibabacloud-ecs-health-inspection; I stay on GPU driver/attribute/stock/spec questions." |
| Stock application / allowlisting / quotation / discount / voucher / real-name / cross-account | "That needs the pre-sales / approval process and cannot be resolved by any query. Meanwhile, I can instantly read the actual spec parameters and per-region availability for you." — never reject the whole ticket over one commercial element |
| Non-ECS asset (local PC policy, website slowness, VPC design consulting) | "That is outside this skill's scope (<reason>); for VPC interconnection of same-region same-VPC GPU servers, no public bandwidth is needed — see the VPC documentation or the corresponding product skill." |

## 5. Why the whitelist gap is the default (design note)

Cloud APIs cannot see driver state (see [gpu-driver-faq.md](gpu-driver-faq.md) section 5), so a tier like this naturally wants an in-guest read channel. The injected low-risk command whitelist for this development batch, however, was authored around disk-capacity diagnostics and contains **no** GPU-relevant command. Following the standing discipline — anything outside the whitelist is never auto-executed — this version ships the manual paste-back flow as the designed behavior, keeps the guest-command READ-ONLY checklist ready for immediate interpretation of pasted output, and records the whitelist extension (proposed first batch: `nvidia-smi`, `lspci` query form, `lsmod` filter, `dkms status`, Windows read-only driver-version query) as a pending human decision. The paste-back experience still beats the ticket queue: conclusions are reproducible, and a wrong-script incident like the one recorded in this tier (PowerShell content run under Bash) cannot happen through a skill that executes nothing.
