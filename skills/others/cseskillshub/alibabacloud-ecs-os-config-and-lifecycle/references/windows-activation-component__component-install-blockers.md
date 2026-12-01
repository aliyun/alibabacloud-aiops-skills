# Windows component / feature install blockers (ECS)

Scope: an Alibaba Cloud **Windows Server** ECS instance where a Windows
feature, a server role, a framework or a third-party installer refuses to
install or to run. Load this file when the entry script routes to
`install-feature`, `install-blocked`, `install-locked`, `install-mismatch`
or `install-general`.

This file is the install-side counterpart of
[activation-failure-tree.md](activation-failure-tree.md). If the customer's
wording is about activation, genuineness or a Remote Desktop **licensing**
error, that belongs to the activation family, not here - and if the symptom
is about GPU drivers, Linux packages, disk expansion, boot state or an image
swap, see [handoff-table.md](handoff-table.md).

## Read-only discipline

This skill has **no in-guest execution channel**. It queries only
non-mutating cloud APIs (`ecs DescribeInstances`,
`ecs DescribeInstanceStatus`, `sts GetCallerIdentity`), and it never
dispatches a command into the instance, never creates a snapshot, never
reboots and never changes a protection or registry setting. Every reading
below is run **by the customer** (or by a human operator holding the
customer's own authorization) inside the instance or through console VNC /
Workbench, then saved to a text file and fed back with
`--checks-pasted <file>`. Every step that changes state is emitted as guided
manual work for a human.

Cloud queries tell you the OS name, image id, instance type, zone and state.
They tell you **nothing** about installed features, Defender detections,
alternate data streams or free disk space - which is exactly why the paste
step is not optional.

## Four-way triage

Start at the top; the first match determines the branch. The triage routes
evidence gathering, it is **not** a root-cause verdict.

| # | Customer-visible shape | Branch | Usual cause | Where to go |
| --- | --- | --- | --- | --- |
| 1 | A Windows feature, server role or framework (.NET Framework 3.5, IIS, a role) will not enable; the installer reports a missing source, an unsupported edition or an `0x` code | `install-feature` | Feature-on-Demand source unreachable, insufficient free space, or the feature genuinely not offered by that image | Branch A |
| 2 | The setup file disappears, is quarantined, or protection software reports it as a threat | `install-blocked` | Windows Defender / Security Center flagged the installer - the reviewed-ticket pattern is a false positive on a legitimate installer | Branch B |
| 3 | A file downloaded onto the instance "is blocked" and will not run; Properties shows an unblock checkbox | `install-locked` | Mark-of-the-Web: Windows attaches a `Zone.Identifier` stream to network-obtained files and refuses to run them | Branch C |
| 4 | The software is desktop-only (a game, a PC application), or the customer asks for a desktop OS image, or wants money back | `install-mismatch` | Scenario mismatch, not a fault - an ECS Windows Server instance is a server | Branch D |
| 5 | None of the above, or the error wording is missing | `install-general` | Not yet narrowed | Collect the general check set, paste it back, then re-triage |

Intrusion escape hatch: if branch 2's readings also show system tools
refusing to open (`msconfig`, Task Manager, Control Panel), security software
that cannot be installed at all, unexpected pop-ups or mining behaviour, stop
diagnosing the installer. That is the host-intrusion axis - follow the
security row of [handoff-table.md](handoff-table.md).

## Evidence to collect

All of these are display queries. Paste the **full raw output**, not a
summary.

| Branch | Command | What it reveals |
| --- | --- | --- |
| feature | `Get-WindowsOptionalFeature -Online -FeatureName NetFx3` | Enabled / disabled state of the .NET Framework 3.5 feature |
| feature | `DISM /Online /Get-FeatureInfo /FeatureName:NetFx3` | Feature state and restart requirement, without applying a change |
| feature | `Get-Volume` | Free space per volume - a full system disk blocks installs |
| feature | `Get-ChildItem <installer-folder-path>` | Whether the setup file is still on disk |
| blocked | `Get-MpComputerStatus` | Defender state: real-time protection on/off, definition age |
| blocked | `Get-MpThreatDetection` | Recent detections - did Defender flag this exact file? |
| blocked | Windows Security app > Protection history (GUI read) | Whether the file was blocked or quarantined, and when |
| blocked | `Get-ChildItem <setup-file-path>` | Whether the file still exists or was removed |
| locked | `Get-Item -Path <setup-file-path> -Stream *` | Presence of the `Zone.Identifier` alternate data stream |
| locked | `Get-ChildItem <setup-file-path>` | File-exists check |
| mismatch | ECS console > Images (GUI read) | Which OS images are actually selectable in that region |

If Remote Desktop is unusable while this is collected, console VNC is the
fallback channel; credentials are managed as described in
`https://help.aliyun.com/zh/ecs/user-guide/instance-logon-credential-management.md`.

## Branch A - feature / framework will not install

1. Confirm the feature name and its current state from the readings above.
2. Check free space on the system volume. A nearly full disk is a common and
   easily missed cause; do not proceed to a reinstall before ruling it out.
3. Check whether the Feature-on-Demand source is reachable. Windows pulls
   feature payloads on demand, and source-download problems are a frequent
   Windows-side cause of feature-enable failures. If the output carries a
   hex code, record that code and its exact sentence verbatim - this skill
   deliberately does not translate codes into causes.
4. The human operator then enables the feature through a supported path:
   Server Manager > Add Roles and Features, or
   `Enable-WindowsOptionalFeature -Online -FeatureName NetFx3 -All`. For IIS
   the official quick guide is
   `https://help.aliyun.com/zh/ecs/user-guide/quickly-purchase-a-windows-instance-and-build-an-iis-service.md`.
   Feature enables may require a reboot, so take the backup first.
5. If the failure persists, this batch found **no dedicated official article**
   for the .NET Framework 3.5 install failure sub-symptom. Relay that as
   `OFFICIAL DOC PENDING HUMAN SUPPLEMENT` and hand the evidence package to a
   human specialist instead of inventing a URL or a cause.

## Branch B - protection software intercepted the installer

1. **Verify authenticity first.** Before accepting "false positive", confirm
   the installer came from the vendor's official URL and carries a valid
   publisher signature. Assuming a false positive on an unverified binary is
   how intrusions get waved through.
2. If Defender / Security Center quarantined a file now known to be
   legitimate: Windows Security > Protection history > restore and allow that
   specific file, or add a narrow, targeted exclusion for that path. Prefer
   the GUI route. The registry route seen in a reviewed ticket is flagged
   there as complex and easy to break the system with - if it is chosen at
   all, snapshot first and let an administrator do it.
3. Never leave real-time protection permanently disabled. If it is turned off
   to complete an install, re-enable it immediately afterwards.
4. These are write paths against the guest's security posture: human-executed
   only, and never performed by this skill.

## Branch C - downloaded file is locked

1. Windows marks files obtained from the network as locked by default and
   blocks the setup from running. The reading that confirms it is a
   `Zone.Identifier` stream on the file.
2. A human unblocks **that specific file**: Properties > General > Unblock
   checkbox, or `Unblock-File -Path <file>`. This is per-file and reversible.
3. Re-run the setup.
4. Never blanket-disable download marking for the whole instance to work
   around one installer.

## Branch D - scenario mismatch

1. Clarify the scenario before offering any fix. An ECS Windows Server
   instance is a server: desktop-only software, game idling and PC-style
   usage do not fit, and the fixed reviewed-ticket wording is that game
   idling is not recommended.
2. Desktop-OS availability (for example Windows 10): the claim that ECS
   provides Windows Server images only comes from an unconfirmed ticket
   summary and is **LOW CONFIDENCE**. Verify against the live console image
   catalog for the customer's region before stating what is offered. What
   licenses ECS does provide with its images is described in
   `https://help.aliyun.com/zh/ecs/user-guide/purchase-software-licenses-for-ecs-instances.md`.
3. Refund or unsubscribe intent is **commercial**, not technical. This skill
   never executes a refund or an unsubscription. Point to the self-service
   entry `https://usercenter2.aliyun.com/refund/refund` plus the human
   billing channel, and present any refund-rule claim as pending confirmation
   by billing support.
4. Do not guess software compatibility. If the customer needs a definitive
   compatibility answer, that is a vendor question, not a cloud question.

## Backup before remediation

Any path above that enables a feature, changes a protection setting, touches
the registry or can reboot the instance needs a snapshot of the system disk
first:

- Console route: ECS console > Storage & Snapshots > Snapshots > create a
  snapshot of this instance's system disk, and wait until it reports
  completed. Guide:
  `https://help.aliyun.com/zh/ecs/user-guide/create-a-snapshot`.
- Snapshots bill storage until a human deletes them. This skill only points
  at the console route; it never creates, deletes or overwrites a snapshot.

Pure evidence gathering needs no backup.

## Error codes

This skill ships **no** hex-code translation table for install failures.
Record the exact code and the exact sentence and paste them back. Mapping a
code to a cause must go through the official article named for the branch, or
be reported as unverified - never from memory.

## Handoff package (when the case stays open)

Include, in this order: instance facts as returned (id, region, zone, OS name
and id, image id, instance type, state, network type, charge type), the
branch selected and why, the pasted readings verbatim, the steps already
tried with their exact output, whether a snapshot exists, and the pending
question for the human specialist.

## Evidence quality note

The four-way triage itself, the Defender false-positive pattern, the
Mark-of-the-Web lock and the game-idling wording are anchored on **reviewed
support tickets** for this tier, several of which were available only as
summaries. They are stated as ticket-proven candidates, not as verified
product behaviour. Two claims are explicitly marked LOW CONFIDENCE above
(the "Windows Server images only" catalog claim and the blanket
false-positive assumption) and must be relayed with that qualifier. Where no
official article exists for a sub-symptom, the output is marked
`OFFICIAL DOC PENDING HUMAN SUPPLEMENT` and must be relayed with that
qualifier rather than restated as product policy.
