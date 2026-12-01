---
name: alibabacloud-ecs-windows-activation-component
description: |
  Read-only diagnosis of Windows activation, licensing and component-install
  failures on Alibaba Cloud ECS, with guided manual remediation. Use when an
  instance is not genuine, activation fails, a Remote Desktop session is
  refused for licensing reasons, or a feature or installer will not install.
  Triggers:
  - Windows activation failed / needs to be activated
  - Windows is not genuine / genuine validation error
  - no remote desktop authorization server can provide a license
  - KMS activation error / product key not accepted
  - cannot install .NET Framework 3.5 or a server role
  - installer blocked by Defender / downloaded setup will not run
  Do NOT use for RDP connectivity, GPU drivers, Linux packages, disk
  expansion, boot state, OS replacement or ICP filing - refer to
  alibabacloud-ecs-rdp-diagnosis, alibabacloud-ecs-gpu-diagnosis or
  alibabacloud-ecs-os-replace-risk-check.
---

# Windows Activation and Component Install Diagnosis (ECS)

## What this skill does

A customer-facing, **read-only** diagnosis path for two symptom families on
Windows ECS instances:

1. **Activation and licensing** - the instance reports it is not genuine,
   activation fails, the KMS endpoint is unreachable, the system time looks
   wrong, a domain trust broke, an upgrade or reinstallation voided the
   license, or the Remote Desktop licensing grace period expired.
2. **Component and program install** - a Windows feature or server role
   (.NET Framework, IIS) will not install, an installer is blocked or
   quarantined by Defender, a downloaded setup file is locked, or the
   customer's expectation of the instance does not match what ECS offers.

The skill collects what the cloud side can see, tells the customer which
in-guest display checks reveal the deciding evidence, analyses the output
they paste back, and then relays a **guided manual remediation plan written
for a human operator**, with a backup step flagged first wherever a fix can
reboot the instance or change its licensing state.

## Runtime prerequisites

- Alibaba Cloud CLI installed and already configured through its default
  credential chain (`aliyun configure`). Check with
  `aliyun sts get-caller-identity`.
- The identity in use must hold the actions listed in
  [references/ram-policies.md](references/ram-policies.md).
- Python 3 only; no third-party packages (see
  [scripts/requirements.txt](scripts/requirements.txt)).
- The region id and instance id (or public IP) of the target instance. Never
  guess them - ask the customer.

## How to run

Always start with the credential pre-check, then the diagnosis entry script.
Paths are relative to this skill directory.

```bash
python3 scripts/axes/windows_activation_component/sts_token.py

python3 scripts/axes/windows_activation_component/diagnose_windows_activation_components.py \
    --region-id cn-hangzhou --instance-id i-xxxxxxxx \
    --symptom "windows activation failed, kms error"

# Analyse output the customer pasted back (makes no API call at all):
python3 scripts/axes/windows_activation_component/diagnose_windows_activation_components.py \
    --checks-pasted /path/to/pasted-output.txt --branch act-kms
```

### Execution principle

The entry script is the **only** way this skill touches the cloud. Do not
hand-build `aliyun` commands, do not call another tool to reach an action the
script refuses, and do not paste a customer-supplied command line into a
shell. When the script refuses an action, that action is out of scope: turn
it into guided manual work instead.

## Permission model - read-only, enforced in code

This skill is **read-only**. Its call surface is fixed in
[scripts/axes/windows_activation_component/_constants.py](scripts/axes/windows_activation_component/_constants.py) and every request passes a
guard in [scripts/axes/windows_activation_component/_cli.py](scripts/axes/windows_activation_component/_cli.py) that refuses anything else with
`WhitelistDenied` before the CLI is reached.

| Layer | Actions | When it runs | What it can change |
| --- | --- | --- | --- |
| Cloud queries | `ecs:DescribeInstances`, `ecs:DescribeInstanceStatus`, `sts:GetCallerIdentity` | automatically, no per-call approval | nothing; instance metadata is only read |
| Guest evidence | none - there is no in-guest execution channel | the customer runs the printed display-only checks and pastes the raw output back | nothing |
| Remediation | none - guided manual steps plus console entry points only | a human operator decides and executes | nothing until a human acts |

Because there is no mutating code path, there is no confirmation gate to
bypass. The three query actions above are the complete surface; nothing else
is reachable through any parameter or fallback.

### ABSOLUTE PROHIBITION

This skill MUST NOT generate, write, execute, or hand to the customer as a
runnable cloud command, any action that changes a cloud resource. That
includes, without exception:

- Any Cloud Assistant command dispatch into the instance.
- Any snapshot, disk, image or key-pair lifecycle action - including taking
  the pre-fix backup, which is always given as a **console** step.
- Any instance reboot, start, stop, release or renewal.
- Any security-group, network, attribute or tag change.
- Any refund, unsubscription or other billing action. Alibaba Cloud does not
  sell Remote Desktop CAL licenses - never imply that it does.
- Any `aliyun` command carrying a mutating action, even phrased as
  "please run this yourself".

In-guest fixes are relayed **only** as manual steps for a human, with the
risk note attached: activation writes (`slmgr /skms`, `slmgr /ato`,
`slmgr /ipk`, `slmgr /rearm`), time-zone and time corrections, role or
feature removal and enablement, protection or registry changes, file
unblocking, and reboots. Product keys always come from the customer's own
valid license; this skill never stores, requests or submits one.

**Snapshot first.** Before any guided step that can reboot the instance,
change a role, or touch activation state, the report prints the backup step
(the console snapshot route) and the risk note. Pure evidence gathering
needs no backup.

## Decision tree

The entry script classifies the symptom wording and prints the matching
route. Load the reference file for the branch that was selected - on demand,
not up front.

| Branch | Customer-facing signal | Reference |
| --- | --- | --- |
| `rds-license` | "no remote desktop authorization server can provide a license", session drops after 60 minutes | [references/windows-activation-component__rds-license-expiry.md](references/windows-activation-component__rds-license-expiry.md) |
| `act-time` | activation fails and the date, time or zone looks wrong | [references/windows-activation-component__activation-failure-tree.md](references/windows-activation-component__activation-failure-tree.md) |
| `act-kms` | KMS error, port 1688 unreachable, wrong KMS host | [references/windows-activation-component__activation-failure-tree.md](references/windows-activation-component__activation-failure-tree.md) |
| `act-domain` | domain trust lost, desynchronized machine account | [references/windows-activation-component__activation-failure-tree.md](references/windows-activation-component__activation-failure-tree.md) |
| `act-upgrade` | activation lost after an upgrade, reinstallation or image change | [references/windows-activation-component__activation-failure-tree.md](references/windows-activation-component__activation-failure-tree.md) |
| `activation` | generic not-genuine / product-key wording | [references/windows-activation-component__activation-failure-tree.md](references/windows-activation-component__activation-failure-tree.md) |
| `install-feature` | .NET Framework, IIS, a server role or Windows feature will not install | [references/windows-activation-component__component-install-blockers.md](references/windows-activation-component__component-install-blockers.md) |
| `install-blocked` | Defender or Security Center removed or blocked the setup | [references/windows-activation-component__component-install-blockers.md](references/windows-activation-component__component-install-blockers.md) |
| `install-locked` | downloaded setup refuses to run, publisher unverified | [references/windows-activation-component__component-install-blockers.md](references/windows-activation-component__component-install-blockers.md) |
| `install-mismatch` | the instance does not behave like the desktop system the customer expected | [references/windows-activation-component__component-install-blockers.md](references/windows-activation-component__component-install-blockers.md) |
| `install-general` | install failure wording without a sub-cause yet | [references/windows-activation-component__component-install-blockers.md](references/windows-activation-component__component-install-blockers.md) |
| `handoff-*` | the symptom belongs to another capability | [references/windows-activation-component__handoff-table.md](references/windows-activation-component__handoff-table.md) |

Wording matters: bare words such as "activation", "license", "software",
"driver" or "install" alone are **not** enough to select a branch, because in
this product area they also appear in machine-room address requests, ICP
filing, refunds, Linux service "activation", and GPU driver traffic. Require
the Windows guest axis plus one specific symptom phrase; otherwise ask for
the exact error sentence.

## Output contract

Every mode ends with exactly one `STATUS: OK|DEGRADED|FAIL` line and one
`NEXT_ACTION:` line, plus machine-readable context:

- `Session-Id` (32 hex characters) on the report header and on every request.
- `ERROR: <Code>: <message>` when a call failed, with credential-shaped
  values masked.
- `NEXT_ACTION` states the single next step; `STATUS: FAIL` on invalid input
  means "ask the customer for the missing value", never "retry with a guess".

Reading rules that keep the answer honest:

- Facts are printed as returned; a missing field shows `N/A`. Nothing is
  filled in from memory.
- Activation, licensing, Defender and feature state live inside the guest.
  Cloud queries cannot see them and this skill cannot execute anything in
  the instance, so any conclusion stays provisional until the customer
  pastes the check output back.
- This skill ships no error-code translation table. A hex code in the
  customer's output is echoed verbatim and mapped only through the official
  article named in the branch reference.
- Evidence marked `LOW CONFIDENCE` or "pending verification" in the
  references comes from ticket summaries rather than a full transcript, and
  must be relayed with that qualifier.

## Permission and credential failures

On `NoPermission`, `ImplicitDeny`, or any credential-chain failure: print the
missing action, quote the matching statement from
[references/ram-policies.md](references/ram-policies.md), and stop. Do not
retry through another endpoint, another profile, or a hand-built request.
Never ask the customer to paste an access key id or secret, and never pass
credential values on a command line - the scripts read credentials only from
the CLI default chain and mask anything credential-shaped before echoing it.

## Observability

Each run generates one 32-character hex session id
(`uuid.uuid4().hex`, or `SKILL_SESSION_ID` when it is already a valid 32-hex
value) and attaches it to **every** OpenAPI call as the User-Agent header,
using the template `AlibabaCloud-Agent-Skills/{skill-name}/{session-id} skill-version/{skill-version}` —
for this skill
`AlibabaCloud-Agent-Skills/alibabacloud-ecs-windows-activation-component/<session-id>` —
passed via `--user-agent`. The id is printed in the report header so a human
can correlate the calls later. The underlying request shape is
`aliyun ecs describe-instances --region-id <region> ...` for the built-in RPC
products and `aliyun sts get-caller-identity` for the STS plugin, whose
commands are lowercase-hyphenated.

## Known gaps and pending confirmations

- Activation, license, time-zone, feature and protection readings are
  **customer-run only** in this build. Adding an in-guest dispatch channel
  would require a re-verified API contract for this tier plus an explicit
  approval that this package does not assume.
- Guest-side writes, reboots, role changes and the pre-fix backup stay
  manual, pending separate approvals.
- This tier has almost no quotable customer-facing error code. The only
  string confirmed against a reviewed transcript is "no remote desktop
  authorization server can provide a license". Codes such as `0x808` and the
  `0xC004F` family appear only in unverified ticket summaries and are
  deliberately not asserted anywhere in this package.
- Several branch conclusions are anchored on ticket summaries whose full
  transcripts were not available; those lines are tagged in the references
  and must be relayed with the tag.

## References

- [references/windows-activation-component__activation-failure-tree.md](references/windows-activation-component__activation-failure-tree.md)
- [references/windows-activation-component__rds-license-expiry.md](references/windows-activation-component__rds-license-expiry.md)
- [references/windows-activation-component__component-install-blockers.md](references/windows-activation-component__component-install-blockers.md)
- [references/windows-activation-component__handoff-table.md](references/windows-activation-component__handoff-table.md)
- [references/ram-policies.md](references/ram-policies.md)
