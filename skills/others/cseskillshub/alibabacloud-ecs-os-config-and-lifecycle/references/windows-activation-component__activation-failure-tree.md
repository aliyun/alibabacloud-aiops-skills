# Windows activation failure tree (ECS)

Scope: an Alibaba Cloud **Windows Server** ECS instance that reports it is
not activated, not genuine, or that activation failed. Load this file when
the entry script routes to `activation`, `act-time`, `act-kms`,
`act-domain` or `act-upgrade`.

## What the cloud side can and cannot see

`ecs DescribeInstances` and `ecs DescribeInstanceStatus` give the operating
system family, image id, instance state, and network facts. **Activation
state itself is stored inside the guest** and is invisible to every cloud
query. Any conclusion drawn before the customer pastes the in-guest readings
is provisional, and must be labelled as such.

## Evidence to collect first

These commands are customer-run: the customer (or a human operator holding
the customer's own authorization) runs them inside the instance, or through
console VNC / Workbench, and pastes the full raw output back. Save it to a
file and rerun the entry script with `--checks-pasted <file>` to have the
marker lines and hex codes extracted.

| Command | What it reveals |
| --- | --- |
| `cscript //nologo slmgr.vbs /dli` | License Status, KMS machine name, remaining grace and rearm counters |
| `cscript //nologo slmgr.vbs /status` | Software Protection service state and the configured KMS host |
| `Get-Date` | Current system date and time |
| `Get-TimeZone` | Current system time zone |
| `w32tm /query /status` | Time-sync source and last successful sync |
| `Test-NetConnection kms.cloud.aliyuncs.com -Port 1688` | Whether the in-VPC KMS endpoint is reachable |

Those six are display queries only. The activation **writes** - `slmgr /skms
<host>`, `slmgr /ato`, `slmgr /ipk <key>`, `slmgr /rearm` - are never run by
this skill, which has no in-guest execution channel of any kind: they are
manual steps for the customer or a human operator, and the product key always
comes from the customer's own valid license (this skill never stores,
requests or submits keys).

## Failure tree

Start at the top; the first match determines the branch. Take the backup
step before any path that can reboot or re-join a domain.

| # | Reading | Branch | Root-cause candidate | Next action |
| --- | --- | --- | --- | --- |
| 1 | `Get-Date` / `Get-TimeZone` off by hours, or the clock is far from reality | `act-time` | Time and zone drift break the KMS activation handshake (reviewed ticket: this was the direct reason activation kept failing) | Correct date, time and zone inside the guest, re-verify, then run the official VPC KMS flow |
| 2 | Clock is right, KMS host is empty or not `kms.cloud.aliyuncs.com`, or `Test-NetConnection` fails on TCP 1688 | `act-kms` | KMS host misconfiguration, or the instance is outside the VPC path / blocked by an internal firewall rule | Follow the official VPC KMS guide end-to-end; confirm the host, then re-activate manually |
| 3 | Instance is domain-joined and the reading shows a trust problem ("the security database on the server does not have the account information needed", lost trust, desynchronized) | `act-domain` | Machine-account trust against the domain controller is broken, so the host cannot sync with the activation service | Domain administrator verifies and repairs the trust or re-joins (reboot impact); escalate with the evidence package when confirmed broken |
| 4 | Activation demanded right after a major upgrade, reinstallation, migration or image change | `act-upgrade` | Upgrade residual: the previous activation did not survive; re-run the official flow, then check branch 3 if it fails | Official VPC KMS guide; if a key is required it comes from the customer's own license |
| 5 | None of the above, or the readings conflict | `activation` | Image-level state (a custom image captured without generalization is a known pattern), or a cause outside this skill | Build the structured handoff package and refer to human support |

Official guides referenced above:

- VPC KMS activation of a Windows instance:
  `https://help.aliyun.com/zh/ecs/user-guide/how-to-use-the-kms-domain-name-to-activate-a-windows-instance-in-a-vpc`
- What licenses ECS provides with its images:
  `https://help.aliyun.com/zh/ecs/user-guide/purchase-software-licenses-for-ecs-instances.md`
- Instance logon credentials (for the VNC route when RDP is unusable):
  `https://help.aliyun.com/zh/ecs/user-guide/instance-logon-credential-management.md`

## Backup before remediation

Before any step that can reboot the instance, repair a domain trust, or
change activation state, a human creates a snapshot of the system disk:

- Console route: ECS console > Storage & Snapshots > Snapshots > create a
  snapshot of this instance's system disk, then wait until it reports
  completed. Guide:
  `https://help.aliyun.com/zh/ecs/user-guide/create-a-snapshot`.
- This skill only points at that console route. It never creates, deletes or
  overwrites a snapshot, and it has no snapshot-related CLI mode. Snapshots
  bill storage until a human deletes them.

Pure evidence gathering needs no backup.

## Error codes

This skill ships **no** hex-code translation table. Record the exact code
and the exact sentence and paste them back. Mapping a code such as
`0x80070005` or `0xC004F074` to a cause must go through the official article
named for the branch - not from memory. Any code-to-cause claim not found in
an official document is reported as unverified.

## Handoff package (when the case stays open)

Include, in this order: instance facts as returned (id, region, zone, OS
name and id, image id, instance type, state, network type, charge type), the
pasted in-guest readings, the branch selected and why, the steps already
tried with their exact output, the snapshot identifier if one was taken, and
the pending question for the human specialist. Reviewed tickets of this shape
frequently end with a human specialist, so an incomplete answer with a clean
package is more useful than a guessed root cause.

When the readings point outside this tier, the owning capability and the
boundary statement to relay are in [handoff-table.md](handoff-table.md).

## Evidence quality note

Several patterns above (time drift as the direct activation blocker,
upgrade residual, broken domain trust) are anchored on **ticket summaries**
whose full transcripts were not available in this batch. They are stated as
"reviewed ticket" candidates, not as verified product behaviour, and the
activation-family wording is deliberately narrow: the word "activation"
alone also appears in Linux service activation and in unrelated commercial
traffic, so a Windows guest axis must be present.
