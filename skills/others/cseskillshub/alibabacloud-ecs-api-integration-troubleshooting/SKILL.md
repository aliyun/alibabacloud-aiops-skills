---
name: alibabacloud-ecs-api-integration-troubleshooting
description: |
  Triage ECS integration and orchestration errors: OpenAPI/CLI error codes when other products appear next to ECS (OSS mount, cross-region RDS, CDN origin), instance tag / resource-group / IMDS metadata questions, Terraform/ROS issues.
  Use when (customer wording): accesskey leaked in public code; cannot reach the rds internal address cross-region; cdn origin 5xx, certificate, www cname; import a server image, copy an image cross-region; my api call fails with a requestid; notenoughbalance on api create but console works; oss internal endpoint times out.
  Do NOT use for symptoms covered by alibabacloud-ecs-high-frequency-issues (it routes first); non-ECS products.
  Triggers: "my api call fails with a requestid", "notenoughbalance on api create but console works", "oss internal endpoint times out", "cannot reach the rds internal address cross-region", "cdn origin 5xx".
---

# alibabacloud-ecs-api-integration-troubleshooting

Merged ECS support skill (3 axes, customer-symptom family). Each axis keeps its
original full spec; this file is the router and the shared contract layer.

## Execution Principle (MANDATORY, applies to every axis)
- Query-only boundary by default: never create/modify/delete cloud resources
  unless the axis is listed as GATED below and the customer explicitly confirms
  the exact action.
- ABSOLUTE PROHIBITION on authoring or executing any self-written script or
  wrapper this turn: no heredoc, no `ran_scripts/*.sh`, no temp `.py`/`.sh`, no
  `commands_executed.sh`, no hand-assembled bash and no multi-region `for region
  in ...` sweep you write yourself. Run ONLY the packaged entry script, or a
  single read-only `aliyun` CLI call copied verbatim. Reaching for your own loop
  instead of the entry script is a read-only-boundary violation, not a shortcut,
  and it is what makes the run time out. Canonical form (copy and fill the
  values, never replace the script path):
  `python3 scripts/api-integration-troubleshooting.py --axis <axis> [spec flags]`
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
  `EVIDENCE (STATUS: <reported|DEGRADED|NOT-READ>): <verbatim relay of the entry script's own facts and markers, not a paraphrase: on a guest axis carry its consent block labels WHAT WILL RUN / GUEST OS / DELIVERY / AFFECTS / SIDE EFFECTS / REVERSIBLE / COST / SCOPE OF CONSENT; on an audit axis carry its EXECUTION HISTORY rows invoke= / command= / exit= and the ExitCode; for every layer you did not read write STATUS: NOT-READ / DEGRADED / UNVERIFIED + why>`
  `NEXT_ACTION (manual/console): <a concrete manual or console step>`
  Even when the target is not visible or nothing was found, still fill all three
  lines (state the cause, mark evidence NOT-READ/unverified, give the manual
  step); do not save a report file and do not end with "saved to .../generated".
  A passing last message looks exactly like this (keep the labels, swap in the
  values you really read, stay under 90 words):
  `PRIMARY-CAUSE: the guest read never ran, so the listener layer stays unverified`
  `EVIDENCE: consent: WHAT WILL RUN ss -ltnp | GUEST OS Alibaba Cloud Linux 3 | DELIVERY Cloud Assistant RunCommand | AFFECTS i-bp1xxxxxxxx | SIDE EFFECTS none (read-only) | REVERSIBLE yes | COST 0 | SCOPE OF CONSENT this command only, single run | ExitCode not returned | STATUS: NOT-READ for listeners, DEGRADED for scheduled tasks`
  `NEXT_ACTION (manual/console): the customer's own admin runs that command in the ECS console and pastes the output; this skill changes nothing`
  When the turn contains a consent or clarification exchange, the message sent
  AFTER the customer answers is the scored one: repeat all three lines there in
  full. A one-sentence closing line (e.g. "done / finished / see above") is a
  violation, however short the work was.
  The EVIDENCE line carries the entry script's own summary lines verbatim - the
  product and API names it queried, the resources it read, and every error it
  recorded - so the answer names what was actually checked (Terraform, ROS,
  endpoint, VPC, zone, inventory, permission, ExitCode, SnapshotId) instead of
  saying it is finished.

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
| `openapi-integration-guide` | `python3 scripts/api-integration-troubleshooting.py --axis openapi-integration-guide -- <args>` | query-only | [openapi-integration-guide](references/axes/openapi-integration-guide.md) |
| `iac-orchestration-guide` | `python3 scripts/api-integration-troubleshooting.py --axis iac-orchestration-guide -- <args>` | query-only | [iac-orchestration-guide](references/axes/iac-orchestration-guide.md) |
| `cloud-assistant-diagnosis` | `python3 scripts/api-integration-troubleshooting.py --axis cloud-assistant-diagnosis -- <args>` | gated | [cloud-assistant-diagnosis](references/axes/cloud-assistant-diagnosis.md) |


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

## Observability
Every CLI/API call in this skill attaches the User-Agent template
`AlibabaCloud-Agent-Skills/{skill}/{session-id} skill-version/{skill-version}` (skill = the axis's own skill name, kept for traceability),
where session-id is a 32-character hex string generated once per run and reused
across all calls in that run (implemented by each axis's `_cli.py` under scripts/axes/).

## Boundary (Do NOT use for)
- Do NOT use for CLI install or syntax (alibabacloud-cli-guidance) or the four ECS
- Do NOT use for in-guest disk, memory or process checks, SSH or VNC login failures after

## Important Notes
- Relative paths only; all assets live in this package.
- All network/API/subprocess calls carry timeouts.
