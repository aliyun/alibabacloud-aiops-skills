# Cloud Facts Playbook (Read-Only Queries, Degradation, STATUS Contract)

How the entry script uses the cloud side, what the cloud side can and cannot
answer for crash forensics, and the fixed wording when data is unavailable.
All queries go through `scripts/axes/crash_log_forensics/crash_log_forensics.py` (shared CLI layer
`scripts/axes/crash_log_forensics/_cli.py`); the Agent never assembles raw CLI commands.

## Verified read-only surface

| Action (product `ecs`, API version `2014-05-26` unless noted) | Facts used | Limits |
|---|---|---|
| `sts:GetCallerIdentity` (product `sts`, API version `2015-04-01`, plugin mode `aliyun sts get-caller-identity`) | Account UID as a traceability label; confirms which account the queries run under | A different-account instance is invisible — an empty result is a scope fact, not an error |
| `ecs:DescribeInstances` | Existence, region/account visibility, current status, OS type (drives the Linux/Windows guidance branch), instance name, zone | Attributes only: it cannot say WHY an instance rebooted |
| `ecs:DescribeInstanceStatus` | Batch running-state check of up to 50 requested instances per run ("did this whole batch go down overnight") | Current state only, not history |

Deliberately NOT used (unverified in this release's contract): instance
system-event history queries, serial-console-log/screenshot reads,
maintenance-attribute queries, monitoring-history queries, and
`ecs:DescribeAvailableResource` (no verifiable permission point). The skill
never claims these; the fixed degraded wording below applies.

## What cloud facts can and cannot answer

- **Can:** whether the instance exists and is visible to this credential in
  this region; its current running state and OS family; batch state for a
  list of instances.
- **Cannot:** why it crashed; whether the underlying host was healthy;
  whether a reboot event was recorded; what the serial console showed;
  whether a security component pushed an update. These need (a) customer
  exports from the console, (b) customer-provided in-guest text, or (c) a
  support ticket for platform-side confirmation.

## Reboot-event semantics (for interpreting customer-provided event text)

- `InstanceFailure.Reboot` — the platform detected an OS-internal failure
  (out-of-memory, bluescreen, hang) and automatically rebooted the instance;
  points to an in-guest cause, not platform hardware.
- `SystemFailure.Reboot` — a platform-side failure triggered the reboot;
  escalate to a support ticket for confirmation.
- Notification suppression — repeated downtime/reboot notifications for the
  same instance within a short window can be suppressed; a missing second
  alert does not mean the second reboot did not happen. Recommend event
  subscription (see [customer-evidence-guide.md](customer-evidence-guide.md)).

## Fixed degraded wording (use verbatim when the situation applies)

- Event history / serial log requested: "Instance system-event history and
  the console serial log are not readable through this skill's verified
  read-only surface. Please export them from the console (View instance
  system logs and screenshots) and provide the text; I will interpret it."
- In-guest files requested (vmcore / MEMORY.DMP / journalctl / atop): "These
  files exist only inside your instance. This skill never runs commands in
  your instance; please provide the file content or listing, or use a
  support ticket with on-machine authorization if you cannot collect it."
- Platform-side verification requested (host health, HA/watchdog, component
  version pushes): "Platform-side records are confirmed manually through a
  support ticket; no customer-facing read-only API exposes them. I can tell
  you what the cloud-visible facts show and what to attach to the ticket."
- Non-ECS product form (Lightweight Application Server, Web hosting): "This
  instance is not an ECS instance; the verified ECS read-only queries cannot
  see it. I will not apply ECS conclusions to it — please use that product
  line's diagnosis channel." (see [handoff-matrix.md](handoff-matrix.md))

## Error and degradation rules

- Every API error is logged as `[WARN] <Code>: <Message>` on stderr AND
  recorded in the report's Graceful Degradation Log; the run continues with
  the remaining steps.
- Transient errors (throttling, 5xx, timeouts) are retried up to 3 attempts
  with linear backoff inside `scripts/axes/crash_log_forensics/_cli.py`; non-transient errors surface
  immediately.
- Permission errors (`NoPermission` / `ImplicitDeny`): report the missing
  action and the minimal policy snippet from
  [ram-policies.md](ram-policies.md); continue with the other queries.
- Instance-id shape check: a token that is not shaped like an ECS instance
  id (e.g. a console hostname `iZ...Z`) is flagged without querying — the
  shape itself is the finding; ask for the real instance id.
- Credential masking: all CLI error text passes a credential mask
  (AccessKeyId / SecurityToken / Signature values become `***`) before it can
  reach any output. No AK/SK is ever read, printed or passed; only the
  aliyun CLI default credential chain is used.

## Auto-filled parameters (declaration is mandatory)

| Parameter | Auto-fill source | Declaration wording |
|---|---|---|
| UID | `aliyun sts get-caller-identity` (AccountId) | "UID auto-derived via sts get-caller-identity; used as a traceability label only" |
| OS type | `OSType` attribute from `ecs:DescribeInstances` | "OS type auto-detected from instance attributes; the flag was overridden by the fact" |
| Region | never auto-filled — required input | if missing, ask the customer |

If a user-supplied UID label differs from the derived credential account,
say so explicitly: queries always ran under the credential.

## STATUS contract

- `STATUS: OK` — cloud facts and/or log-text verdicts were produced with no
  degradation.
- `STATUS: DEGRADED` — a usable conclusion was produced but part of the
  evidence was unavailable (failed queries, unreadable log file, no
  recognizable pattern); the Graceful Degradation Log lists every gap.
- `STATUS: FAIL` — no usable conclusion (all required calls failed and no
  log text was provided); `NEXT_ACTION` names the fix (configure the
  credential chain, verify region/account, re-run).
- Exit codes: `0` for OK/DEGRADED, `1` for FAIL, `2` only for argparse usage
  errors. The Agent relays `STATUS` and `NEXT_ACTION` verbatim and never
  treats FAIL as a diagnosis.
