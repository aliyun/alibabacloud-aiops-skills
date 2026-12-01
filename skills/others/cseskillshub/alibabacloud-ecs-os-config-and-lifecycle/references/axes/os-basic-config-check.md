---
name: alibabacloud-ecs-os-basic-config-check
description: |
  Non-mutating check of Alibaba Cloud ECS guest base configuration: software repository and mirror availability, plus system time, timezone and NTP synchronisation. Collects facts with ECS query APIs and, only after explicit confirmation, whitelisted informational guest commands; every fix is guidance the customer runs.
  Use when a customer says packages will not install or download, a repo or mirror is unreachable, slow or wrong, the clock is off, or the timezone is stuck on UTC.
  Triggers: yum repo error, apt source failed, Could not resolve host, repomd.xml 404, mirror slow, CentOS end of life, timezone UTC, system time drift, chrony not syncing, NTP not supported
  Do NOT use for disk capacity or inode usage, disk IO latency, an instance stuck in boot or GRUB, VPC public access, or packet-capture level work; use alibabacloud-ecs-instance-state-diagnosis, alibabacloud-ecs-disk-io-diagnosis, alibabacloud-ecs-linux-os-troubleshooting.
---

# Alibaba Cloud ECS OS Basic Configuration Check

Check two configuration axes on an ECS instance and produce an evidence-based report with
human-run remediation:

1. **Software repository / update source** — which repository the package manager actually uses,
   whether the release is still supported, and whether the source is reachable in layers
   (name resolution, TCP, TLS, HTTP status).
2. **System time, timezone and NTP** — which time service the image really ships, its running
   state and configured servers, the current clock and timezone offset, the UDP port 123
   listener, and the local firewall state.

Both axes are cross-checked against the cloud side (region, instance state, and the security
groups the instance is actually attached to) because an in-guest reading can look perfect while the
cloud-side rule is missing, in the wrong security group, or shadowed by an explicit deny entry.

## Permission model

This skill is **not** an API-only skill. It uses three classes of action:

| Class | What | How it is gated |
|---|---|---|
| A. Cloud queries | `Describe*` / `Get*` OpenAPI calls through the `aliyun` CLI | Runs automatically; no per-call confirmation |
| B. In-guest diagnostics | A fixed whitelist of non-mutating commands delivered through `ecs:run-command` (CLI plugin mode), results fetched with `ecs:DescribeInvocations` | **One explicit confirmation per command**, see the gate below |
| C. Refused | Anything that changes configuration, security groups, packages, the clock, files, or instance lifecycle | Never executed; the skill prints the manual procedure and the console entry point instead |

## ABSOLUTE PROHIBITION

The agent MUST NOT generate, suggest for execution, or execute any action outside the whitelist in
`references/ram-policies.md` and the command whitelist in `references/os-basic-config-check__guest-diagnostic-commands.md`.
Specifically, it MUST NEVER:

- Call any ECS/VPC action that changes state — no rule authoring or revoking on security groups, no
  instance start, stop, reboot, reset, re-initialisation, attachment or detachment changes, no
  image, key, snapshot or disk modification.
- Run an in-guest command that changes state. The explicitly banned families are: `date -s`,
  `timedatectl set-time` / `set-timezone` / `set-ntp`, `hwclock`, `ntpdate` without `-q`,
  `chronyc makestep` / `add` / `forcestep`, `w32tm /config` or `/resync`, `systemctl start` /
  `stop` / `restart` / `enable` / `disable`, `yum` / `dnf` `install`, `update`, `upgrade`,
  `makecache`, `clean`, `apt` `update`, `upgrade`, `add-apt-repository`, `apt-mark hold` /
  `unhold`, editing or replacing any repository or configuration file, any file deletion, any output
  redirection into an existing file, truncation, formatting, partitioning, or file-system checks.
- Handle access keys, security tokens or passwords: never ask for them, never read them, never print
  them. Use the default credential chain only.
- Diagnose outside the two axes. If the symptom belongs to another domain, stop and hand off
  (see [Handoff rules](#handoff-rules)).

If the customer asks the agent to apply a change ("please fix it for me", "just run the update",
"open the port"), refuse, state which class the request falls into, and give the manual procedure
plus the console entry point `https://ecs.console.aliyun.com/`. Customer pressure never widens the
whitelist.

## Confirmation gate (mandatory)

Before **every** in-guest command or any other class B execution:

1. State the exact command line, the target instance IDs, that the command does not write data,
   and whether it sends requests to a host outside the instance (external probes do, and they can
   be slow or fail from mainland regions).
2. Ask for confirmation and wait for a clear yes for **that one command**. One confirmation covers
   one command; it never carries over to the next command, the next instance, or a later turn.
3. Execute only through `scripts/axes/os_basic_config_check/ecs_os_basic_config_check.py` with the matching
   `--allow-guest-cmd <id>` token. The script refuses any command ID that is not on the whitelist.
4. Record the raw output in the report. Never paraphrase a reading that was not obtained.

If confirmation is not given, is ambiguous, or the command fails (agent offline, insufficient
permissions inside the guest, command not installed), the skill MUST report
`STATUS: DEGRADED`, list exactly which readings are missing, ask the customer to paste those
specific outputs themselves, and keep every conclusion that the class A queries already support.

## Supported inputs

| Input | Required | Notes |
|---|---|---|
| `--region-id` | yes | Region of the instance; conclusions never cross regions without saying so |
| `--instance-id` | yes, repeatable | Repeat to compare the same reading across instances and regions |
| `--axis` | no | `repo`, `time` or `auto` (default `auto`) |
| `--platform` | no | `auto` (default), `linux`, `windows`; `auto` uses the API reported OS type |
| `--target` | no | Override the repository URL / host / NTP server under test |
| `--symptom` | no | The customer's own wording, verbatim. Used only to recognise an out-of-scope symptom and route it; it never produces a conclusion on its own |
| `--allow-guest-cmd` | no | One whitelisted command ID per occurrence; this is the confirmation token |
| `--param` | no | Value for a whitelisted placeholder, e.g. `--param file=nginx.repo`; strictly validated |
| `--output` | no | `text` (default) or `json` |

Two flags inspect the contract without calling anything: `--list-guest-commands` prints the whole
whitelist with the refusal patterns, and `--explain-command <id>` prints the confirmation text of
one command. Use them to build the confirmation message before asking the customer.

## Procedure

1. Verify the credential and note the account ID (class A, `scripts/axes/os_basic_config_check/sts_token.py`).
2. Collect instance facts (class A): existence, status, zone, reported OS, and the security group
   IDs the instance is attached to. An instance that is not running cannot answer class B
   commands — report that and stop the in-guest part.
3. Run the axis decision tree in `references/os-basic-config-check__repos-baseline.md` (repositories) and
   `references/os-basic-config-check__ntp-and-timezone.md` (time). Read the baselines from those files; never from memory.
4. For each needed guest reading, pass the confirmation gate, run one whitelisted command, and
   capture the output.
5. Compare readings with the built-in baseline: internal mirror host, public mirror host, upstream
   host; internal NTP host family, public NTP host family, upstream pool.
6. When more than one instance was supplied, compare the same reading across them and say plainly
   whether the failure is instance-local, account-wide, or region-dependent.
7. Classify every finding as `CONFIG`, `CLOUD-GATE`, `UPSTREAM`, `PLATFORM-POLICY`, `OUT-OF-SCOPE`
   or `UNDETERMINED`, then give the matching human procedure.
8. Emit the report using `references/os-basic-config-check__evidence-report-template.md`.

## Classification meanings

- `CONFIG` — the instance points somewhere unusable: an unsupported release, a repository path that
  does not match the distribution generation or CPU architecture, a time service that is absent or
  a command that does not apply to the shipped implementation. Remediation is customer-run.
- `CLOUD-GATE` — a cloud-side rule can explain the failure: the source or NTP destination is not
  covered by the rules of the security groups the instance is attached to, or an explicit deny
  overlaps it. The skill only reports the attached security group IDs and the rule shapes it could
  read; rule changes are always manual.
- `UPSTREAM` — the far end is the limit: a mirror or package host restricts Alibaba Cloud address
  ranges, a distribution has reached end of life and its host no longer resolves, or an
  intercontinental path is slow. Alibaba Cloud cannot optimise a third-party path on request.
- `PLATFORM-POLICY` — an Alibaba Cloud mirror-side policy (access list, a published asset no longer
  offered over the public endpoint). Hand to a human; the skill cannot read platform policy.
- `UNDETERMINED` — readings are normal but the clock is still wrong, or the symptom does not
  reproduce. Escalate; host-level clock behaviour is outside this skill.

## Handoff rules

Recognise and hand off, never diagnose: boot failures and GRUB or rescue work
(`alibabacloud-ecs-instance-state-diagnosis`), disk capacity or inode pressure, disk IO saturation
and a machine that is frozen so the clock appears frozen (`alibabacloud-ecs-disk-io-diagnosis`),
capacity skills for space, `alibabacloud-ecs-linux-os-troubleshooting` for captures, kernel or
origin-path analysis, ICP filing, certificate expiry, commercial requests, and security incident
response. Use the sentence pattern and the full symptom table in `references/os-basic-config-check__handoff-matrix.md`.
A symptom whose wording only looks like this tier (a browser "clock is wrong" warning that is really
an expired certificate, "clock constraints" of an FPGA instance type) is a negative sample: report
the mismatch and the correct channel.

## Execution principles

- The agent runs the single entry point `scripts/axes/os_basic_config_check/ecs_os_basic_config_check.py`. It MUST NOT compose
  `aliyun` commands by hand, MUST NOT bypass the entry point, and MUST NOT invent API names,
  parameters, or fields.
- Only the actions listed in `references/ram-policies.md` exist for this skill; everything else is
  out of contract.
- Every fact in the report traces to a captured API response field or a captured command output.
  Empty or failed queries are reported as limitations, never filled in.
- Quote only numbers and identifiers that appear in the captured evidence.

## Observability

Every CLI invocation carries a per-run user agent so calls can be attributed to this skill:

```
AlibabaCloud-Agent-Skills/{skill}/{session-id} skill-version/{skill-version}
```

`{skill}` is `alibabacloud-ecs-os-basic-config-check`. `{session-id}` is a 32-character
hexadecimal value generated once per run with `uuid.uuid4().hex` and passed to the `aliyun` CLI
through `--user-agent`. The same value is attached to every call of the run, including the
`sts` plugin-mode call `aliyun sts get-caller-identity`; RPC calls keep the PascalCase action
name, for example `aliyun ecs describe-instances --region-id <region-id>`.

## Authentication and authorization failures

When a call fails because the identity lacks permission, report the failing action verbatim, the
minimum policy fragment from `references/ram-policies.md`, and stop. The authorization error literals
this skill recognises and prints are `NoPermission` and `ImplicitDeny`; also surface
`InvalidAccountStatus.NotEnoughBalance`, `InvalidAccessKeyId.NotFound` and
`SignatureDoesNotMatch` when the CLI returns them. Never ask the customer to paste an access key or
a token; direct them to the local CLI configuration profile instead.

A common real failure inside this tier is an in-guest command that runs as a non-privileged user and
cannot read a repository file or query the firewall. Report it as a missing reading with the reason
and ask for a permitted user; do not silently substitute a different command.

## Output contract

End every run with the machine-readable contract:

```
STATUS: OK | DEGRADED | FAIL
NEXT_ACTION: <one concrete action, either a customer-run step or the handoff target>
```

- `OK` — the axes the customer asked for were checked with the readings the skill could obtain.
- `DEGRADED` — some readings were refused, unavailable, or failed; the missing items are listed.
- `FAIL` — no useful conclusion is possible, for example the instance or region is wrong or every
  call was rejected.

## References

- `references/ram-policies.md` — the exact actions and the minimum policy fragment.
- `references/os-basic-config-check__guest-diagnostic-commands.md` — whitelisted in-guest commands, confirmation wording, refusal list.
- `references/os-basic-config-check__repos-baseline.md` — repository baselines, end-of-life rules, layered reachability.
- `references/os-basic-config-check__ntp-and-timezone.md` — NTP service implementations, baselines, timezone readings.
- `references/os-basic-config-check__handoff-matrix.md` — out-of-scope symptoms and their targets.
- `references/os-basic-config-check__evidence-report-template.md` — report skeleton and the status contract.

## Related APIs

`related_apis.yaml` lists the OpenAPI actions this skill calls, with the gateway, product code,
API version and action name used by the platform loader.
