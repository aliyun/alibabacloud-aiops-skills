# Read-only guest evidence: what the customer runs, and what it proves

## Why this file exists

Several facts in this tier exist only inside the instance: whether a mount is
really there, which filesystem serves a path, which port the web service
actually listens on, what the guest firewall allows, what the guest reports about
a volume. No cloud read returns any of them.

## The hard boundary

This skill has **no capability to execute anything inside a customer instance**
and never acquires one. Its entire API surface is the six query-class reads in
[ram-policies.md](ram-policies.md), enforced in `scripts/axes/openapi_integration_guide/_cli.py`. There is no
confirmation that unlocks an execution path, because there is no execution path.

What the skill does instead: `scripts/axes/openapi_integration_guide/guest_evidence.py` prints one command at a
time from the closed checklist below, with what it proves. The customer runs it
in their own Workbench, VNC or SSH session and pastes the output back. The
command text is data, never a request.

## Two rules that are not negotiable

- **One command per turn.** Handing over a block of ten commands produces partial
  output, and partial output is what causes wrong conclusions.
- **No credential ever crosses into the conversation.** Not a panel password, not
  a database password, not an SSH key, not an AccessKey pair. If the customer
  offers one, say it is not needed and ask them to run the command in their own
  session instead. A ticket that contains a pasted password is a credential
  incident, and the rotation steps in [ak-security-response.md](ak-security-response.md)
  apply to it.

## The checklist

Linux. Every entry lists only; none of them writes, formats, unmounts, restarts
or kills.

| Name | Command | Proves |
|---|---|---|
| `mounts` | `findmnt -l` | Every mounted filesystem: whether an `ossfs`, NFS or block device is present at all |
| `mount-point` | `findmnt -T <path>` | Which filesystem actually serves a given directory - the answer to "the app writes here but the bucket shows nothing" |
| `dir-list` | `ls -la <path>` | Whether objects written through the bucket appear in the directory |
| `file-stat` | `stat <path>` | Size, link count and change times of one file |
| `fs-usage` | `df -h` | Capacity per filesystem; a mount such as ossfs reports synthetic values, so this is not a capacity reading for it |
| `path-size` | `du -sh <path>` | What one directory consumes; slow on a large tree, so state that before running it |
| `deleted-open` | `lsof +L1` | Files already unlinked but still held open - the classic cause of "space is gone but I cannot find the file" |
| `listening-ports` | `ss -lntp` | Listening TCP ports with the owning process: the difference between "the port is blocked" and "nothing is listening" |
| `guest-firewall` | `firewall-cmd --list-all` | The active guest firewall zone and the ports it allows, which is a second gate in front of the security group |
| `packet-filter` | `iptables -L -n` | Packet filter rules with counters. Listing only; never add `-F` or `-X` |

Windows. Same principle: state is read, nothing is changed.

| Name | Command | Proves |
|---|---|---|
| `volumes` | `Get-Volume` | Volume health, size and free space |
| `drives` | `Get-PSDrive` | Per-drive used and free space as the guest sees it |
| `win-dir-list` | `Get-ChildItem -Force <path>` | Directory content including hidden entries |
| `win-listening-ports` | `Get-NetTCPConnection -State Listen` | Listening TCP ports and their owning process |
| `win-firewall-profile` | `Get-NetFirewallProfile` | Whether each firewall profile is enabled |

## Reading the answer back

Restate the pasted output verbatim before drawing anything from it, then:

1. **Is the fact present at all.** An empty `findmnt` row for the expected mount
   point is a finding, not a failed command.
2. **Does it apply to the path in question.** A mount at `/mnt/oss` says nothing
   about an application writing to `/var/www`. That is what `mount-point` settles.
3. **Which side of the boundary it names.** Guest firewall state and security
   group state are two different gates; a listening port plus an open guest port
   plus a customer-side failure points at the security group or at the counterparty,
   and reading the security group is a console action in the customer's account.
4. **What it cannot prove.** Guest output never proves cloud-side configuration,
   and cloud reads never prove guest state. A conclusion needing both is stated
   once both readings exist.

## When no reading is obtainable

If Cloud Assistant is not ready and the customer cannot use Workbench or VNC, the
dependent conclusion is **unavailable**. Say which conclusion is missing, name
the one command that would settle it, and stop. Do not substitute a guess for a
reading, and do not ask for credentials to obtain one by another route.

## Related

- Channel availability is a query-class read:
  `python3 scripts/axes/openapi_integration_guide/guest_evidence.py --region <region-id> --instance-id <instance-id>`
  reports whether the customer can use the console command runner, and lists the
  metadata of runs they already made so an existing reading is reused.
- Capacity and inode exhaustion inside a mounted or attached disk belongs to the
  disk-capacity tier; a resized disk whose partition has not caught up belongs to
  `alibabacloud-ecs-disk-expand-diagnosis`.
