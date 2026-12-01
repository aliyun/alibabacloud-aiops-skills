# Re-initialization that fails: the deleted source snapshot

## The dominant root cause

A system disk is rebuilt from the **image or snapshot it was originally created
from**. If that source object no longer exists, re-initialization cannot succeed
and the console says so in words like:

> the source snapshot used to create the system disk has been deleted, so the
> disk cannot be re-initialized

This is the whole story behind the "custom image cannot be deleted" and
"initialization keeps failing" tickets:

- An instance created from a **custom image** depends on the snapshot behind that
  image. Deleting the image or its snapshot does **not** disturb the running
  instance, but it permanently removes the ability to re-initialize the system
  disk back to that image, and the data cannot be recovered afterwards.
- Shared or published images, and images still referenced by an instance, cannot
  be deleted until the reference is removed. Check the references **per region**,
  because an image is a regional resource.
  Reference: <https://help.aliyun.com/zh/ecs/user-guide/delete-a-custom-image>
  and <https://help.aliyun.com/zh/ecs/user-guide/image-instant-access.md> for the
  availability state of an image.

## Decision tree used by `reinit-failure`

1. Resolve the disk with `DescribeDisks` (role, category, state, attached instance).
2. If the customer names a snapshot, ask `DescribeSnapshots` for exactly that id
   in that region.
   - No result → the source snapshot is gone. This is a **confirmed** cause; stop
     retrying the same operation.
   - A result with `Status: accomplished` → the deleted-snapshot theory is
     **rejected** for that id; report the state and progress instead.
3. Without a named snapshot, list `DescribeSnapshots` filtered by `DiskId`.
   - Nothing at all for that disk → no rebuild baseline exists, which matches the
     deleted-source pattern; report it as such and give the two paths below.
   - Snapshots exist → do not claim this cause; move to step 4.
4. Confirm the instance is stopped (a running instance produces a greyed-out
   entry, which customers often report as "initialization fails").
5. Anything not explained by 1-4 is outside this skill: collect the exact error
   text, the disk id and the instance id and raise a human ticket. The platform
   side of an unexplained failure is not diagnosable from metadata.

An empty `DescribeSnapshots` answer is only evidence for the region that was
searched. Say the region out loud, and re-check before concluding "deleted".

## The two paths to offer

**Path 1, change the operating system to another image (the only supported
recovery).** The customer replaces the system image from the console and then
redeploys the environment by hand: install the runtime, restore data from a
snapshot or a backup, reapply the application configuration. This is a manual,
irreversible-on-the-disk operation, so a snapshot of the current disk comes
first. Manual reference:
<https://help.aliyun.com/zh/ecs/developer-reference/api-ecs-2014-05-26-replacesystemdisk.md>
and the re-initialization overview
<https://help.aliyun.com/zh/ecs/user-guide/re-initialize-a-disk.md>.
This skill never issues that operation.

**Path 2, keep the disk as it is.** If the goal was "make it clean again" rather
than "rebuild from the original image", the alternative is to keep the current
system, clean it up inside the guest, or attach a fresh data disk. State the
trade-off; do not push a destructive operation.

## Concept corrections to deliver in the same reply

| Customer belief | Fact |
|---|---|
| "Re-initialize will roll the disk back to the snapshot I choose" | Re-initialization returns the disk to **its original image only**; rolling back to an arbitrary snapshot is a different operation with different prerequisites. |
| "Deleting the image saves money and changes nothing" | Deleting the image or its snapshot removes the re-initialization path for that instance, permanently. |
| "The reset failed, so my data is probably half gone" | A rejected operation does not touch the disk content; the data is still there until a reset actually runs. |
| "A snapshot I can see in the list is a valid baseline" | Only a snapshot with `Status: accomplished` is usable; a `progressing` one is not a fallback. |

Standard API error codes for this failure are **not** part of the knowledge
shipped with this skill; only the customer-visible error text is compared. Do not
quote an error code that the customer did not show you.
