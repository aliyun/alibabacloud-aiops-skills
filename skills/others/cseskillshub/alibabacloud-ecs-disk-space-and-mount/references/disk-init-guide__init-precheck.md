# Re-initialization pre-check (entry point, blockers, effects, billing)

Use this file for the questions "where is the re-initialize button", "why is it
greyed out", "what will I lose", "does it cost anything".

## The single most common blocker

A cloud disk can only be re-initialized while its instance is **stopped**.
While the instance is `Running` the entry is hidden or greyed out in the
console, and no amount of clicking changes that. This is the root cause behind
most "I cannot find the initialization page" tickets, and `precheck` answers it
in one query because `DescribeInstances` returns the power state.

Order of operations the customer follows (every step is theirs, not ours):

1. create a snapshot of every disk that still holds data
   (see `snapshot-first-and-billing.md`);
2. stop the instance from **Full Operations > Stop**; a normal stop is enough, a
   forced stop is only needed when the guest does not respond;
3. open the instance detail page, switch to the **Block Storage** tab;
4. find the system disk or the data disk, then choose **Re-initialize Disk**
   under **Full Operations**;
5. for a system disk, confirm the image, the login credential method and
   whether the security group rules are kept;
6. start the instance and walk through `post-reset-checklist.md`.

Console entry points the customer needs, filled with their own region:

- instance detail: `https://ecs.console.aliyun.com/server/<instance-id>/detail?regionId=<region>`
- disk list of a region: `https://ecs.console.aliyun.com/disk/region/<region>`

Official procedure: <https://help.aliyun.com/zh/ecs/user-guide/re-initialize-a-disk.md>
and the step-by-step system disk page <https://help.aliyun.com/document_detail/25449.html>.
For the data disk variant:
<https://help.aliyun.com/zh/ecs/user-guide/re-initialize-a-data-disk>.

## Facts to state once per case

- The **public IP address and the system disk ID stay the same** after
  re-initialization; the private IP does not change either for a VPC instance.
- Everything on the re-initialized disk is **erased and unrecoverable**. The
  business environment, installed software and configuration must be redeployed.
- On a Linux instance, attached **data disks are not mounted automatically**
  after the system disk is reset; the file system has to be mounted again.
- Re-initializing **does not** remove a security vulnerability, does not lift a
  platform penalty, and does not restore files from another snapshot. See
  `handoff-boundaries.md`.
- A **local disk** (any `Category` value starting with `local_` or `ephemeral`)
  is not a re-initializable cloud disk; its content is reset only when the
  instance is redeployed.
- A disk with **MultiAttach** enabled cannot be re-initialized while it is
  attached to more than one instance.
- A data disk that was created empty has **no file system** until the customer
  creates one inside the guest; that is `data-disk-init-linux.md` or
  `data-disk-init-windows.md`, not a re-initialization failure.

## Billing answers, verbatim guidance

| Question | Answer |
|---|---|
| Does re-initializing a disk cost anything? | No task fee. The disk itself keeps its existing billing mode. |
| Does resetting the operating system cost anything? | Not the reset of an existing instance. A paid marketplace image keeps charging per its own terms when you switch to it. |
| What does cost money? | Snapshots, billed separately by used capacity. See `snapshot-first-and-billing.md`. |
| Will I be charged twice because the instance kept running? | A stopped VPC instance may still be billed for the disks; that is unchanged by this procedure and is not caused by the reset. |

## What `precheck` reports

| Field used | Conclusion drawn |
|---|---|
| `Status` of the instance | `Running` blocks the entry; `Stopped` means the entry is available; `Pending`, `Starting` and `Stopping` mean the state is still settling, so the answer is "re-check", not a conclusion |
| `OSName` / `OSType` | chooses the Linux or Windows step card and the command whitelist |
| `Type` of each disk | separates the system disk from data disks |
| `Category` | detects a local disk that cannot be re-initialized |
| `Status` of each disk | `Creating`, `ReIniting`, `Attaching`, `Detaching` all mean "wait" |
| `InstanceId` on a data disk | an unattached disk never shows up inside the OS |
| `DeleteWithInstance`, `MultiAttach`, `Portable` | risk flags that must be recorded before a reset |
| `SourceDiskId` of snapshots | which snapshots belong to which disk, i.e. whether a baseline exists |

Declare the region that was searched in every answer; an empty result usually
means the resource lives in another region, not that it was deleted.

`precheck` is scoped on purpose: it needs `--instance-id` or `--disk-id` and
refuses to run without one rather than listing every disk of a region. When only
a disk id is given, the instance is derived from the `InstanceId` of that disk, so
the power state that gates the entry point is still checked. A disk that is not
attached to any instance leaves that question open, and the report says so
instead of guessing.
