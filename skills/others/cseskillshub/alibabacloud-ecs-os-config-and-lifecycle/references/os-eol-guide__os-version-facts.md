# Establishing the actual OS version, and what each answer is worth

Version 1.0 - last-verified 2026-09-19

## Two different facts, one question

| Concept | Where it comes from | What it proves |
|---|---|---|
| Recorded image label | `ecs:DescribeInstances` response, fields `OSNameEn` then `OSName`, plus `ImageId` | Which image the instance was created or last changed from |
| Running system version | Inside the guest only: a manual command by the customer, or one confirmed query reading | What is actually booted right now |

There is no query-only cloud API that returns the in-guest distribution
release, the running kernel line, the installed packages or the installed
updates. Every one of those facts has to come from inside the instance, which
is why both the label and a guest reading are needed before a version is
stated as fact (support cases 0008MRRSRY, 00047SAG0N, 000B9RHM2C).

The scripts print which field a value came from, so a report never blurs the
two.

## Published in-guest query readings

These are the only commands this skill can dispatch. Each prints values and
changes nothing, one command per call. The machine-readable list is
`GUEST_READINGS` in `scripts/axes/os_eol_guide/_constants.py`.

| Reading id | Runs inside the guest | Why |
|---|---|---|
| `linux-os-release` | `cat /etc/os-release` | Distribution identity: name, version, version id |
| `linux-kernel-version` | `uname -r` | Kernel release: tells an RHCK line from an ANCK line |
| `linux-release-files` | `ls /etc \| grep -E 'release\|version'` | Locates the per-distribution release file on older images that predate the os-release standard |
| `linux-i686-packages` | `rpm -qa '*.i?86'` | Lists installed 32-bit packages before a migration (case 00047SAG0N) |
| `windows-os-info` | `Get-CimInstance -ClassName Win32_OperatingSystem \| Select-Object Caption, Version, BuildNumber` | Windows edition, version and build number |
| `windows-hotfix-list` | `Get-HotFix \| Sort-Object InstalledDate \| Select-Object -Last 20` | Whether an update named on the known-issues page is present; it never removes anything |

## The confirmation gate

A dispatch is refused unless the caller supplies a confirmation that repeats
the chosen command verbatim, and that confirmation covers exactly one call:

```bash
python3 scripts/axes/os_eol_guide/os_eol_guide.py guest-reading --region-id <region-id> \
  --instance-id <instance-id> --reading linux-os-release \
  --confirm "cat /etc/os-release"
```

Before running it, tell the operator: which reading will run, that it only
prints values, that it targets one named instance, and that nothing needs
undoing afterwards. Anything that is not one of the six readings above is
refused, and the refusal prints the list instead of failing silently. Command
text is a compile-time constant, so no caller can supply or alter it, and a
defence-in-depth guard rejects any list entry that ever carried a
state-changing token.

## When the reading is not available

Degradation is the expected behaviour, not an error to hide:

* The agent is not reporting ready (`ecs:DescribeCloudAssistantStatus`): the
  script does not dispatch, and the report says to ask the customer for the
  output.
* No terminal result within the polling window: the report says the command
  may still be running and points at the `invocations` subcommand.
* Permission missing for the dispatch action: the report names the action and
  the entry in `references/ram-policies.md`.

In every one of those cases, fall back to the manual path, which is what
customers do in tickets anyway: ask them to run the command inside the
instance and paste the output, then compare it against the cloud label. NTFS
has no equivalent of the POSIX release files, so on Windows use the
`windows-os-info` reading or the equivalent PowerShell command run manually.

## Reviewing what was already run

An invocation that finished is not the same as an invocation that worked.
`ecs:DescribeInvocations` returns the per-instance `InvocationStatus` and
`ExitCode`, and reading those is what caught an error line that sat above the
last line of output and had been missed (support case 00021RT80D).

```bash
python3 scripts/axes/os_eol_guide/os_eol_guide.py invocations --region-id <region-id> \
  --instance-id <instance-id>
```

## What region availability does and does not answer

```bash
python3 scripts/axes/os_eol_guide/os_eol_guide.py availability --region-id <region-id> \
  --destination-resource InstanceType
```

`ecs:DescribeAvailableResource` reports general resource availability for a
region and destination resource. It does **not** confirm that a specific
operating-system image or edition can be selected: the console image list for
the chosen region and zone is the only authority on that, some regions do not
offer every Windows edition or language variant, and Red Hat images may be
subscription-linked or marketplace-provided. The script states this limit in
its own output so it cannot be lost in the summary.

## Selecting an image at purchase time

For a pre-purchase question there is no instance to read, so the answer is
advisory and comes from the public-image overview plus the software's own
support matrix:

* https://help.aliyun.com/zh/ecs/user-guide/public-mirroring-overview.md
* https://help.aliyun.com/zh/ecs/user-guide/eol-overview.md
* https://help.aliyun.com/zh/ecs/user-guide/connect-to-instance.md for the
  first connection after purchase

Say explicitly that final availability follows what the console offers at the
moment of purchase. Recommending a specific instance family is outside this
skill: the evidenced first-purchase case ended with a general-purpose family
plus the newest supported Windows Server, decided by the software's matrix
(support case 0003YRZ4HP, summary only, so treated as a pattern and not a
promise).
